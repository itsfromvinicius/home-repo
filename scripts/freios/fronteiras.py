import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.freios import fronteiras_curta, fronteiras_js, fronteiras_python
from scripts.freios.contexto import Achado
from scripts.freios.fronteiras_mapa import JS, LISTA, RAIZ_PYTHON, entradas_js, ler_listas, nome_python, pastas_sem_init
from scripts.freios.git import caminhos_na_ref, git, ponto_de_comparacao

ID = "fronteiras"
TITULO = "Módulo importa o outro só pela entrada, e sem ciclo"
CONSERTO = (
    f"Importe pela entrada que a mensagem mostra. Se o arquivo deve mesmo ser público, ponha-o em «entradas» de {LISTA}. "
    "«conhecidas» só encolhe: o CI confere com a lista da main."
)


def _python(ctx):
    return [c for c in ctx.arquivos if c.startswith(f"{RAIZ_PYTHON}/") and c.endswith(".py")]


def _js(ctx):
    return [c for c in ctx.arquivos if c.endswith(JS)]


def _disco_igual_ao_stage(ctx, sufixos):
    saida = git(ctx.raiz, "status", "--porcelain", "-z", "--no-renames", "-uall").decode("utf-8", errors="replace")
    return not any(linha[1:2] != " " and linha.endswith(sufixos) for linha in saida.split("\0") if linha)


def _raiz_para_ler(ctx, caminhos, sufixos, pasta):
    sem_init = pastas_sem_init(caminhos) if ".py" in sufixos else []
    if not sem_init and _disco_igual_ao_stage(ctx, sufixos):
        return ctx.raiz
    destino = Path(pasta) / "stage"
    destino.mkdir()
    git(ctx.raiz, "checkout-index", "-z", "--stdin", f"--prefix={destino}/", entrada="\0".join(caminhos).encode())
    for sem in sem_init:
        (destino / sem / "__init__.py").touch()
    return destino


def _pular(ctx, ferramenta, instalar):
    ctx.avisos.append(f"{ferramenta}: não instalado, pulado (rode {instalar})")
    ctx.sem_conferir[ID] = f"fronteiras com {ferramenta}"
    return []


def _falhou(ferramenta, resposta):
    texto = "\n".join((resposta.stdout + "\n" + resposta.stderr).strip().splitlines()[-15:])
    return [Achado(ID, "", f"{ferramenta} não terminou:\n{texto}")]


def _por_onde(entradas):
    return (
        f"entre por {', '.join(sorted(entradas))}"
        if entradas
        else f"esse módulo ainda não tem entrada, ponha a dele em «entradas» de {LISTA}"
    )


def _achados_da_entrada(quebras, modulos):
    dono = {nome_python(c): m for m in modulos.values() for c in m.arquivos}
    achados = []
    for origem, destino, linha in quebras:
        entradas = {
            nome_python(c)
            for c in dono[destino].entradas
            if c in dono[destino].arquivos and not c.endswith("__init__.py")
        }
        detalhe = f"importa {destino}, que é de dentro de {dono[destino].pasta}: {_por_onde(entradas)}"
        achados.append(Achado(ID, f"{origem.replace('.', '/')}.py", detalhe, linha))
    return achados


def _conferir_python(ctx, listas):
    caminhos = _python(ctx)
    if not caminhos:
        return []
    if fronteiras_python.executavel() is None:
        return _pular(ctx, "import-linter", "python -m pip install -r scripts/freios/requirements.txt")
    with tempfile.TemporaryDirectory(prefix="fronteiras-") as pasta:
        raiz = _raiz_para_ler(ctx, caminhos, (".py",), pasta)
        modulos, resposta = fronteiras_python.rodar(raiz, caminhos, listas, pasta)
    quebras, sobras, elos = fronteiras_python.ler_saida(resposta.stdout)
    achados = _achados_da_entrada(quebras, modulos)
    achados += [
        Achado(ID, "", f"ciclo: {a} -> {b}; um dos dois lados tem de deixar de importar o outro") for a, b in elos
    ]
    if "Contracts:" not in resposta.stdout or (resposta.returncode and not achados):
        return _falhou("import-linter", resposta)
    ainda = {linha for grupo in listas[1]["conhecidas"].values() for linha in grupo}
    return achados + [
        Achado(ID, LISTA, f"«{s}» já não existe: apague a linha de «conhecidas»") for s in sobras if s in ainda
    ]


def _conferir_js(ctx, listas):
    caminhos = _js(ctx)
    if not caminhos:
        return []
    if not fronteiras_js.instalado():
        return _pular(ctx, "dependency-cruiser", "python3 scripts/freios/dependencias.py")
    entradas = listas[1]["entradas"]
    prefixos = listas[0]["prefixos_js"]
    with tempfile.TemporaryDirectory(prefix="fronteiras-") as pasta:
        raiz = _raiz_para_ler(ctx, caminhos, JS, pasta)
        arquivo = Path(pasta) / "fronteiras.config.json"
        arquivo.write_text(json.dumps(fronteiras_js.configuracao(caminhos, entradas, prefixos)), encoding="utf-8")
        resposta = fronteiras_js.rodar(ctx.raiz, raiz, arquivo, caminhos)
    try:
        achadas = fronteiras_js.violacoes(resposta)
    except (ValueError, KeyError):
        return _falhou("dependency-cruiser", resposta)
    return [Achado(ID, a, _texto_js(b, regra, entradas_js(regra, entradas, prefixos))) for a, b, regra in achadas]


def _texto_js(destino, regra, entradas):
    if regra == "ciclo":
        return f"ciclo com {destino}: um dos dois lados tem de deixar de importar o outro"
    return f"importa {destino}, que é de dentro de {regra}: {_por_onde(entradas)}"


def _conferir_o_stage(ctx, listas):
    no_stage = {e.caminho for e in ctx.alvos}
    achados = []
    python, js = _python(ctx), _js(ctx)
    alvos_python = [c for c in python if c in no_stage]
    alvos_js = [c for c in js if c in no_stage]
    if not alvos_python and not alvos_js:
        return []
    ctx.avisos.append("fronteiras: no commit só os imports do stage; ciclos ficam para o CI")
    if alvos_python:
        modulos, quebras, ilegiveis = fronteiras_curta.quebras_python(ctx, python, alvos_python, listas)
        achados += _achados_da_entrada(quebras, modulos)
        achados += [Achado(ID, c, f"a leitura dos imports não terminou: {erro}") for c, erro in ilegiveis]
    for origem, destino, regra, linha in fronteiras_curta.quebras_js(ctx, js, alvos_js, listas):
        entradas = entradas_js(regra, listas[1]["entradas"], listas[0]["prefixos_js"])
        achados.append(Achado(ID, origem, _texto_js(destino, regra, entradas), linha))
    return achados


def _lista_apagada(ctx):
    ponto = ponto_de_comparacao(ctx.raiz, ctx.base)
    if ponto and caminhos_na_ref(ctx.raiz, ponto, LISTA):
        return [Achado(ID, LISTA, "a main tem esta lista e a branch a apagou: traga de volta")]
    if ponto and caminhos_na_ref(ctx.raiz, ctx.base, LISTA):
        ctx.avisos.append(
            "fronteiras: esta mudança saiu da base antes da lista de módulos; nada é cobrado até trazer a base"
        )
    return []


def verificar(ctx):
    if LISTA not in ctx.arquivos:
        return _lista_apagada(ctx)
    listas = ler_listas(ctx)
    if ctx.execucao == "commit":
        return _conferir_o_stage(ctx, listas)
    with ThreadPoolExecutor(2) as linhas:
        partes = [linhas.submit(parte, ctx, listas) for parte in (_conferir_python, _conferir_js)]
        return [achado for parte in partes for achado in parte.result()]
