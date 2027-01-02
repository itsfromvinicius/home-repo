import ast
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import chdir, suppress
from pathlib import Path

PASTA = "MUTAR_ORDEM"
COLETAR = "MUTAR_COLETAR"
TESTE = "MUTAR_TESTE"
LINHAS = "MUTAR_LINHAS"
OBRIGATORIOS = "MUTAR_OBRIGATORIOS"
ORCAMENTO = "MUTAR_ORCAMENTO"
DEMOROU = "demorou sem mutante"
SEM_PRAZO = "não coube no prazo"
MINIMO_DO_TETO_S = 5
LIGA_NO_FILHO = "COVERAGE_PROCESS_START"
FILHO_NAO_GRAVA = {"os.fork", "os.forkpty", "os.kill", "os.killpg"}
PASTA_DO_VITEST = ".sandcastle"
VITEST = (
    "env",
    "-u",
    "FABRICA_MEDIDA",
    "-u",
    "GITHUB_ACTIONS",
    f"{PASTA_DO_VITEST}/node_modules/.bin/vitest",
    "run",
    "--root",
    PASTA_DO_VITEST,
    "--bail",
    "1",
    "--no-cache",
    "--fsModuleCache=false",
)
CONFIG = "[run]\nparallel = true\ncontext = ${{{teste}}}\ndata_file = {dados}\ninclude =\n    */{fonte}\n"


def nome_do_mapa(arquivo):
    return arquivo.replace("/", "__") + ".mapa.json"


def linhas_trocadas(arquivo):
    feito = subprocess.run(["git", "diff", "-U0", "HEAD", "--", arquivo], capture_output=True, text=True)
    linhas = []
    for linha in feito.stdout.splitlines():
        if linha.startswith("@@ -"):
            inicio, _, quantas = linha.split()[1][1:].partition(",")
            linhas += range(int(inicio), int(inicio) + max(1, int(quantas or 1)))
    return linhas


def _ler_json(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(caminho, dados):
    with tempfile.NamedTemporaryFile("w", dir=Path(caminho).parent, delete=False, encoding="utf-8") as saida:
        json.dump(dados, saida)
    os.replace(saida.name, caminho)


def _matadores(pasta, arquivo, linhas):
    return [Path(pasta, f"{nome_do_mapa(arquivo)}.matou-{linha}") for linha in linhas]


def ler_mapa(pasta, arquivo):
    return _ler_json(Path(pasta, nome_do_mapa(arquivo)))


def _cabecalhos(arquivo):
    try:
        arvore = ast.parse(Path(arquivo).read_bytes())
    except (OSError, SyntaxError, ValueError):
        return []
    faixas = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.stmt | ast.excepthandler):
            corpo = getattr(no, "body", None)
            fim = max(no.lineno, corpo[0].lineno - 1) if corpo else no.end_lineno
            faixas.append(range(no.lineno, fim + 1))
    return faixas


def selecionar(mapa, arquivo, linhas):
    vistas, soltas = mapa.get("linhas", {}), set(mapa.get("soltas", []))
    if not linhas or mapa.get("tudo"):
        return None
    faixas, escolhidos = _cabecalhos(arquivo), set(mapa.get("cegos", []))
    for linha in linhas:
        comando = {str(n) for faixa in faixas if linha in faixa for n in faixa} | {str(linha)}
        if comando & soltas or not comando & vistas.keys():
            return None
        escolhidos.update(*(vistas.get(n, []) for n in comando))
    return escolhidos


def prioridade(pasta, arquivo, linhas):
    mapa = ler_mapa(pasta, arquivo)
    ultimos = [_ler_json(c).get("teste") for c in _matadores(pasta, arquivo, linhas)]
    passam = {teste for linha in linhas for teste in mapa.get("linhas", {}).get(str(linha), [])}
    tempos = mapa.get("tempos", {})
    ordem = [t for t in ultimos if t] + sorted(passam, key=lambda t: (tempos.get(t, 0), t))
    return {teste: posicao for posicao, teste in reversed(list(enumerate(ordem)))}


def achatar(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from achatar(item)
        else:
            yield item


def ordenar(testes, prioridades):
    classes = {}
    for teste in testes:
        classes.setdefault(type(teste), []).append(teste)
    ultimo = len(prioridades)

    def peso(teste):
        return prioridades.get(teste.id(), ultimo)

    grupos = sorted(classes.values(), key=lambda grupo: min(map(peso, grupo)))
    return [teste for grupo in grupos for teste in sorted(grupo, key=peso)]


class Carregador(unittest.TestLoader):
    def __init__(self, prioridades, escolhidos):
        super().__init__()
        self.prioridades = prioridades
        self.escolhidos = escolhidos

    def loadTestsFromNames(self, names, module=None):
        testes = list(achatar(super().loadTestsFromNames(names, module)))
        if self.escolhidos is not None:
            testes = [t for t in testes if t.id() in self.escolhidos] or testes
        return self.suiteClass(ordenar(testes, self.prioridades))


class Resultado(unittest.TextTestResult):
    cobertura = None
    primeiro_a_falhar = None
    tempos = {}

    def startTest(self, test):
        os.environ[TESTE] = test.id()
        if self.cobertura:
            self.cobertura.switch_context(test.id())
        self.inicio = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        type(self).tempos[test.id()] = time.monotonic() - self.inicio
        os.environ[TESTE] = ""
        if self.cobertura:
            self.cobertura.switch_context("")
        if (self.failures or self.errors) and not type(self).primeiro_a_falhar:
            type(self).primeiro_a_falhar = test.id()


def rodar_testes(testes, prioridades, escolhidos=None):
    if not testes:
        return 5
    programa = unittest.main(
        module=None,
        argv=["python -m unittest", "-f", *testes],
        testLoader=Carregador(prioridades, escolhidos),
        testRunner=unittest.TextTestRunner(resultclass=Resultado, failfast=True, warnings="default"),
        exit=False,
    )
    resultado = programa.result
    if not resultado.wasSuccessful():
        return 1
    return 0 if resultado.testsRun or resultado.skipped else 5


def _iniciar_cobertura(pasta, fonte):
    try:
        import coverage

        config = Path(pasta, "coveragerc")
        config.write_text(CONFIG.format(teste=TESTE, dados=Path(pasta, "cobertura"), fonte=fonte), encoding="utf-8")
        os.environ[TESTE] = ""
        os.environ[LIGA_NO_FILHO] = str(config)
        cobertura = coverage.Coverage(config_file=str(config))
        cobertura.start()
    except Exception as erro:  # noqa: BLE001
        print(f"sem cobertura por teste: {erro}", file=sys.stderr)
        return None
    return cobertura


def _sem_site(executavel, argumentos):
    if not Path(os.fsdecode(executavel)).name.lower().startswith(("python", "pypy")):
        return False
    opcoes = iter(map(os.fsdecode, argumentos[1:]))
    for opcao in opcoes:
        if opcao == "--check-hash-based-pycs":
            next(opcoes, None)
            continue
        if not opcao.startswith("-") or opcao == "-" or opcao.startswith("--"):
            break
        especial = re.search("[ScmWX]", opcao)
        if especial and especial[0] in "Scm":
            return especial[0] == "S"
        if especial and especial.end() == len(opcao):
            next(opcoes, None)
    return False


def _vigiar_filhos(cegos):
    def olhar(evento, args):
        sem_cobertura = evento == "subprocess.Popen" and (
            (args[3] is not None and LIGA_NO_FILHO not in args[3]) or _sem_site(args[0], args[1])
        )
        if sem_cobertura or evento in FILHO_NAO_GRAVA:
            cegos.add(os.environ.get(TESTE, ""))

    sys.addaudithook(olhar)


def _gravar_mapa(cobertura, pasta, arquivo, cegos):
    cobertura.stop()
    cobertura.save()
    cobertura.combine()
    dados = cobertura.get_data()
    linhas, soltas = {}, set()
    for medido in dados.measured_files():
        for linha, contextos in dados.contexts_by_lineno(medido).items():
            partes = [{p for p in contexto.split("|") if p} for contexto in contextos]
            if not all(partes):
                soltas.add(str(linha))
            linhas[str(linha)] = sorted(set(linhas.get(str(linha), [])).union(*partes))
    mapa = {
        "linhas": linhas,
        "soltas": sorted(soltas),
        "cegos": sorted(cegos - {""}),
        "tudo": "" in cegos,
        "tempos": Resultado.tempos,
    }
    _gravar(Path(pasta, nome_do_mapa(arquivo)), mapa)


def nome_da_selecao(arquivo):
    return arquivo.replace("/", "__") + ".selecao.json"


def teto(orcamento):
    return min(orcamento / 2, max(orcamento / 4, MINIMO_DO_TETO_S))


class Estourou(BaseException):
    pass


def _com_relogio(teste, limite):
    estourou = []

    def parar(*_):
        estourou.append(True)
        raise Estourou

    anterior = signal.signal(signal.SIGALRM, parar)
    try:
        signal.setitimer(signal.ITIMER_REAL, limite, 1)
        codigo = rodar_testes([teste], {})
    except (Estourou, SystemExit):
        codigo = 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, anterior)
    return codigo, bool(estourou)


def _um_vizinho(teste, orcamento, gasto):
    resto = orcamento - gasto
    if resto <= 0:
        return SEM_PRAZO, 0
    limite = min(resto, teto(orcamento))
    inicio = time.monotonic()
    codigo, estourou = _com_relogio(teste, limite)
    motivo = None if codigo in (0, 5) else "falhou sem mutante"
    if estourou:
        motivo = DEMOROU if limite < resto else SEM_PRAZO
    return motivo, time.monotonic() - inicio


def rodar_em_partes(testes, obrigatorios, orcamento, selecao):
    fora, rodou, total, gasto = {}, False, 0.0, 0.0
    for teste in sorted(testes, key=lambda t: t not in obrigatorios):
        inicio = time.monotonic()
        if teste in obrigatorios:
            codigo = rodar_testes([teste], {})
            if codigo not in (0, 5):
                return codigo
            motivo = None
        else:
            _gravar(selecao, {"fora": fora, "rodando": teste})
            motivo, durou = _um_vizinho(teste, orcamento, gasto)
            gasto += durou
            codigo = 0
        if motivo:
            fora[teste] = motivo
        else:
            rodou = rodou or codigo == 0
            total += time.monotonic() - inicio
    _gravar(selecao, {"fora": fora, "segundos": total})
    return 0 if rodou else 5


def coletar(pasta, arquivo, testes):
    obrigatorios = os.environ.pop(OBRIGATORIOS, "")
    orcamento = float(os.environ.pop(ORCAMENTO, 0))
    pasta_da_rodada = tempfile.mkdtemp(dir=pasta)
    cobertura = _iniciar_cobertura(pasta_da_rodada, arquivo)
    Resultado.cobertura = cobertura
    cegos = set()
    if cobertura:
        _vigiar_filhos(cegos)
    proprios = json.loads(obrigatorios) if obrigatorios else testes
    codigo = rodar_em_partes(testes, proprios, orcamento, Path(pasta, nome_da_selecao(arquivo)))
    if cobertura and codigo == 0:
        try:
            _gravar_mapa(cobertura, pasta, arquivo, cegos)
        except Exception as erro:  # noqa: BLE001
            print(f"sem cobertura por teste: {erro}", file=sys.stderr)
    return codigo


def comandos_js(testes):
    do_vitest = [t for t in testes if Path(t).parts[0] == PASTA_DO_VITEST and ".test." in Path(t).name]
    do_node = [t for t in testes if t not in do_vitest]
    comandos = [["node", "--test", *do_node]] if do_node else []
    if do_vitest:
        comandos.append([*VITEST, *(Path(t).relative_to(PASTA_DO_VITEST).as_posix() for t in do_vitest)])
    return comandos


def _ligar_dependencias_do_vitest(copia):
    origem = Path(copia, PASTA_DO_VITEST, "node_modules")
    alvo = Path(PASTA_DO_VITEST, "node_modules")
    if origem.is_dir() and alvo.parent.is_dir() and not alvo.exists():
        alvo.symlink_to(origem.resolve())


def restaurar(copia, arquivo):
    origem = (copia / ".git" / "mutar-origem").read_text(encoding="ascii")
    git = ["git", "-C", str(copia), "--git-dir=.git", "--work-tree=."]
    ambiente = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
    subprocess.run([*git, "clean", "-ffdxq"], env=ambiente, check=True)
    opcoes = ["restore", f"--source={origem}", "--staged", "--worktree", "--", ".", f":(exclude,literal){arquivo}"]
    subprocess.run([*git, *opcoes], env=ambiente, check=True)


def _cache_privado(pasta):
    sys.pycache_prefix = tempfile.mkdtemp(dir=pasta)
    os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix


def _no_sandbox(copia, testes):
    origem = Path.cwd()
    if origem.parent != Path(copia, ".stryker-tmp") or not origem.name.startswith("sandbox-"):
        raise OSError("fora do sandbox do Stryker")
    with tempfile.TemporaryDirectory(dir=origem.parent) as destino, tempfile.TemporaryDirectory() as cache:
        shutil.copytree(origem, destino, symlinks=True, dirs_exist_ok=True)
        with chdir(destino):
            sys.path[0] = os.environ["PWD"] = destino
            _cache_privado(cache)
            if testes[0].endswith(".py"):
                return rodar_testes(testes, {})
            return _rodar_js(copia, testes)


def _rodar_js(copia, testes):
    _ligar_dependencias_do_vitest(copia)
    for comando in comandos_js(testes):
        codigo = subprocess.run(comando).returncode
        if codigo:
            return codigo
    return 0


def _sair_sem_esperar_threads(codigo):
    if any(not t.daemon for t in threading.enumerate() if t is not threading.main_thread()):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(codigo)
    return codigo


def main(argv):
    arquivo, *testes = argv
    sys.path[0] = os.getcwd()
    pasta = os.environ.get(PASTA)
    if not pasta:
        return rodar_testes(testes, {})
    try:
        if testes[:1] == ["--stryker"]:
            return _no_sandbox(testes[1], testes[2:])
        restaurar(Path.cwd(), arquivo)
        Path(".git/mutar-em-teste").write_bytes(Path(arquivo).read_bytes())
        if sys.pycache_prefix:
            _cache_privado(pasta)
    except (OSError, subprocess.CalledProcessError) as erro:
        Path(pasta, "falha-restauracao").write_text(str(erro), encoding="utf-8")
        raise
    if os.environ.pop(COLETAR, None):
        return _sair_sem_esperar_threads(coletar(pasta, arquivo, testes))
    pedidas = os.environ.pop(LINHAS, "")
    linhas = [int(n) for n in pedidas.split(",") if n] or linhas_trocadas(arquivo)
    escolhidos = selecionar(ler_mapa(pasta, arquivo), arquivo, linhas)
    codigo = rodar_testes(testes, prioridade(pasta, arquivo, linhas), escolhidos)
    if Resultado.primeiro_a_falhar:
        with suppress(OSError):
            for caminho in _matadores(pasta, arquivo, linhas):
                _gravar(caminho, {"teste": Resultado.primeiro_a_falhar})
    return codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
