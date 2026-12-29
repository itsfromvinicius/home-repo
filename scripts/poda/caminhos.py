import posixpath
import re
import subprocess
import sys
from pathlib import Path

from scripts.freios.links import caminho_do_destino, destinos, linhas_de_prosa
from scripts.poda.referencia import Recusa, candidatos_de_caminho

FREIOS = Path(__file__).resolve().parents[1] / "freios" / "freios.py"
ENTRE_CRASES = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
NAO_E_CAMINHO = re.compile(r"[\s<>*?{}$|=,;()\[\]\"'\\…]|\.\.\.|^[-/~#@]|:")
LINHA_OU_ANCORA = re.compile(r"(#.*|(:\d+)+)$")
ACHADO_DO_FREIO = re.compile(r"^    (?P<arquivo>.+?):(?P<linha>\d+): o link (?P<destino>.+) não aponta para ")


def _caminho_citado(trecho):
    citado = LINHA_OU_ANCORA.sub("", trecho)
    return None if "/" not in citado.rstrip("/") or NAO_E_CAMINHO.search(citado) else citado


def _quebrado_entre_crases(arvore, origem, citado):
    candidatos = candidatos_de_caminho(origem, citado)
    if any(arvore.existe(c) for c in candidatos):
        return False
    com_pasta_real = [c for c in candidatos if posixpath.dirname(c) in arvore.agora | arvore.antes]
    return bool(com_pasta_real) and not any(arvore.ignorado(c) for c in com_pasta_real)


def citacoes(texto):
    for numero, linha in linhas_de_prosa(texto):
        for trecho in ENTRE_CRASES.findall(linha):
            citado = _caminho_citado(trecho)
            if citado:
                yield numero, citado


def entre_crases(arvore, origem, texto):
    return [(origem, n, c) for n, c in citacoes(texto) if _quebrado_entre_crases(arvore, origem, c)]


def links_markdown(arvore, arquivos):
    comando = [sys.executable, "-X", "utf8", str(FREIOS), "--tudo", "--so", "links", "--completo"]
    comando += ["--raiz", str(arvore.raiz)]
    resposta = subprocess.run(comando, env=arvore.ambiente, capture_output=True, check=False)
    saida = resposta.stdout.decode("utf-8", errors="replace")
    achados = [m for m in map(ACHADO_DO_FREIO.match, saida.splitlines()) if m]
    if resposta.returncode != 0 and not achados:
        erro = resposta.stderr.decode("utf-8", errors="replace").strip() or saida.strip()
        raise Recusa(f"o freio links não terminou:\n{erro}")
    return [(m["arquivo"], int(m["linha"]), m["destino"]) for m in achados if m["arquivo"] in arquivos]


def quebrados_antes(arvore, origem):
    antigo = arvore.renomeados.get(origem, origem)
    texto = arvore.texto_antes(antigo)
    quebrados = {c for _, c in citacoes(texto) if not arvore.antes.intersection(candidatos_de_caminho(antigo, c))}
    for _, destino in destinos(texto):
        relativo = caminho_do_destino(antigo, destino)
        if relativo is not None and relativo not in arvore.antes:
            quebrados.add(destino)
    return quebrados
