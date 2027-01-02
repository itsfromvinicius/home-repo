import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from scripts.freios import caminhos_do_repo, saida_utf8
from scripts.freios.achados import PERIGO_QUE_SEMPRE_CONSERTA as PERIGO_QUE_SEMPRE_CONSERTA
from scripts.freios.achados import Achado, de_seguranca, falta_nos_registros
from scripts.freios.achados import ler_registro as ler_registro
from scripts.freios.cartao_da_pr import ATENCOES, faltas_do_cartao
from scripts.freios.cartao_da_pr import CAMPOS as CAMPOS
from scripts.freios.cartao_da_pr import TITULO as TITULO
from scripts.freios.entrega_do_dono import faltas_da_entrega
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr
from scripts.freios.graves import correcao_do_registro as correcao_do_registro
from scripts.freios.graves import grave, sim_registrado, veto
from scripts.freios.prova_da_fabrica import COMPLETA as COMPLETA, DEPOIS, da_fabrica as da_fabrica
from scripts.freios.sim_no_pedido import adia_prova, julgado
from scripts.freios.registro_texto import (
    SHA_INTEIRO,
    falta_do_head,
    hexas_de,
    igual,
    linhas_do_corpo,
    linhas_que_valem,
    marca_de_prova_parcial,
    sem_caixa_nem_acento,
    trecho_da_secao,
    valores_de,
    valores_distintos,
)

FRASE = "PROVADO 100% REAL"
SECAO_DA_PROVA = "Prova real"
PROVA_DEPOIS = "Prova depois de entrar"
CAMPOS_DA_PROVA_DEPOIS = ("Provado agora", "Primeiro caso real", "Como desfazer")
ROTULOS_DA_PROVA_DEPOIS = {sem_caixa_nem_acento(f"{campo}:") for campo in CAMPOS_DA_PROVA_DEPOIS}
CODIGO_INDENTADO = re.compile(r"^(?: {4}| {0,3}\t)")
VEREDITO_LIMPO = "CLEAN"
SEM_ISSUE = "Sem issue"
CAMINHOS_SENSIVEIS = (
    "scripts/freios/",
    "scripts/fabrica/",
    ".githooks/",
    ".github/",
    ".sandcastle/",
    "scripts/crew.py",
    ".pi/",
    "model_routing.json",
    "repos.json",
    "AGENTS.md",
    "CLAUDE.md",
    ".agents/skills/",
)
MINIMO_DA_PROVA = 40
MODELO = ".github/PULL_REQUEST_TEMPLATE.md"
CATEGORIAS = Path(__file__).with_name("categorias.json")
LISTA_DE_CATEGORIAS = "scripts/freios/categorias.json"
PUBLICADOR = "scripts.freios.registrar_na_pr"
LINHA_DE_FECHAMENTO = re.compile(r"^(?:closes|refs)\s+(\S.*)$", re.I)


def achado_reservado(dados):
    return de_seguranca(Achado(**dados))


def uma_linha_de(campo):
    return ", ".join(f'"{campo}: {valor}"' for valor in ATENCOES)


USO = (
    "uso: GITHUB_TOKEN=… GITHUB_REPOSITORY=<dono/repo> PR=<número> HEAD=<SHA inteiro do head> "
    "python -m scripts.freios.registro_da_pr"
)


@dataclass
class Pr:
    corpo: str
    head: str
    registros: list = field(default_factory=list)
    arquivos: list = field(default_factory=list)
    autor: Optional[str] = None
    repositorio: Optional[str] = None
    criada: Optional[str] = None
    base: Optional[str] = None
    categorias_desde: Optional[str] = None
    entrega: Optional[list] = None
    cartao_desde: Optional[str] = None
    etiquetas: set = field(default_factory=set)
    prova: Optional[str] = None
    herdado: Optional[str] = None
    adia_prova: bool = False
    sim_do_pedido: Optional[str] = None
    sensiveis_do_repo: tuple = ()


@dataclass
class Quadro:
    do_corpo: Optional[str]
    falta: Optional[str]
    sensiveis: list
    atencao: Optional[str]
    subiu_pelo_revisor: bool
    alta: bool
    aviso: str = ""


def atencao_valida(valor):
    return next((atencao for atencao in ATENCOES if igual(atencao, valor)), None)


def maior_atencao(*atencoes):
    indices = [ATENCOES.index(atencao) for atencao in atencoes if atencao]
    return ATENCOES[max(indices)] if indices else None


def atencao_de(textos):
    ditas = list(dict.fromkeys(atencao_valida(valor) or valor for valor in valores_distintos(textos, "Atenção")))
    if len(ditas) == 1 and ditas[0] in ATENCOES:
        return ditas[0], None
    if not any(ditas):
        return None, f"o corpo não tem a linha de atenção (uma linha {uma_linha_de('Atenção')})"
    if len(ditas) > 1:
        return None, f"o corpo diz mais de uma atenção ({' e '.join(ditas)})"
    return None, f'a atenção "{ditas[0]}" do corpo não é {" nem ".join(ATENCOES)} (o valor sozinho na linha)'


def ler_categorias():
    return json.loads(CATEGORIAS.read_text(encoding="utf-8"))


def falta_da_categoria(textos, categorias):
    ditas = valores_distintos(textos, "Categoria")
    validas = f"as válidas, de {LISTA_DE_CATEGORIAS}: {', '.join(categorias)}"
    if not any(ditas):
        return f'o corpo não tem a linha de categoria (uma linha "Categoria: <valor>"; {validas})'
    if len(ditas) > 1:
        return f"o corpo tem mais de uma linha de categoria ({' e '.join(ditas)}); deixe uma só ({validas})"
    if not any(igual(categoria, ditas[0]) for categoria in categorias):
        return f'a categoria "{ditas[0]}" não está na lista ({validas})'
    return None


def categorias_desde(base, pasta):
    return entrada_na_base(base, pasta, LISTA_DE_CATEGORIAS)


def entrada_na_base(base, pasta, arquivo, exigir_historico=False):
    if not base:
        return ""
    comando = ["git", "-C", pasta, "log", "--first-parent", "--diff-filter=A", "-1", "--format=%cI", f"origin/{base}"]
    feito = subprocess.run([*comando, "--", arquivo], capture_output=True, text=True, check=False)
    if exigir_historico and feito.returncode:
        raise ErroDoGitHub(f"não li o histórico de origin/{base} no GITHUB_WORKSPACE")
    return feito.stdout.strip() if feito.returncode == 0 else ""


def pr_lida(dados, repositorio, pasta, exigir_historico=False):
    desde = categorias_desde(dados.get("base"), pasta)
    entrega = faltas_da_entrega(dados["corpo"], dados.get("base"), dados["head"], pasta)
    cartao = entrada_na_base(dados.get("base"), pasta, "scripts/freios/cartao_da_pr.py", exigir_historico)
    return Pr(repositorio=repositorio, categorias_desde=desde, entrega=entrega, cartao_desde=cartao, **dados)


def instante(texto):
    try:
        lido = datetime.fromisoformat((texto or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return lido if lido.tzinfo else lido.replace(tzinfo=timezone.utc)


def exige_categoria(pr):
    desde, criada = instante(pr.categorias_desde), instante(pr.criada)
    return not (desde and criada and criada < desde)


def falta_da_issue(linhas, repositorio):
    puros = [linha.texto for linha in linhas if linha.puro]
    dono_repo = re.escape(repositorio) if repositorio else r"[\w.-]+/[\w.-]+"
    url = re.compile(rf"^https://github\.com/{dono_repo}/issues/[1-9][0-9]*$", re.I)
    citadas = [achado for achado in map(LINHA_DE_FECHAMENTO.match, puros) if achado]
    sem_url = [achado.group(0) for achado in citadas if not url.match(achado.group(1))]
    if sem_url:
        return (
            f'a linha "{sem_url[0]}" não tem a URL completa da issue '
            f"(https://github.com/{repositorio or '<dono>/<repo>'}/issues/<N>; o número solto e a issue de outro repositório não valem)"
        )
    if citadas or any(igual(texto, SEM_ISSUE) for texto in puros):
        return None
    return f'o corpo não diz a issue: uma linha Closes ou Refs com a URL completa por issue, ou "{SEM_ISSUE}" sozinho na linha'


def falta_do_registro(textos, autor_da_pr):
    autor, revisor = (valores_de(textos, campo)[:1] for campo in ("Autor", "Revisor"))
    if not autor or not revisor:
        return 'o registro de revisão não diz quem é o autor e quem é o revisor (linhas "Autor:" e "Revisor:")'
    if igual(autor[0], revisor[0]):
        return f"o revisor do registro é o próprio autor ({autor[0]})"
    if autor_da_pr and igual(revisor[0], autor_da_pr):
        return f"o revisor do registro ({revisor[0]}) é quem abriu a PR"
    riscos = valores_distintos(textos, "Risco")
    if len(riscos) != 1 or not atencao_valida(riscos[0]):
        return f"o registro de revisão não diz o risco que o revisor viu (uma linha {uma_linha_de('Risco')})"
    return None


def textos_do_registro(registro):
    return [linha.texto for linha in linhas_que_valem(registro)]


def com_veredito(registros):
    todos = map(textos_do_registro, registros)
    return [textos for textos in todos if valores_de(textos, "Veredito")]


def do_head_de(todos, head):
    return [textos for textos in todos if not falta_do_head(textos, head, "")]


def risco_do_revisor(registros, head):
    riscos = [valor for textos in do_head_de(com_veredito(registros), head) for valor in valores_de(textos, "Risco")]
    validos = [atencao_valida(risco) for risco in riscos if atencao_valida(risco)]
    return maior_atencao(*validos)


def veredito_que_reprova(todos, head):
    citam = [textos for textos in todos if head in hexas_de(valores_de(textos, "Head"))]
    vereditos = [veredito for textos in citam for veredito in valores_de(textos, "Veredito")]
    for veredito in vereditos:
        if veredito not in (VEREDITO_LIMPO, "FINDINGS"):
            return veredito
    return "FINDINGS" if "FINDINGS" in vereditos else None


class EsperaRevisao(str):
    titulo = "Esperando revisão"
    motivo = "Só falta a revisão desta versão. Até lá, a mudança não pode entrar."


def falta_sem_registro_do_head(todos, head):
    if not todos:
        return EsperaRevisao(
            "nenhum comentário ou revisão da PR é o registro de revisão independente "
            '(linhas "Veredito: CLEAN", "Head: <SHA>", "Autor:", "Revisor:" e "Risco:")'
        )
    falta = falta_do_head(todos[-1], head, "o registro de revisão mais recente")
    for textos in todos:
        heads = valores_de(textos, "Head")
        if len(heads) != 1 or not SHA_INTEIRO.fullmatch(heads[0].lower()) or heads[0].lower() == head:
            return falta
    return EsperaRevisao(falta)


def falta_da_revisao(registros, head, autor_da_pr):
    todos = com_veredito(registros)
    do_head = do_head_de(todos, head)
    if not do_head:
        return falta_sem_registro_do_head(todos, head)
    reprovado = veredito_que_reprova(todos, head)
    if reprovado:
        return (
            f"um registro de revisão deste head tem o veredito {reprovado}, não {VEREDITO_LIMPO}; "
            "um veredito que não é CLEAN no head não se desfaz com outro comentário: corrija e faça um commit novo"
        )
    dos_achados = falta_nos_registros(registros, head)
    if dos_achados:
        return dos_achados
    faltas = [falta_do_registro(textos, autor_da_pr) for textos in do_head]
    return None if None in faltas else faltas[-1]


def secao_da_prova_no_corpo(corpo):
    return trecho_da_secao(linhas_do_corpo(corpo), SECAO_DA_PROVA)


def linhas_da_prova(trecho):
    return [linha.texto for linha in trecho if linha.vale and not CODIGO_INDENTADO.match(linha.crua)]


def marca_de_prova_depois(prova):
    return any(igual(texto.removesuffix(":"), PROVA_DEPOIS) for texto in prova)


def prova_depois_de_entrar(corpo):
    return marca_de_prova_depois(linhas_da_prova(secao_da_prova_no_corpo(corpo) or []))


def falta_da_prova_no_head(pr):
    falta = None if pr.prova else falta_da_prova(pr.corpo, pr.head)
    return falta if falta and (not pr.herdado or falta_da_prova(pr.corpo, pr.herdado)) else None


def falta_da_prova(corpo, head):
    trecho = secao_da_prova_no_corpo(corpo)
    if trecho is None:
        return f'atenção ALTA: o corpo não tem a seção "{SECAO_DA_PROVA}"'
    parcial = marca_de_prova_parcial("\n".join(linha.crua for linha in trecho))
    if parcial:
        return (
            f'atenção ALTA: a seção "{SECAO_DA_PROVA}" diz {parcial}: prova parcial não vale; '
            "prove o que falta e escreva a nota sem NÃO COBERTO nem BLOQUEADA"
        )
    prova = linhas_da_prova(trecho)
    sem_head = falta_do_head(prova, head, f'a seção "{SECAO_DA_PROVA}"')
    if sem_head:
        return f"atenção ALTA: {sem_head}"
    if marca_de_prova_depois(prova):
        return falta_da_prova_depois(prova)
    return falta_do_texto_da_prova(prova)


def falta_da_prova_depois(prova):
    faltam = [f'"{campo}:"' for campo in CAMPOS_DA_PROVA_DEPOIS if not valores_de(prova, campo)]
    if faltam:
        return f'atenção ALTA: "{PROVA_DEPOIS}" precisa das linhas com valor: {", ".join(faltam)}'
    return None


def falta_do_texto_da_prova(prova):
    explicacao = " ".join(
        t
        for t in prova
        if t
        and sem_caixa_nem_acento(t) not in ROTULOS_DA_PROVA_DEPOIS
        and not igual(t, FRASE)
        and not igual(t.split(":")[0], "Head")
    )
    if len(explicacao) >= MINIMO_DA_PROVA:
        return None
    return (
        f'atenção ALTA: a seção "{SECAO_DA_PROVA}" não explica o que foi provado '
        f"(escreva ao menos {MINIMO_DA_PROVA} caracteres sobre o que rodou e o que apareceu)"
    )


def e_sensivel(caminho):
    for sensivel in CAMINHOS_SENSIVEIS:
        if sensivel.endswith("/") and caminho.startswith(sensivel):
            return True
        if caminho == sensivel:
            return True
    return False


def caminhos_sensiveis(arquivos, do_repo=()):
    return [caminho for caminho in arquivos if e_sensivel(caminho) or caminhos_do_repo.casa(caminho, do_repo)]


def montar_quadro(textos, pr):
    do_corpo, falta = atencao_de(textos)
    do_revisor = risco_do_revisor(pr.registros, pr.head) or do_corpo
    atencao = maior_atencao(do_corpo or do_revisor, do_revisor)
    sensiveis = caminhos_sensiveis(pr.arquivos, pr.sensiveis_do_repo)
    sobe = do_revisor == "ALTA" and do_corpo != "ALTA"
    alta = atencao == "ALTA" or bool(sensiveis)
    return Quadro(do_corpo, falta, sensiveis, atencao, sobe, alta, caminhos_do_repo.aviso(pr.sensiveis_do_repo))


def falta_do_caminho_sensivel(quadro):
    if not quadro.sensiveis or quadro.do_corpo not in ATENCOES[:-1]:
        return None
    return (
        f"a PR mexe em caminho sensível, e isso conta como ALTA, mas o corpo diz {quadro.do_corpo}: "
        + "; ".join(quadro.sensiveis[:5])
        + quadro.aviso
    )


def falta_da_prova_da_pr(pr, quadro):
    falta = quadro.alta and falta_da_prova_no_head(pr)
    if not falta or not quadro.subiu_pelo_revisor:
        return falta or None
    return falta.replace(
        "atenção ALTA:",
        f"atenção ALTA (o revisor disse Risco: ALTA, o corpo diz {quadro.do_corpo or 'nada'}):",
        1,
    )


def mensagem_de_falha(pr, faltas):
    return "\n".join(
        [
            f"✗ O registro da PR não vale para o head {pr.head}:",
            *(f"    - {falta}" for falta in faltas),
            f"  Conserto: o formato de cada parte está em {MODELO}. O que está em comentário de HTML, em bloco de código "
            f"ou em citação não conta.",
            f"  Registrar a revisão e a prova com o head lido do GitHub: python -m {PUBLICADOR} --help",
        ]
    )


def faltas_da_conferencia(pr, quadro):
    if pr.entrega is None:
        return [falta_da_revisao(pr.registros, pr.head, pr.autor), falta_da_prova_da_pr(pr, quadro)]
    if veredito_que_reprova(com_veredito(pr.registros), pr.head):
        return [*pr.entrega, "um revisor reprovou este head: a entrega do dono não passa por cima"]
    return pr.entrega


def cartao_exigido(pr):
    desde, criada = instante(pr.cartao_desde), instante(pr.criada)
    return desde and (not criada or criada >= desde)


def conferir(pr):
    linhas = linhas_que_valem(pr.corpo)
    textos = [linha.texto for linha in linhas]
    quadro = montar_quadro(textos, pr)
    faltas = [
        quadro.falta,
        exige_categoria(pr) and falta_da_categoria(textos, ler_categorias()),
        falta_do_caminho_sensivel(quadro),
        falta_da_issue(linhas, pr.repositorio),
        *faltas_da_conferencia(pr, quadro),
    ]
    if cartao_exigido(pr):
        faltas.extend(faltas_do_cartao(pr.corpo))
    faltas = [falta for falta in faltas if falta]
    if faltas:
        mensagem = mensagem_de_falha(pr, faltas)
        if len(faltas) == 1 and isinstance(faltas[0], EsperaRevisao):
            return False, EsperaRevisao(mensagem)
        return False, mensagem
    if pr.entrega is not None:
        return True, f"registro da PR ok no head {pr.head}: entrega do dono, só arquivos novos, sem revisor"
    prova = texto_da_prova(pr) if quadro.alta else ""
    return True, f"registro da PR ok no head {pr.head}: atenção {quadro.atencao}, revisão {VEREDITO_LIMPO}{prova}"


def texto_da_prova(pr):
    return ", prova registrada pela revisão da Fábrica" if pr.prova else ", seção Prova real conferida"


class SoFaltaOSim(str):
    pass


def falta_da_prova_grave(pr):
    if falta := falta_da_prova_no_head(pr):
        return falta
    depois = pr.prova == DEPOIS or prova_depois_de_entrar(pr.corpo)
    if depois and not pr.adia_prova and not any(sim_registrado(r, pr.head) for r in pr.registros):
        return SoFaltaOSim("para adiar a prova de caso grave falta Sim do dono neste head")
    return None


def decidir(pr):
    todos = com_veredito(pr.registros)
    if ruim := veredito_que_reprova(todos, pr.head):
        return False, f"um registro deste head diz {ruim}; corrija e faça novo commit"
    if motivo := veto(pr, do_head_de(todos, pr.head)):
        return False, motivo
    ok, mensagem = conferir(pr)
    if grave(pr.arquivos):
        if ok and falta_da_revisao(pr.registros, pr.head, pr.autor):
            return False, "caso grave exige revisão independente CLEAN neste head"
        if ok and (falta := falta_da_prova_grave(pr)):
            return False, falta
        return ok, mensagem
    aviso = "" if ok else " (aviso: registro incompleto)\n" + "\n".join(mensagem.splitlines()[1:-1])
    return True, f"registro da PR ok no head {pr.head}: caso comum{aviso}"


def exigir_refs(cliente, corpo):
    repo = re.escape(cliente.repositorio)
    padrao = re.compile(rf"refs\s+https://github\.com/{repo}/issues/([1-9][0-9]*)", re.I)
    refs = {m[1] for linha in linhas_que_valem(corpo) if linha.puro and (m := padrao.fullmatch(linha.texto))}
    for numero in refs:
        dados = cliente.pedir("GET", f"issues/{numero}")
        if "pull_request" in dados or str(dados["number"]) != numero:
            raise ErroDoGitHub(f"Refs #{numero} aponta para uma PR ou para outra issue")


def ler_da_api(env):
    cliente = Cliente(env)
    dados = ler_pr(cliente, env["PR"])
    if grave(dados.get("arquivos")):
        exigir_refs(cliente, dados["corpo"])
        dados["adia_prova"] = adia_prova(cliente, env["PR"], dados)
    dados["sim_do_pedido"] = julgado(cliente, env["PR"], dados)
    checkout = env.get("GITHUB_WORKSPACE")
    actions = env.get("GITHUB_ACTIONS") == "true"
    if actions and not checkout:
        raise ErroDoGitHub("sem GITHUB_WORKSPACE para consultar o histórico da base")
    return pr_lida(dados, env["GITHUB_REPOSITORY"], checkout or ".", exigir_historico=actions)


def main(env):
    head = str(env.get("HEAD", "")).strip().lower()
    if not env.get("GITHUB_REPOSITORY") or not re.fullmatch(r"\d+", env.get("PR", "")) or not SHA_INTEIRO.match(head):
        print(USO)
        return 2
    try:
        pr = ler_da_api(env)
    except ErroDoGitHub as erro:
        print(f"✗ Não consegui ler a PR {env['PR']} no GitHub: {erro}")
        return 2
    if pr.head != head:
        print(
            f"✗ O head da PR agora é {pr.head}, não {head}: um commit novo chegou durante a execução; rode o check de novo."
        )
        return 1
    ok, mensagem = decidir(pr)
    if isinstance(mensagem, EsperaRevisao) and env.get("GITHUB_ACTIONS") == "true":
        print(f"::error title={mensagem.titulo}::{mensagem.motivo}")
        if env.get("GITHUB_STEP_SUMMARY"):
            with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as resumo:
                print(f"## {mensagem.titulo}\n\n{mensagem.motivo}", file=resumo)
    print(mensagem)
    return 0 if ok else 1


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main(dict(os.environ)))
