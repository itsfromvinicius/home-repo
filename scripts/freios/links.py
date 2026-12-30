import posixpath
import re
from pathlib import Path
from urllib.parse import unquote

from scripts.freios.contexto import Achado
from scripts.freios.registro_texto import proxima_cerca

ID = "links"
TITULO = "Links relativos e caminhos explícitos de SKILL.md entre crases nos .md precisam existir no git"
CONSERTO = (
    "Corrija o caminho do link, ou crie o arquivo para o qual ele aponta. "
    "O caminho parte da pasta do .md. Entre crases, .agents/skills/ e .claude/skills/ partem da raiz do git."
)
CERCA = re.compile(r"^[ \t]*(`{3,}|~{3,})")
TRECHO = re.compile(r"(?<![\\`])(`+)(?!`)(.*?)(?<!`)\1(?!`)")
CAMINHO_DE_SKILL = re.compile(r"(?:\.(?:agents|claude)/skills/|\.\.?/)(?:[\w.-]+/)*SKILL\.md")
CODIGO_EM_LINHA = re.compile(r"(`+)[^`\n]*?\1")
LINK_EM_LINHA = re.compile(r"\]\(\s*<?([^()\s>]+(?:\([^()\s]*\)[^()\s>]*)*)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
LINK_DE_REFERENCIA = re.compile(r"^[ \t]{0,3}\[[^\]\n]+\]:[ \t]*<?(\S+?)>?(?:[ \t]+.*)?$", re.M)
ESQUEMA = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def linhas_de_prosa(texto):
    cerca = None
    for numero, linha in enumerate(texto.splitlines(), 1):
        marca = CERCA.match(linha)
        if cerca is None and marca and marca[1].startswith("`") and "`" in linha[marca.end() :]:
            marca = None
        if not marca and cerca is None:
            yield numero, linha
        cerca = proxima_cerca(cerca, marca, linha)


def sem_codigo(texto):
    linhas = [""] * len(texto.splitlines())
    for numero, linha in linhas_de_prosa(texto):
        linhas[numero - 1] = CODIGO_EM_LINHA.sub(lambda m: " " * len(m.group(0)), linha)
    return "\n".join(linhas)


def destinos(texto):
    limpo = sem_codigo(texto)
    achados = []
    for padrao in (LINK_EM_LINHA, LINK_DE_REFERENCIA):
        for m in padrao.finditer(limpo):
            achados.append((limpo.count("\n", 0, m.start()) + 1, m.group(1)))
    return sorted(achados)


def caminho_do_destino(origem, destino):
    if not destino or destino.startswith(("#", "/")) or ESQUEMA.match(destino):
        return None
    sem_ancora = re.split(r"[#?]", destino, maxsplit=1)[0]
    if not sem_ancora:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(origem), unquote(sem_ancora)))


def _citacoes_de_skill(origem, texto):
    for numero, linha in linhas_de_prosa(texto):
        for trecho in TRECHO.finditer(linha):
            citado = trecho[2].strip(" ")
            if not CAMINHO_DE_SKILL.fullmatch(citado):
                continue
            pasta = posixpath.dirname(origem) if citado.startswith(("./", "../")) else ""
            alvo = posixpath.normpath(posixpath.join(pasta, citado))
            if not alvo.startswith("../"):
                yield numero, citado, alvo


def _arquivo_no_indice(ctx, alvo):
    for _ in range(16):
        if alvo in ctx.arquivos:
            return True
        for atalho, destino in ctx.links.items():
            if alvo == atalho or alvo.startswith(atalho + "/"):
                pasta = posixpath.dirname(atalho)
                alvo = posixpath.normpath(posixpath.join(pasta, destino) + alvo[len(atalho) :])
                break
        else:
            return False
    return False


def verificar(ctx):
    achados = []
    for caminho in sorted(ctx.arquivos):
        if Path(caminho).suffix.lower() != ".md" or ctx.excecao(ID, caminho):
            continue
        texto = ctx.texto(ctx.arquivos[caminho])
        if texto is None:
            continue
        for linha, destino in destinos(texto):
            alvo = caminho_do_destino(caminho, destino)
            if alvo is not None and not ctx.existe(alvo):
                achados.append(
                    Achado(ID, caminho, f"o link {destino} não aponta para um arquivo do repositório", linha)
                )
        for linha, citado, alvo in _citacoes_de_skill(caminho, texto):
            if not _arquivo_no_indice(ctx, alvo):
                achados.append(
                    Achado(ID, caminho, f"o skill {citado} não aponta para um arquivo do repositório", linha)
                )
    return achados
