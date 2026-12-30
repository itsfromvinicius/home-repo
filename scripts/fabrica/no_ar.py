import argparse
import ast
import datetime
import json
import os
import re
import sys
from pathlib import Path

LISTA = Path(__file__).with_name("no-ar.json")
VALE_DIAS = 14
SEMPRE = re.compile(r"scripts/(crew|secondmate)\w*\.py|\.pi/.+\.(ts|js|mjs)")
CITADO = re.compile(r"\bscripts(?:[./][\w-]+)+")
CODIGO = (".py", ".sh", ".mjs", ".js", ".ts")
SOLTO = re.compile(r"[\w./-]*\w\.(?:py|sh|mjs|js)\b")
DE_FORA = re.compile(r"/[^\s\"';]+\.(?:py|sh|mjs|js)\b")


def candidatos(base):
    return [base, base + ".py", base + ".sh", base + ".mjs", base + "/__init__.py", base + "/__main__.py"]


def resolver(nome, arquivos):
    partes = [parte for parte in re.split(r"[./]", re.sub(r"\.(py|sh|mjs|js|json)$", "", nome)) if parte]
    niveis = ["/".join(partes[:fim]) for fim in range(len(partes), 1, -1)]
    pacotes = {f"{nivel}/__init__.py" for nivel in niveis} & arquivos
    achados = (set(candidatos(nivel)) & arquivos for nivel in niveis)
    return ({nome} & arquivos) | pacotes | next((achado for achado in achados if achado), set())


def importados(caminho, texto):
    try:
        arvore = ast.parse(texto)
    except (SyntaxError, ValueError):
        return set()
    pasta = caminho.split("/")[:-1]
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            nomes |= {apelido.name for apelido in no.names}
        if isinstance(no, ast.ImportFrom):
            base = ".".join(pasta[: len(pasta) - no.level + 1]) if no.level else ""
            modulo = ".".join(parte for parte in (base, no.module) if parte)
            nomes |= {f"{modulo}.{apelido.name}" for apelido in no.names}
    return {nome for nome in nomes if nome.startswith("scripts.")}


def citados(caminho, texto):
    return set(CITADO.findall(texto)) | (importados(caminho, texto) if caminho.endswith(".py") else set())


def arquivos_de(raiz):
    pastas = (raiz / "scripts", raiz / ".pi")
    return {str(a.relative_to(raiz)) for pasta in pastas if pasta.is_dir() for a in pasta.rglob("*")
            if a.is_file() and not {"__pycache__", "node_modules"} & set(a.parts)}


def ler(caminho):
    return caminho.read_text(encoding="utf-8", errors="replace")


def soltos(texto, arquivos):
    finais = tuple("/" + nome.rpartition("../")[2].lstrip("./") for nome in set(SOLTO.findall(texto)))
    return {arquivo for arquivo in arquivos if arquivo.endswith(finais)} if finais else set()


def usados_por(raiz, caminho, arquivos):
    arquivo = raiz / caminho
    if not caminho.endswith(CODIGO) or not arquivo.is_file():
        return set()
    texto = ler(arquivo)
    return soltos(texto, arquivos).union(*(resolver(nome, arquivos) for nome in citados(caminho, texto)))


def alcance(raiz, sementes, novos=()):
    arquivos = arquivos_de(raiz) | set(novos)
    fila = [a for nome in sementes for a in resolver(nome, arquivos)]
    vistos = set()
    while fila:
        atual = fila.pop()
        if atual not in vistos:
            vistos.add(atual)
            fila += usados_por(raiz, atual, arquivos)
    return vistos


def no_ar(raiz, lista, novos=()):
    fixos = {a for a in arquivos_de(raiz) if SEMPRE.fullmatch(a) and "/test_" not in a}
    return alcance(raiz, set(lista.get("usa") or ()) | fixos, novos)


def preso(caminho, vivos):
    pasta, _, nome = caminho.rpartition("/")
    partes = pasta.split("/")
    faz_sombra = any("/".join(partes[:n]) + ".py" in vivos for n in range(1, len(partes) + 1))
    dado_ao_lado = not nome.endswith((".py", ".md")) and any(vivo.rpartition("/")[0] == pasta for vivo in vivos)
    return caminho in vivos or faz_sombra or dado_ao_lado


def falta_da_lista(lista, hoje):
    try:
        medida = datetime.date.fromisoformat(lista["medida"])
    except (KeyError, TypeError, ValueError):
        return "a lista do que está no ar não tem data"
    idade = (hoje - medida).days
    return None if 0 <= idade <= VALE_DIAS and lista.get("usa") else f"a lista do que está no ar tem {idade} dias; meça de novo na VPS"


def avisos(raiz, lista, caminhos, hoje):
    vivos = no_ar(raiz, lista, caminhos)
    ligados = [caminho for caminho in caminhos if preso(caminho, vivos)]
    vencida = falta_da_lista(lista, hoje)
    return ([vencida] if vencida else []) + [f"um serviço ligado usa {caminho}" for caminho in ligados]


def sementes_do_servico(texto, casa):
    texto = texto.replace("%h", str(casa))
    linhas = re.findall(r"(?m)^(?:Exec\w+|WorkingDirectory)=.*$", texto)
    comando = "\n".join(linhas)
    pastas = {Path(p) for p in re.findall(r"(?m)^WorkingDirectory=-?(\S+)", comando) + re.findall(r"\bcd (/[^\s;]+)", comando)}
    nomes = set(CITADO.findall(comando))
    for solto in map(Path, DE_FORA.findall(comando)):
        if "/scripts/" not in str(solto) and solto.is_file():
            nomes |= set(CITADO.findall(ler(solto)))
    return nomes, pastas


def medir(unidades, casa, raiz):
    servicos = [sementes_do_servico(ler(unidade), casa) for unidade in sorted(unidades.glob("*.service"))]
    usa = set().union(*(nomes for nomes, _ in servicos))
    daqui = alcance(raiz, usa)
    for nomes, pastas in servicos:
        for pasta in pastas:
            if nomes and (pasta / "scripts").is_dir():
                usa |= alcance(pasta, nomes) - daqui
    return sorted(usa)


def main(argv=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.fabrica.no_ar", description="Mede, na VPS, o que os serviços ligados usam do repositório.")
    analisador.add_argument("--gravar", action="store_true", help=f"escreve {LISTA.name}; sem isso, só mostra")
    args = analisador.parse_args(argv)
    casa = Path.home()
    usa = medir(casa / ".config/systemd/user", casa, LISTA.parents[2])
    if not usa:
        print("✗ não achei serviço que use o repositório: rode na VPS, com o usuário dos serviços")
        return 1
    texto = json.dumps({"medida": datetime.datetime.now(datetime.UTC).date().isoformat(), "usa": usa}, ensure_ascii=False, indent=2) + "\n"
    if args.gravar:
        LISTA.write_text(texto, encoding="utf-8")
    print(texto if not args.gravar else f"gravei {len(usa)} nomes em {os.path.relpath(LISTA)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
