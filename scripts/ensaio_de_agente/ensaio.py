import math
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from scripts.ensaio_de_agente import caso

PASSOU, FALHOU, NAO_ENSAIOU, INCONCLUSIVO = 0, 1, 2, 3
GRAVIDADE = (FALHOU, NAO_ENSAIOU, INCONCLUSIVO, PASSOU)
REPETICOES = 5
NOMES = {PASSOU: "PASSA", FALHOU: "FALHA", INCONCLUSIVO: "INCONCLUSIVO"}


@dataclass
class Pedido:
    raiz: Path
    arquivos: list
    base: str = "origin/main"
    casos: Path = caso.PASTA


class Interrompido(Exception):
    pass


@dataclass
class Gasto:
    execucoes: int = 0
    custos: list = field(default_factory=list)
    tokens: list = field(default_factory=list)

    def somar(self, resposta):
        self.execucoes += resposta.chamou
        if resposta.custo is not None:
            self.custos.append(resposta.custo)
        if resposta.tokens is not None:
            self.tokens.append(resposta.tokens)

    def linha(self):
        texto = f"Gasto: {self.execucoes} execuções, US$ {sum(self.custos):.4f}, {sum(self.tokens)} tokens"
        faltam = self.execucoes - len(self.custos)
        return texto + (f"; {faltam} sem custo informado" if faltam else "")


@dataclass
class Rodada:
    agir: Callable
    saida: TextIO
    gasto: Gasto = field(default_factory=Gasto)
    vereditos: list = field(default_factory=list)


def julgar(acertos, total):
    if acertos >= math.ceil(total * 0.8):
        return PASSOU
    return FALHOU if acertos <= total // 2 else INCONCLUSIVO


def repetir(rodada, um, texto, vezes):
    resultados = []
    for _ in range(vezes):
        resposta = rodada.agir(caso.montar(um, texto), um)
        rodada.gasto.somar(resposta)
        if resposta.erro:
            raise Interrompido(resposta.erro)
        resultados.append(caso.conferir(resposta.texto, um["confere"]))
    return resultados


def placar(resultados):
    return f"{sum(not falhas for falhas in resultados)}/{len(resultados)}"


def relatar(saida, titulo, de_antes, novos):
    saida.write(f"{titulo}: antes {de_antes}, depois {placar(novos)}\n")
    for falha in sorted({falha for falhas in novos for falha in falhas}):
        saida.write(f"   {falha}\n")
    saida.flush()


def comparar(rodada, um, antes, depois):
    saida = rodada.saida
    novos = repetir(rodada, um, depois, REPETICOES)
    if julgar(sum(not f for f in novos), len(novos)) == INCONCLUSIVO:
        novos += repetir(rodada, um, depois, REPETICOES)
    veredito = julgar(sum(not f for f in novos), len(novos))
    rodada.vereditos.append(veredito)
    titulo = f"{NOMES[veredito]} {um['nome']}"
    if antes == depois:
        velhos = novos
    else:
        try:
            velhos = None if antes is None else repetir(rodada, um, antes, len(novos))
        except Interrompido:
            relatar(saida, titulo, "não medido", novos)
            raise
    relatar(saida, titulo, "não existia" if velhos is None else placar(velhos), novos)
    if veredito == FALHOU and velhos is not None and antes != depois:
        if julgar(sum(not f for f in velhos), len(velhos)) == FALHOU:
            saida.write("   o texto de antes também falhava: o defeito não nasceu nesta mudança\n")
            saida.flush()


def git(raiz, *args):
    return subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True, encoding="utf-8", check=False)


def texto_da_base(raiz, base, arquivo):
    lido = git(raiz, "show", f"{base}:{arquivo}")
    return lido.stdout if lido.returncode == 0 else None


def normalizar(raiz, arquivo):
    caminho = (Path(raiz) / arquivo).resolve()
    if caminho.is_dir():
        caminho = (caminho / "SKILL.md").resolve()
    if not caminho.is_relative_to(Path(raiz).resolve()):
        return str(arquivo)
    return caminho.relative_to(Path(raiz).resolve()).as_posix()


def sem_caso(pedido, arquivo, saida):
    outros = [um["comando"] for um in caso.existentes(pedido.casos) if arquivo in um["alvo"]]
    if outros:
        saida.write(f"- {arquivo}: não rodado aqui; o ensaio que já existe é `{'`, `'.join(outros)}`\n")
    else:
        saida.write(f"- {arquivo}: nenhum caso ligado; crie um em scripts/ensaio_de_agente/casos/\n")
    return NAO_ENSAIOU


def ensaiar_arquivo(rodada, pedido, arquivo, casos):
    depois = (Path(pedido.raiz) / arquivo).read_text(encoding="utf-8")
    antes = texto_da_base(pedido.raiz, pedido.base, arquivo)
    igual = f" (sem mudança contra {pedido.base}: um lado só)" if antes == depois else ""
    rodada.saida.write(f"{arquivo}{igual}\n")
    for um in casos:
        comparar(rodada, um, antes, depois)


def ensaiar(pedido, agir, saida):
    if git(pedido.raiz, "rev-parse", "--verify", "-q", f"{pedido.base}^{{commit}}").returncode:
        saida.write(f"não achei a base {pedido.base}: busque-a ou passe --base\n")
        return NAO_ENSAIOU
    todos = caso.carregar(pedido.casos)
    rodada = Rodada(agir, saida)
    try:
        for arquivo in dict.fromkeys(normalizar(pedido.raiz, um) for um in pedido.arquivos):
            casos = caso.ligados(todos, arquivo)
            if casos:
                ensaiar_arquivo(rodada, pedido, arquivo, casos)
            else:
                rodada.vereditos.append(sem_caso(pedido, arquivo, saida))
    except (Interrompido, OSError, ValueError) as erro:
        saida.write(f"não deu para ensaiar: {erro}\n")
        rodada.vereditos.append(NAO_ENSAIOU)
    saida.write(rodada.gasto.linha() + "\n")
    return min(rodada.vereditos, key=GRAVIDADE.index, default=NAO_ENSAIOU)
