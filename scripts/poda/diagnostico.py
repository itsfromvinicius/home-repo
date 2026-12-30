import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from scripts.poda import arquitetura, caminhos, candidatos, custo
from scripts.poda.referencia import Arvore, Recusa, raiz_do_repositorio
from scripts.poda.texto import afirmacoes


@dataclass(frozen=True)
class Quebrado:
    arquivo: str
    linha: int
    citado: str
    novo: bool


@dataclass(frozen=True)
class Repeticao:
    frase: str
    onde: tuple
    nova: bool


@dataclass(frozen=True)
class Laudo:
    lidos: tuple
    fora: tuple
    quebrados: tuple
    repeticoes: tuple
    sem_alvo: tuple
    alheios: tuple
    custo: custo.Custo
    fontes: tuple
    sobreposicoes: tuple


def _relativo(raiz, pedido):
    absoluto = Path(pedido) if Path(pedido).is_absolute() else raiz / pedido
    pasta = absoluto.parent.resolve()
    if not pasta.is_relative_to(raiz):
        raise Recusa(f"{pedido}: está fora do repositório")
    return (pasta / absoluto.name).relative_to(raiz).as_posix()


def _separar(arvore, frente):
    lidos, fora = {}, []
    for caminho in frente:
        texto = arvore.texto_agora(caminho)
        if texto is None and caminho not in arvore.arquivos_antes:
            raise Recusa(f"{caminho}: não é arquivo nem agora nem na referência")
        if texto is None:
            fora.append((caminho, "apagado ou deixou de ser arquivo desde a referência"))
        elif not caminho.lower().endswith(".md"):
            fora.append((caminho, "não é .md"))
        else:
            lidos[caminho] = texto
    return lidos, fora


def _quebrados(arvore, lidos):
    achados = set(caminhos.links_markdown(arvore, set(lidos)))
    for caminho, texto in lidos.items():
        achados.update(caminhos.entre_crases(arvore, caminho, texto))
    antes = {nome: caminhos.quebrados_antes(arvore, nome) for nome in {a for a, _, _ in achados}}
    return tuple(
        Quebrado(arquivo, linha, citado, citado not in antes[arquivo]) for arquivo, linha, citado in sorted(achados)
    )


def _repeticoes(arvore, lidos):
    onde = defaultdict(list)
    for caminho, texto in lidos.items():
        for linha, frase in afirmacoes(texto):
            onde[frase].append((caminho, linha))
    antes = Counter(frase for caminho in lidos for _, frase in afirmacoes(arvore.texto_antes(caminho)))
    return tuple(
        Repeticao(frase, tuple(lugares), len(lugares) > antes[frase])
        for frase, lugares in onde.items()
        if len(lugares) > 1
    )


def diagnosticar(pedido):
    raiz = raiz_do_repositorio(pedido.raiz)
    frente = list(dict.fromkeys(_relativo(raiz, p) for p in pedido.arquivos))
    with tempfile.TemporaryDirectory(prefix="poda-") as pasta:
        arvore = Arvore(raiz, pedido.ref, frente, pasta)
        lidos, fora = _separar(arvore, frente)
        mapa = arquitetura.mapear(arvore, frente, lidos) if pedido.cenario == "arquitetura" else ((), ())
        return Laudo(
            tuple(lidos),
            tuple(fora),
            _quebrados(arvore, lidos),
            _repeticoes(arvore, lidos),
            candidatos.comandos_sem_alvo(arvore, lidos),
            candidatos.sem_palavra_da_tarefa(lidos, pedido.tarefa),
            custo.medir(arvore, frente, lidos),
            *mapa,
        )
