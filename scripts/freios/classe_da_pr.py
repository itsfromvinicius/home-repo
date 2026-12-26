import posixpath
import subprocess
from dataclasses import dataclass

from scripts.freios.entrega_do_dono import COMUM, REGRAS_DE_AGENTE, git
from scripts.freios.teste_mais_fraco import enfraqueceu

BASE = "main"
DOCUMENTOS = "docs/"
DOCUMENTOS_DE_AGENTE = ("docs/agents/", "docs/chefes/")
CODIGO_LIVRE = ("scripts/video/", "scripts/pesquisa/", "scripts/radar/", "scripts/imagem_post/", "scripts/decisoes/")
CODIGO_RESERVADO = ("scripts/video/publicar/",)
EXTENSOES_DO_CONSERTO = (".py", ".ts", ".js", ".mjs", ".css", ".html")
LINHAS_DO_CONSERTO = 50
JUNCOES = 20
SO_DOCUMENTO = "só documento"
SO_TESTE = "só teste"
SEM_PORTA = (SO_DOCUMENTO, SO_TESTE)


@dataclass(frozen=True)
class Mudanca:
    caminho: str
    modos: tuple
    estado: str


def rodar(pasta, *comando):
    return subprocess.run(["git", "-C", pasta, *comando], capture_output=True, text=True, encoding="utf-8", check=False)


def juncao(pasta, um, outro):
    bases = rodar(pasta, "merge-base", "--all", um, outro)
    if bases.returncode or len(bases.stdout.split()) != 1:
        return None
    feita = rodar(pasta, "merge-tree", "--write-tree", "--no-messages", um, outro)
    return feita.stdout.strip() if feita.returncode == 0 else None


def lidas(pasta, antes, depois):
    crua = git(pasta, "diff", "--raw", "--no-renames", "-z", antes, depois).decode("utf-8", "replace")
    partes = crua.split("\0")[:-1]
    for dados, caminho in zip(partes[::2], partes[1::2], strict=True):
        velho, novo, _, _, estado = dados.lstrip(":").split(" ")
        yield Mudanca(caminho, tuple(modo for modo in (velho, novo) if modo != "000000"), estado)


def eh_documento(caminho):
    nome = posixpath.basename(caminho).lower()
    de_agente = nome.startswith((*REGRAS_DE_AGENTE, "coding_standards", "skill."))
    return (
        caminho.startswith(DOCUMENTOS)
        and caminho.endswith(".md")
        and not de_agente
        and not caminho.startswith(DOCUMENTOS_DE_AGENTE)
    )


def eh_livre(caminho):
    return caminho.startswith(CODIGO_LIVRE) and not caminho.startswith(CODIGO_RESERVADO)


def eh_teste(caminho):
    return posixpath.basename(caminho).startswith("test_") and caminho.endswith(".py")


def testes_firmes(pasta, antes, depois, mudancas_de_teste):
    for mudanca in mudancas_de_teste:
        if mudanca.estado not in ("A", "M"):
            return False
        velho = git(pasta, "cat-file", "blob", f"{antes}:{mudanca.caminho}") if mudanca.estado == "M" else b""
        if enfraqueceu(velho, git(pasta, "cat-file", "blob", f"{depois}:{mudanca.caminho}")):
            return False
    return True


def linhas_mudadas(pasta, antes, depois):
    contas = git(pasta, "diff", "--numstat", "--no-renames", "--no-textconv", "-z", antes, depois).decode(
        "utf-8", "replace"
    )
    numeros = [linha.split("\t")[:2] for linha in contas.split("\0") if linha]
    if any("-" in par for par in numeros):
        return None
    return sum(int(mais) + int(menos) for mais, menos in numeros)


def eh_conserto(pasta, antes, depois, vistas):
    codigo = [m for m in vistas if not eh_teste(m.caminho)]
    if not all(m.estado == "M" and m.caminho.endswith(EXTENSOES_DO_CONSERTO) for m in codigo):
        return False
    linhas = linhas_mudadas(pasta, antes, depois)
    return linhas is not None and linhas <= LINHAS_DO_CONSERTO


def classe_do_diff(pasta, antes, depois):
    vistas = list(lidas(pasta, antes, depois))
    if (
        not vistas
        or any(modo not in COMUM for m in vistas for modo in m.modos)
        or any(len(set(m.modos)) > 1 for m in vistas)
    ):
        return None
    if all(eh_documento(m.caminho) for m in vistas):
        return SO_DOCUMENTO
    if not all(eh_livre(m.caminho) for m in vistas):
        return None
    if not testes_firmes(pasta, antes, depois, [m for m in vistas if eh_teste(m.caminho)]):
        return None
    if all(eh_teste(m.caminho) for m in vistas):
        return SO_TESTE
    return f"conserto de até {LINHAS_DO_CONSERTO} linhas" if eh_conserto(pasta, antes, depois, vistas) else None


def classe_leve(base, head, pasta):
    if base != BASE:
        return None
    try:
        arvore = juncao(pasta, f"origin/{base}", head)
        return classe_do_diff(pasta, f"origin/{base}", arvore) if arvore else None
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


def antes_da_juncao(base, head, pasta):
    pais = git(pasta, "rev-list", "--parents", "-n", "1", head).decode().split()[1:]
    if len(pais) != 2 or git(pasta, "rev-list", "-n", "1", pais[1], "--not", f"origin/{base}"):
        return None
    arvore = git(pasta, "rev-parse", f"{head}^{{tree}}").decode().strip()
    return pais[0] if juncao(pasta, *pais) == arvore else None


def heads_equivalentes(base, head, pasta):
    achados = []
    try:
        while len(achados) < JUNCOES and (head := antes_da_juncao(base, head, pasta)):
            achados.append(head)
    except (OSError, subprocess.CalledProcessError):
        return []
    return achados
