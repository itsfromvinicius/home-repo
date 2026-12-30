## Pergunta

Uma mudança ruim sai da main sem ajuda e sem levar junto o trabalho de outros?

Critério da issue: ensaio em repositório de teste, com quebra, detecção, reversão e aviso, e tempo medido.

## Método

Ensaio em repositório Git local e descartável: um remoto bare, um clone de autor, um de CI e um da máquina que reverte. Os merges têm dois pais, como os do GitHub, e a verificação é uma suíte unittest pequena.

A detecção usa o código real de `scripts/crew_main_vermelha.py`, com o `gh` trocado por respostas locais e o relógio passado como argumento. Os textos de main vermelha e main verde vêm de `scripts/crew_vigia.py`.

Procedimento testado:
1. Rodar de novo a ponta vermelha. Se passar, parar.
2. Conferir se o último commit verde ainda passa. Se falhar, a causa é externa: parar.
3. Testar cada merge entre o verde e a ponta, na ordem, e escolher o primeiro que falha duas vezes.
4. Fazer `git revert -m 1` só dele. Se houver conflito, parar.
5. Testar o resultado. Se ficar vermelho, parar.
6. Fazer push sem forçar. Se a main andou, refazer a partir do passo 4.

Dez cenários, cinco voltas cada. O ensaio inteiro foi executado duas vezes. Cada volta confere o conteúdo de todos os arquivos no remoto, a ponta e se o histórico foi preservado.

Segunda medida: num clone descartável do home-repo, tentar `git revert -m 1 --no-commit` de cada um dos 60 últimos merges da main sobre a ponta 6598c3b5, voltando ao estado inicial entre eles.

Cenários:
- A: mudança ruim seguida de duas boas sem relação.
- B: mudança boa posterior edita as mesmas linhas.
- C: mudança boa posterior depende da ruim, com teste.
- C2: a mesma dependência, sem teste.
- D e D2: duas mudanças que passam sozinhas e falham juntas, nas duas ordens.
- E: falha intermitente que não se repete.
- E2: falha intermitente numa sequência azarada, montada de propósito.
- E3: falha externa, que atinge também o último verde.
- F: a main avança durante a reversão.
- G: a mesma branch volta depois do revert.

## Comandos

`R` é o checkout do home-repo e `$TMPDIR/e1149` é uma pasta descartável com o script abaixo.

```
cd $TMPDIR/e1149; R=/home/runner/work/home-repo/home-repo
time python -B ensaio.py ensaio $R
time python -B ensaio.py historico $R
git -C $R status --short
curl -sS -m 30 -D h.txt -o runs.json -w '%{http_code}\n' 'https://api.github.com/repos/itsfromvinicius/home-repo/actions/workflows/freios.yml/runs?branch=main&event=push&per_page=100'
```

Segunda execução:

```
python3 -B ensaio.py ensaio $R > r.txt 2>&1
sed -n '/^min\/mediana/,$p' r.txt
python3 -B ensaio.py historico $R
```

Ambiente: git 2.56.1, Python 3.12.16, 4 núcleos.

### ensaio.py

```python
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter

REPO = os.path.abspath(sys.argv[2])
RAIZ = tempfile.mkdtemp(prefix="ensaio-", dir=os.environ["TMPDIR"])
AMB = {k: v for k, v in os.environ.items() if not k.startswith(("CREW_", "TIME_", "GIT_"))}
AMB.update(HOME=RAIZ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_EDITOR="true", PYTHONDONTWRITEBYTECODE="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
FASES = ("quebra", "ci_local", "deteccao", "confirmacao", "localizacao", "reversao", "reteste", "push", "aviso")


def tenta(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, env=AMB, timeout=120)
    return r.returncode, (r.stdout + r.stderr).strip()


def git(cwd, *args):
    codigo, saida = tenta(cwd, *args)
    if codigo:
        raise RuntimeError("git %s: %s" % (args, saida))
    return saida


BASE = {
    "preco.py": "def total(itens):\n    return sum(itens)\n",
    "texto.py": "def titulo(s):\n    return s.title()\n",
    "config.py": "LIMITE = 3\n",
    "tests/__init__.py": "",
    "tests/test_preco.py": "import unittest\nimport preco\n\n\nclass Preco(unittest.TestCase):\n    def test_total(self):\n        self.assertEqual(preco.total([1, 2]), 3)\n",
    "tests/test_texto.py": "import unittest\nimport texto\n\n\nclass Texto(unittest.TestCase):\n    def test_titulo(self):\n        self.assertEqual(texto.titulo('oi'), 'Oi')\n",
    "tests/test_rede.py": "import os\nimport unittest\n\n\nclass Rede(unittest.TestCase):\n    def test_rede(self):\n        p = os.environ['SEQUENCIA']\n        s = open(p).read()\n        open(p, 'w').write(s[1:])\n        self.assertNotEqual(s[:1], 'F')\n",
}


def teste(modulo, conta, valor):
    return "import unittest\nimport %s\n\n\nclass T(unittest.TestCase):\n    def test_%s(self):\n        self.assertEqual(%s, %r)\n" % (modulo, modulo, conta, valor)


RUIM = {"preco.py": "def total(itens):\n    return sum(itens) + 1\n", "ruim.txt": "ruim\n"}
RUIM_COM_API = {"preco.py": "def total(itens):\n    return sum(itens) + 1\n\n\ndef desconto(v):\n    return v // 2\n", "ruim.txt": "ruim\n"}
BOA1 = {"saudacao.py": "def ola():\n    return 'ola'\n", "tests/test_saudacao.py": teste("saudacao", "saudacao.ola()", "ola")}
BOA2 = {"texto.py": "def titulo(s):\n    return s.strip().title()\n", "tests/test_espaco.py": teste("texto", "texto.titulo(' oi ')", "Oi")}
BOA3 = {"extra.py": "X = 1\n", "tests/test_extra.py": teste("extra", "extra.X", 1)}
MESMA = {"preco.py": "def total(itens):\n    return round(sum(itens) + 1, 2)\n"}
CARRINHO = {"carrinho.py": "import preco\n\n\ndef metade(v):\n    return preco.desconto(v)\n"}
CARRINHO_T = dict(CARRINHO, **{"tests/test_carrinho.py": teste("carrinho", "carrinho.metade(8)", 4)})
LIMITE5 = {"config.py": "LIMITE = 5\n", "tests/test_limite.py": teste("config", "config.LIMITE", 5)}
FILA = {"fila.py": "import config\n\n\ndef vagas():\n    return config.LIMITE * 2\n", "tests/test_fila.py": teste("fila", "fila.vagas()", 6)}

# (nome, arquivos, sai_da_base): sai_da_base=False -> branch nasce da main atual
CENARIOS = {
    "A": dict(prs=[("ruim", RUIM, True), ("boa1", BOA1, True), ("boa2", BOA2, True)], fim="revertido", culpado="ruim"),
    "B": dict(prs=[("ruim", RUIM, True), ("mesma", MESMA, False)], fim="conflito", culpado="ruim"),
    "C": dict(prs=[("ruim", RUIM_COM_API, True), ("carrinho", CARRINHO_T, False)], fim="reteste_vermelho", culpado="ruim"),
    "C2_sem_cobertura": dict(prs=[("ruim", RUIM_COM_API, True), ("carrinho", CARRINHO, False)], fim="revertido", culpado="ruim"),
    "D": dict(prs=[("limite", LIMITE5, True), ("fila", FILA, True), ("boa1", BOA1, True)], fim="revertido", culpado="fila", sozinhas=True),
    "D2_ordem_trocada": dict(prs=[("fila", FILA, True), ("limite", LIMITE5, True), ("boa1", BOA1, True)], fim="revertido", culpado="limite", sozinhas=True),
    "E": dict(prs=[("boa1", BOA1, True), ("boa2", BOA2, True)], seq="F", fim="nao_reproduz", culpado=None),
    "E2_azar": dict(prs=[("boa1", BOA1, True), ("boa2", BOA2, True)], seq="FFPFF", fim="revertido", culpado="boa1"),
    "E3_causa_externa": dict(prs=[("boa1", BOA1, True), ("boa2", BOA2, True)], seq="F" * 60, fim="verde_antigo_falha", culpado=None),
    "F": dict(prs=[("ruim", RUIM, True), ("boa1", BOA1, True), ("boa2", BOA2, True)], fim="revertido", culpado="ruim", avanca=True),
}


class Ensaio:
    def __init__(self, nome, volta):
        self.c = CENARIOS[nome]
        self.dir = os.path.join(RAIZ, "%s-%d" % (nome, volta))
        os.makedirs(self.dir)
        self.t = Counter()
        self.seq = os.path.join(self.dir, "sequencia")
        self.numero = 0
        self.execucoes = []
        self.suites = 0
        self.avisos = []
        self.recusas = []
        self.por(self.seq, "")
        self.remoto = os.path.join(self.dir, "remoto.git")
        git(self.dir, "init", "-q", "--bare", "-b", "main", self.remoto)
        self.autor = self.clone("autor")
        self.escreve(self.autor, BASE)
        git(self.autor, "commit", "-q", "-m", "base")
        git(self.autor, "push", "-q", "origin", "HEAD:main")
        self.base = git(self.autor, "rev-parse", "HEAD")
        self.maquina = self.clone("maquina")
        self.ci = self.clone("ci")
        self.detector()

    def por(self, caminho, texto):
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        with open(caminho, "w") as f:
            f.write(texto)

    def clone(self, nome):
        d = os.path.join(self.dir, nome)
        git(self.dir, "clone", "-q", self.remoto, d)
        git(d, "checkout", "-q", "-B", "main")
        return d

    def escreve(self, d, arquivos):
        for nome, texto in arquivos.items():
            self.por(os.path.join(d, nome), texto)
            git(d, "add", nome)

    def cronometro(self, fase, funcao, *args):
        t = time.perf_counter()
        try:
            return funcao(*args)
        finally:
            self.t[fase] += time.perf_counter() - t

    def detector(self):
        os.environ["CREW_STATE_DIR"] = os.path.join(self.dir, "state")
        spec = importlib.util.spec_from_file_location("crew_ensaio", os.path.join(REPO, "scripts", "crew.py"))
        self.crew = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.crew)
        assert self.crew.STATE.startswith(self.dir)
        self.mod = self.crew.module("crew_main_vermelha")
        self.mod.gh = self.gh
        self.vigia = self.crew.module("crew_vigia")

    def gh(self, *args):
        if args[:2] == ("run", "list"):
            return json.dumps([{k: e[k] for k in ("conclusion", "url", "displayTitle", "databaseId")} for e in self.execucoes])
        return next(e["log"] for e in self.execucoes if str(e["databaseId"]) == args[2])

    def suite(self, d, commit=None):
        if commit:
            git(d, "checkout", "-q", "--detach", commit)
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=d,
                           capture_output=True, text=True, env=dict(AMB, SEQUENCIA=self.seq), timeout=60)
        self.suites += 1
        return r.returncode == 0, r.stderr

    def tip(self):
        return git(self.remoto, "rev-parse", "main")

    def rodar_ci(self):
        git(self.ci, "fetch", "-q", "origin")
        sha = self.tip()
        ok, log = self.suite(self.ci, sha)
        n = len(self.execucoes) + 1
        self.execucoes.append(dict(conclusion="success" if ok else "failure", url="local/run/%d" % n, databaseId=n,
                                   displayTitle=git(self.ci, "log", "-1", "--format=%s", sha), sha=sha, log=log))
        return ok

    def eventos(self):
        return [self.vigia.TEXTOS_COM_DADOS[e["kind"]](e) for e in self.crew.read_events()]

    def pr(self, nome, arquivos, da_base):
        self.numero += 1
        d = self.autor
        git(d, "fetch", "-q", "origin")
        git(d, "checkout", "-q", "-B", nome, self.base if da_base else "origin/main")
        self.escreve(d, arquivos)
        git(d, "commit", "-q", "-m", nome)
        git(d, "checkout", "-q", "-B", "main", "origin/main")
        git(d, "merge", "-q", "--no-ff", "-m", "Merge pull request #%d from t/%s" % (self.numero, nome), nome)
        git(d, "push", "-q", "origin", "main")

    def quebrar(self):
        for p in self.c["prs"]:
            self.pr(*p)

    def avisar(self, texto):
        self.avisos.append(texto)

    def localizar(self, verde, vermelha):
        if not self.suite(self.maquina, verde)[0]:
            return "verde_antigo_falha", None
        for sha in git(self.maquina, "rev-list", "--first-parent", "--reverse", "%s..%s" % (verde, vermelha)).split():
            if not self.suite(self.maquina, sha)[0] and not self.suite(self.maquina, sha)[0]:
                return "achado", sha
        return "nao_reproduz", None

    def desfazer(self, verde, vermelha):
        d = self.maquina
        git(d, "fetch", "-q", "origin")
        if self.cronometro("confirmacao", self.suite, d, vermelha)[0]:
            return "nao_reproduz", None
        achado, sha = self.cronometro("localizacao", self.localizar, verde, vermelha)
        if not sha:
            return achado, None
        for tentativa in range(3):
            git(d, "fetch", "-q", "origin")
            git(d, "checkout", "-q", "--detach", "origin/main")
            pai = ["-m", "1"] if len(git(d, "rev-list", "--parents", "-n", "1", sha).split()) == 3 else []
            codigo, _ = self.cronometro("reversao", tenta, d, "revert", "--no-edit", *pai, sha)
            if codigo:
                tenta(d, "revert", "--abort")
                return "conflito", sha
            if not self.cronometro("reteste", self.suite, d)[0]:
                return "reteste_vermelho", sha
            if self.c.get("avanca") and tentativa == 0:
                self.pr("boa3", BOA3, False)
            codigo, saida = self.cronometro("push", tenta, d, "push", "origin", "HEAD:main")
            if codigo == 0:
                return "revertido", sha
            self.recusas.append(next(x.strip() for x in saida.splitlines() if "rejected" in x))
        return "main_nao_para", sha

    def rodar(self):
        assert self.rodar_ci()
        self.mod.rodada(1000)
        self.por(self.seq, "")
        self.sozinhas = None
        self.cronometro("quebra", self.quebrar)
        if self.c.get("sozinhas"):
            self.sozinhas = [self.suite(self.autor, p[0])[0] for p in self.c["prs"]]
            assert all(self.sozinhas)
            git(self.autor, "checkout", "-q", "main")
        self.por(self.seq, self.c.get("seq", ""))
        antes = self.tip()
        assert not self.cronometro("ci_local", self.rodar_ci)
        self.mod.rodada(1100)
        assert self.eventos() == [], "o detector nao respeitou os 300 s"
        self.cronometro("deteccao", self.mod.rodada, 1300)
        assert len(self.eventos()) == 1 and "falhou" in self.eventos()[0]
        self.fim, sha = self.desfazer(self.execucoes[0]["sha"], self.execucoes[-1]["sha"])
        titulo = git(self.maquina, "log", "-1", "--format=%s", sha) if sha else None
        self.cronometro("aviso", self.avisar, "%s: %s" % (self.fim, titulo or "nenhum merge culpado"))
        depois = self.tip()
        self.verificar(antes, depois, titulo)
        if self.fim == "revertido":
            assert self.rodar_ci()
            self.mod.rodada(1600)
            assert "voltou a passar" in self.eventos()[1]
        return self

    def no_remoto(self, nome):
        codigo, saida = tenta(self.remoto, "show", "main:" + nome)
        return None if codigo else saida + "\n"

    def verificar(self, antes, depois, titulo):
        assert self.fim == self.c["fim"], (self.fim, self.c["fim"])
        culpado = self.c["culpado"]
        assert (titulo or "").endswith("/%s" % culpado) or culpado is None and titulo is None, titulo
        self.historia = tenta(self.remoto, "merge-base", "--is-ancestor", antes, depois)[0] == 0
        assert self.historia
        if self.fim != "revertido":
            assert antes == depois
        self.mudou_tip = antes != depois
        esperado = dict(BASE)
        for nome, arquivos, _ in self.c["prs"] + ([("boa3", BOA3, False)] if self.c.get("avanca") else []):
            if self.fim != "revertido" or nome != culpado:
                esperado.update(arquivos)
        nomes = set(git(self.remoto, "ls-tree", "-r", "--name-only", "main").split())
        assert nomes == set(esperado), nomes ^ set(esperado)
        for nome, texto in esperado.items():
            assert (self.no_remoto(nome) or "").strip() == texto.strip(), nome
        self.saiu = self.fim == "revertido"
        if "carrinho" in [p[0] for p in self.c["prs"]] and self.saiu:
            r = subprocess.run([sys.executable, "-B", "-c", "import carrinho; carrinho.metade(8)"], cwd=self.maquina, capture_output=True, text=True, env=AMB)
            self.avisos.append("USO REAL DO TRABALHO ALHEIO DEPOIS DO PUSH: " + r.stderr.strip().splitlines()[-1])
            assert r.returncode


def reentrada():
    e = Ensaio("A", 99).rodar()
    d = e.autor
    git(d, "fetch", "-q", "origin")
    git(d, "checkout", "-q", "ruim")
    e.escreve(d, {"conserto.txt": "conserto\n"})
    git(d, "commit", "-q", "-m", "conserto")
    git(d, "checkout", "-q", "--detach", "origin/main")
    git(d, "merge", "-q", "--no-ff", "-m", "volta", "ruim")
    print("G reentrada da mesma branch apos o revert: conserto.txt=%s ruim.txt=%s" % tuple(os.path.exists(os.path.join(d, n)) for n in ("conserto.txt", "ruim.txt")))


def ensaiar(voltas):
    medidas, vistos = {}, {}
    print("tempos em ms; cenario volta " + " ".join(FASES) + " total_sem_quebra suites")
    for volta in range(1, voltas + 1):
        for nome in CENARIOS:
            e = Ensaio(nome, volta).rodar()
            ms = [round(e.t[f] * 1000, 1) for f in FASES]
            total = round(sum(ms[1:]), 1)
            medidas.setdefault(nome, []).append(ms + [total])
            print(nome, volta, *ms, total, e.suites)
            visto = dict(fim=e.fim, tip_mudou=e.mudou_tip, historia_preservada=e.historia, sozinhas=e.sozinhas, recusas=e.recusas, detector=e.eventos(), ensaio=e.avisos)
            assert vistos.setdefault(nome, visto) == visto
    print("\nmin/mediana/max em ms")
    for nome, linhas in medidas.items():
        print(nome, *["%s=%.1f/%.1f/%.1f" % (f, min(c), statistics.median(c), max(c)) for f, c in zip(FASES + ("total",), zip(*linhas)) if any(c)])
    print("\nresultado igual em todas as voltas")
    for nome, visto in vistos.items():
        print(nome, json.dumps(visto, ensure_ascii=False))
    reentrada()


def historico():
    d = os.path.join(RAIZ, "clone")
    git(RAIZ, "clone", "-q", "--no-hardlinks", REPO, d)
    git(d, "checkout", "-q", "--detach", "origin/main")
    ponta = git(d, "rev-parse", "HEAD")
    merges = git(d, "rev-list", "--first-parent", "--merges", "-n", "60", ponta).split()
    print("ponta", ponta[:8], "merges", len(merges), "de", git(d, "log", "-1", "--format=%cI", merges[-1]), "a", git(d, "log", "-1", "--format=%cI", merges[0]))
    conta, tempos, inicio = Counter(), [], time.perf_counter()
    for i, sha in enumerate(merges):
        t = time.perf_counter()
        codigo, saida = tenta(d, "revert", "-m", "1", "--no-commit", sha)
        tempos.append((time.perf_counter() - t) * 1000)
        conflitos = git(d, "diff", "--name-only", "--diff-filter=U").split("\n") if codigo else []
        tipo = "conflito" if codigo and conflitos != [""] else "erro" if codigo else "limpo" if tenta(d, "diff", "--cached", "--quiet")[0] else "vazio"
        conta[tipo] += 1
        if tipo != "limpo":
            print(i, sha[:8], tipo, git(d, "log", "-1", "--format=%s", sha)[:70], conflitos or saida[:100])
        tenta(d, "revert", "--quit")
        git(d, "reset", "-q", "--hard", ponta)
        assert not git(d, "status", "--porcelain")
    print(dict(conta), "total_s=%.2f" % (time.perf_counter() - inicio), "revert_ms min/mediana/max=%.1f/%.1f/%.1f" % (min(tempos), statistics.median(tempos), max(tempos)))


try:
    ensaiar(5) if sys.argv[1] == "ensaio" else historico()
finally:
    shutil.rmtree(RAIZ, ignore_errors=True)
```

## Dados e saída bruta

### Primeira execução: tempos por volta (saída 0, 35,732 s)

```
tempos em ms; cenario volta quebra ci_local deteccao confirmacao localizacao reversao reteste push aviso total_sem_quebra suites
A 1 97.9 75.1 0.9 60.1 181.4 3.3 58.9 11.9 0.0 391.6 8
B 1 60.4 71.4 0.9 61.2 180.8 2.2 0 0 0.0 316.5 6
C 1 75.3 74.7 1.0 62.0 183.0 2.2 60.0 0 0.0 382.9 7
C2_sem_cobertura 1 60.6 72.0 1.0 60.7 180.6 2.2 58.9 12.2 0.0 387.6 8
D 1 96.8 79.1 1.1 62.1 242.9 2.5 59.4 11.8 0.0 458.9 12
D2_ordem_trocada 1 96.3 78.2 1.0 62.4 244.6 2.5 60.3 11.9 0.0 460.9 12
E 1 63.1 74.0 1.0 61.6 0 0 0 0 0.0 136.6 3
E2_azar 1 64.5 74.6 1.0 61.7 183.8 2.2 59.5 11.8 0.0 394.6 8
E3_causa_externa 1 62.7 72.9 0.9 60.2 59.2 0 0 0 0.0 193.2 4
F 1 93.0 74.5 0.9 61.2 178.7 4.5 118.9 13.8 0.0 452.5 9
A 2 94.6 74.7 1.0 61.5 182.5 2.2 58.2 11.2 0.0 391.3 8
B 2 62.2 72.6 1.0 60.2 180.7 2.0 0 0 0.0 316.5 6
C 2 61.3 72.5 1.0 60.4 177.5 2.2 57.6 0 0.0 371.2 7
C2_sem_cobertura 2 60.9 72.7 1.0 60.6 179.9 2.2 56.8 10.7 0.0 383.9 8
D 2 96.7 77.1 1.0 61.8 242.1 2.3 59.5 12.0 0.0 455.8 12
D2_ordem_trocada 2 94.9 76.4 1.0 60.8 244.6 2.5 59.0 11.9 0.0 456.2 12
E 2 63.0 74.3 1.0 61.2 0 0 0 0 0.0 136.5 3
E2_azar 2 64.2 75.4 1.0 62.6 183.4 2.2 59.3 11.8 0.0 395.7 8
E3_causa_externa 2 63.9 74.8 1.0 61.6 59.8 0 0 0 0.0 197.2 4
F 2 93.3 73.9 1.1 61.5 178.5 4.4 118.8 14.3 0.0 452.5 9
A 3 95.1 74.9 1.1 60.4 181.5 2.2 60.0 12.2 0.0 392.3 8
B 3 61.1 72.4 1.0 60.3 180.3 2.0 0 0 0.0 316.0 6
C 3 62.5 73.7 1.0 62.0 180.8 2.2 57.3 0 0.0 377.0 7
C2_sem_cobertura 3 60.5 72.7 1.1 59.4 180.5 2.2 59.0 11.3 0.0 386.2 8
D 3 95.8 76.5 1.0 62.3 251.1 2.4 58.8 11.9 0.0 464.0 12
D2_ordem_trocada 3 95.1 77.1 1.1 61.9 242.1 3.5 59.3 11.4 0.0 456.4 12
E 3 62.5 74.3 1.0 59.9 0 0 0 0 0.0 135.2 3
E2_azar 3 63.3 75.3 1.0 61.6 181.8 2.2 59.4 12.1 0.0 393.4 8
E3_causa_externa 3 66.0 75.5 1.0 62.8 61.8 0 0 0 0.0 201.1 4
F 3 96.3 75.2 1.0 61.9 181.3 4.5 120.2 15.1 0.0 459.2 9
A 4 96.6 75.6 1.0 62.2 184.4 2.2 59.7 12.0 0.0 397.1 8
B 4 63.9 74.4 1.1 62.2 186.7 2.0 0 0 0.0 326.4 6
C 4 64.2 74.8 1.1 61.4 181.7 2.2 60.1 0 0.0 381.3 7
C2_sem_cobertura 4 62.8 74.3 1.1 61.3 183.5 2.3 60.0 12.6 0.0 395.1 8
D 4 97.1 78.0 1.1 62.7 252.5 2.4 60.8 13.1 0.0 470.6 12
D2_ordem_trocada 4 99.8 77.6 1.1 62.3 249.8 2.5 60.8 12.3 0.0 466.4 12
E 4 64.8 75.1 1.1 61.1 0 0 0 0 0.0 137.3 3
E2_azar 4 64.5 76.3 1.1 62.6 187.7 2.2 59.7 11.7 0.0 401.3 8
E3_causa_externa 4 66.5 76.1 1.1 63.3 62.3 0 0 0 0.0 202.8 4
F 4 96.6 75.9 1.1 61.9 185.2 5.6 119.5 14.9 0.0 464.1 9
A 5 96.4 76.2 1.1 61.7 186.9 2.3 59.8 11.9 0.0 399.9 8
B 5 61.8 73.2 1.1 62.0 184.4 2.0 0 0 0.0 322.7 6
C 5 64.7 75.4 1.1 61.8 184.0 2.4 58.3 0 0.0 383.0 7
C2_sem_cobertura 5 61.2 73.1 1.1 60.6 185.2 2.3 59.8 12.2 0.0 394.3 8
D 5 97.7 77.7 1.1 62.4 247.4 2.5 61.0 12.5 0.0 464.6 12
D2_ordem_trocada 5 97.5 78.3 1.1 62.4 246.5 3.6 60.8 12.7 0.0 465.4 12
E 5 66.4 75.5 1.1 61.2 0 0 0 0 0.0 137.8 3
E2_azar 5 64.4 75.3 1.0 61.7 182.4 2.2 59.2 11.5 0.0 393.3 8
E3_causa_externa 5 65.2 76.3 1.1 63.2 61.3 0 0 0 0.0 201.9 4
F 5 94.7 75.2 1.0 61.1 184.9 5.5 118.9 14.4 0.0 461.0 9

min/mediana/max em ms
A quebra=94.6/96.4/97.9 ci_local=74.7/75.1/76.2 deteccao=0.9/1.0/1.1 confirmacao=60.1/61.5/62.2 localizacao=181.4/182.5/186.9 reversao=2.2/2.2/3.3 reteste=58.2/59.7/60.0 push=11.2/11.9/12.2 total=391.3/392.3/399.9
B quebra=60.4/61.8/63.9 ci_local=71.4/72.6/74.4 deteccao=0.9/1.0/1.1 confirmacao=60.2/61.2/62.2 localizacao=180.3/180.8/186.7 reversao=2.0/2.0/2.2 total=316.0/316.5/326.4
C quebra=61.3/64.2/75.3 ci_local=72.5/74.7/75.4 deteccao=1.0/1.0/1.1 confirmacao=60.4/61.8/62.0 localizacao=177.5/181.7/184.0 reversao=2.2/2.2/2.4 reteste=57.3/58.3/60.1 total=371.2/381.3/383.0
C2_sem_cobertura quebra=60.5/60.9/62.8 ci_local=72.0/72.7/74.3 deteccao=1.0/1.1/1.1 confirmacao=59.4/60.6/61.3 localizacao=179.9/180.6/185.2 reversao=2.2/2.2/2.3 reteste=56.8/59.0/60.0 push=10.7/12.2/12.6 total=383.9/387.6/395.1
D quebra=95.8/96.8/97.7 ci_local=76.5/77.7/79.1 deteccao=1.0/1.1/1.1 confirmacao=61.8/62.3/62.7 localizacao=242.1/247.4/252.5 reversao=2.3/2.4/2.5 reteste=58.8/59.5/61.0 push=11.8/12.0/13.1 total=455.8/464.0/470.6
D2_ordem_trocada quebra=94.9/96.3/99.8 ci_local=76.4/77.6/78.3 deteccao=1.0/1.1/1.1 confirmacao=60.8/62.3/62.4 localizacao=242.1/244.6/249.8 reversao=2.5/2.5/3.6 reteste=59.0/60.3/60.8 push=11.4/11.9/12.7 total=456.2/460.9/466.4
E quebra=62.5/63.1/66.4 ci_local=74.0/74.3/75.5 deteccao=1.0/1.0/1.1 confirmacao=59.9/61.2/61.6 total=135.2/136.6/137.8
E2_azar quebra=63.3/64.4/64.5 ci_local=74.6/75.3/76.3 deteccao=1.0/1.0/1.1 confirmacao=61.6/61.7/62.6 localizacao=181.8/183.4/187.7 reversao=2.2/2.2/2.2 reteste=59.2/59.4/59.7 push=11.5/11.8/12.1 total=393.3/394.6/401.3
E3_causa_externa quebra=62.7/65.2/66.5 ci_local=72.9/75.5/76.3 deteccao=0.9/1.0/1.1 confirmacao=60.2/62.8/63.3 localizacao=59.2/61.3/62.3 total=193.2/201.1/202.8
F quebra=93.0/94.7/96.6 ci_local=73.9/75.2/75.9 deteccao=0.9/1.0/1.1 confirmacao=61.1/61.5/61.9 localizacao=178.5/181.3/185.2 reversao=4.4/4.5/5.6 reteste=118.8/118.9/120.2 push=13.8/14.4/15.1 total=452.5/459.2/464.1
```

### Resultado e avisos, iguais em todas as voltas das duas execuções

```
A {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #3 from t/boa2\" (primeiro teste que falhou: test_total (tests.test_preco.Preco.test_total)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #1 from t/ruim"]}
B {"fim": "conflito", "tip_mudou": false, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/mesma\" (primeiro teste que falhou: test_total (tests.test_preco.Preco.test_total)): local/run/2"], "ensaio": ["conflito: Merge pull request #1 from t/ruim"]}
C {"fim": "reteste_vermelho", "tip_mudou": false, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/carrinho\" (primeiro teste que falhou: test_total (tests.test_preco.Preco.test_total)): local/run/2"], "ensaio": ["reteste_vermelho: Merge pull request #1 from t/ruim"]}
C2_sem_cobertura {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/carrinho\" (primeiro teste que falhou: test_total (tests.test_preco.Preco.test_total)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #1 from t/ruim", "USO REAL DO TRABALHO ALHEIO DEPOIS DO PUSH: AttributeError: module 'preco' has no attribute 'desconto'"]}
D {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": [true, true, true], "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #3 from t/boa1\" (primeiro teste que falhou: test_fila (tests.test_fila.T.test_fila)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #2 from t/fila"]}
D2_ordem_trocada {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": [true, true, true], "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #3 from t/boa1\" (primeiro teste que falhou: test_fila (tests.test_fila.T.test_fila)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #2 from t/limite"]}
E {"fim": "nao_reproduz", "tip_mudou": false, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/boa2\" (primeiro teste que falhou: test_rede (tests.test_rede.Rede.test_rede)): local/run/2"], "ensaio": ["nao_reproduz: nenhum merge culpado"]}
E2_azar {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/boa2\" (primeiro teste que falhou: test_rede (tests.test_rede.Rede.test_rede)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #1 from t/boa1"]}
E3_causa_externa {"fim": "verde_antigo_falha", "tip_mudou": false, "historia_preservada": true, "sozinhas": null, "recusas": [], "detector": ["o Freios da main falhou em \"Merge pull request #2 from t/boa2\" (primeiro teste que falhou: test_rede (tests.test_rede.Rede.test_rede)): local/run/2"], "ensaio": ["verde_antigo_falha: nenhum merge culpado"]}
F {"fim": "revertido", "tip_mudou": true, "historia_preservada": true, "sozinhas": null, "recusas": ["! [rejected]        HEAD -> main (fetch first)"], "detector": ["o Freios da main falhou em \"Merge pull request #3 from t/boa2\" (primeiro teste que falhou: test_total (tests.test_preco.Preco.test_total)): local/run/2", "o Freios da main voltou a passar: local/run/3"], "ensaio": ["revertido: Merge pull request #1 from t/ruim"]}
G reentrada da mesma branch apos o revert: conserto.txt=True ruim.txt=False
```

### Segunda execução: resumo dos tempos (saída 0)

As linhas por volta desta execução não foram exibidas, só o resumo.

```
min/mediana/max em ms
A quebra=94.4/96.1/97.8 ci_local=75.9/76.3/77.1 deteccao=0.9/1.0/1.0 confirmacao=60.8/62.7/62.8 localizacao=183.5/185.1/187.1 reversao=2.2/2.3/2.3 reteste=59.4/60.2/61.5 push=11.8/12.0/12.3 total=396.2/397.5/402.8
B quebra=61.4/61.7/63.1 ci_local=73.1/73.3/74.6 deteccao=0.9/1.1/1.1 confirmacao=60.9/61.1/62.1 localizacao=183.2/184.3/188.2 reversao=2.0/2.0/2.1 total=321.0/321.6/326.5
C quebra=62.8/64.1/64.6 ci_local=74.1/74.5/75.1 deteccao=1.0/1.0/1.1 confirmacao=61.3/61.8/63.7 localizacao=182.7/183.9/184.9 reversao=2.2/2.2/3.3 reteste=58.9/60.0/60.7 total=382.1/384.8/385.4
C2_sem_cobertura quebra=61.2/62.1/62.8 ci_local=73.5/73.9/74.9 deteccao=1.0/1.0/1.1 confirmacao=60.8/61.3/62.0 localizacao=184.6/187.3/187.9 reversao=2.2/2.2/2.4 reteste=58.6/59.9/60.2 push=11.7/11.9/12.5 total=394.8/397.5/398.8
D quebra=95.2/97.0/97.3 ci_local=76.6/78.3/79.4 deteccao=1.0/1.0/1.1 confirmacao=61.4/62.8/63.6 localizacao=246.9/248.8/253.5 reversao=2.3/2.4/2.5 reteste=59.3/60.2/61.2 push=11.8/12.2/12.5 total=461.5/466.0/472.3
D2_ordem_trocada quebra=96.1/96.5/99.0 ci_local=77.6/78.1/79.9 deteccao=1.0/1.0/1.1 confirmacao=62.3/63.1/65.0 localizacao=246.7/249.2/252.4 reversao=2.4/2.5/2.7 reteste=58.5/59.8/60.6 push=11.8/12.2/12.6 total=460.5/467.1/473.6
E quebra=64.0/64.2/65.7 ci_local=74.8/75.9/76.0 deteccao=0.9/1.0/1.1 confirmacao=62.1/62.2/62.3 total=137.8/139.0/139.4
E2_azar quebra=63.1/64.8/67.9 ci_local=74.9/76.1/76.8 deteccao=0.9/1.0/1.1 confirmacao=62.0/62.6/64.7 localizacao=184.0/187.0/188.0 reversao=2.2/2.2/2.3 reteste=58.1/59.2/59.3 push=11.3/11.9/12.0 total=395.1/401.0/401.3
E3_causa_externa quebra=64.2/64.7/66.3 ci_local=74.9/75.1/76.5 deteccao=0.9/1.0/1.1 confirmacao=62.4/63.2/64.2 localizacao=60.9/62.2/63.2 total=199.1/202.3/203.6
F quebra=95.6/96.2/98.2 ci_local=75.9/77.1/77.4 deteccao=0.9/1.0/1.1 confirmacao=61.4/62.4/63.4 localizacao=184.7/186.0/188.3 reversao=4.4/4.5/5.6 reteste=119.1/120.7/121.8 push=14.2/14.8/15.0 total=462.5/466.3/470.0
```

### Histórico real (segunda execução, saída 0)

O primeiro número é a posição a partir da ponta; 0 é o merge mais novo. A primeira execução deu a mesma contagem, em 2,49 s, com revert de 6,5/12,0/93,9 ms.

```
ponta 6598c3b5 merges 60 de 2026-12-29T19:27:01-03:00 a 2026-12-30T03:01:01-03:00
5 508fc9a1 conflito Merge pull request #1164 from itsfromvinicius/pi/skills-verificacao ['.agents/skills/verify-home/SKILL.md', '.agents/skills/verify-home/features/posts.md', '.agents/skills/verify-home/scripts/test_posts.py']
6 ea186245 conflito Merge pull request #1154 from itsfromvinicius/pi/uma-etiqueta ['.github/workflows/agent-explore.yml', 'scripts/fabrica/estado.py', 'scripts/fabrica/test_estado.py']
8 6ea5b5fa conflito Merge pull request #671 from itsfromvinicius/pi/robo-facebook ['scripts/robo_facebook/__main__.py', 'scripts/robo_facebook/falso.html', 'scripts/robo_facebook/falso.py', 'scripts/robo_facebook/postar.py', 'scripts/robo_facebook/tela.py', 'scripts/robo_facebook/test_tela.py']
16 c9138b79 conflito Merge pull request #1098 from itsfromvinicius/pi/aviso-escritor ['scripts/posts_x/telas/app.mjs', 'scripts/posts_x/test_tela_anotar.py']
17 c64aba9f conflito Merge pull request #1092 from itsfromvinicius/pi/revisao-pela-main ['docs/fabrica.md', 'scripts/fabrica/abrir_revisao.sh', 'scripts/fabrica/entrada.py', 'scripts/fabrica/porteiro.py', 'scripts/fabrica/test_lista_revisao.py', 'scripts/fabrica/test_preparo_revisao.py']
18 ec9eed21 conflito Merge pull request #1093 from itsfromvinicius/pi/revisor-conserta ['scripts/fabrica/registro_do_revisor.py']
22 3893eb40 conflito Merge pull request #1073 from itsfromvinicius/pi/commit-direto ['.github/workflows/agent-explore.yml', '.sandcastle/agent-workflows/explore/prompt.md', 'docs/fabrica.md', 'scripts/fabrica/etapa.py', 'scripts/fabrica/test_etapa.py', 'scripts/fabrica/test_lote_etapas.py']
23 c6de8f39 conflito Merge pull request #1091 from itsfromvinicius/pi/vazamento-main-public ['scripts/aprender/vazamento.py']
24 9ed52f1e conflito Merge pull request #1089 from itsfromvinicius/pi/pedido-perdido ['.github/workflows/agent-implement.yml', 'scripts/fabrica/fila.py', 'scripts/fabrica/test_admissao.py', 'scripts/fabrica/test_revisao_1089.py']
25 c304452d conflito Merge pull request #1083 from itsfromvinicius/pi/one-way-sim ['docs/fabrica.md']
26 e2cd2945 conflito Merge pull request #960 from itsfromvinicius/agent/issue-954-523905254 ['scripts/guias/LEIAME.md', 'scripts/guias/__main__.py', 'scripts/guias/citacoes.py', 'scripts/guias/selecao.py', 'scripts/guias/test_de_fora.py', 'scripts/guias/test_guias.py']
29 cac9a06c conflito Merge pull request #1081 from itsfromvinicius/pi/verde-paradas ['.github/workflows/agent-implement-pr.yml', '.github/workflows/agent-review.yml', 'docs/fabrica.md', 'scripts/fabrica/atualiza_pr.py', 'scripts/fabrica/paradas.py', 'scripts/fabrica/passo.py', 'scripts/fabrica/test_atualiza_clean.py', 'scripts/fabrica/test_desbloqueio.py', 'scripts/fabrica/test_fluxos_dos_agentes.py']
32 9106038c conflito Merge pull request #1084 from itsfromvinicius/pi/fabrica-timeout ['.github/workflows/agent-implement.yml', 'scripts/fabrica/entrega.py', 'scripts/fabrica/test_tempo_implementacao.py']
35 86777414 conflito Merge pull request #958 from itsfromvinicius/agent/issue-953-523905177 ['scripts/fabrica/test_selecao.py']
40 0c9e1fbf conflito Merge pull request #1078 from itsfromvinicius/pi/mesclar-unstable ['scripts/crew_mesclar.py', 'scripts/test_crew_mesclar_instavel.py']
41 575742f7 conflito Merge pull request #1079 from itsfromvinicius/pi/ci-fila ['scripts/fabrica/test_verde.py', 'scripts/prova_dos_checks/test_fila.py']
44 4ecb1e7b conflito Merge pull request #1074 from itsfromvinicius/pi/verde-antigas ['docs/fabrica.md', 'scripts/fabrica/passo.py', 'scripts/fabrica/test_verde.py']
45 ee6ab384 conflito Merge pull request #1077 from itsfromvinicius/pi/gatilho-proximo-passo ['docs/fabrica.md']
48 18d4aeaf conflito Merge pull request #1063 from itsfromvinicius/pi/verde-mescla ['.github/PULL_REQUEST_TEMPLATE.md', '.github/workflows/agent-implement-pr.yml', '.github/workflows/agent-implement.yml', '.github/workflows/agent-loop.yml', '.github/workflows/agent-review.yml', '.github/workflows/agent-update-branch.yml', 'docs/fabrica.md', 'scripts/fabrica/atualiza_pr.py', 'scripts/fabrica/entrada.py', 'scripts/fabrica/fila.py', 'scripts/fabrica/passo.py', 'scripts/fabrica/registro_do_revisor.py', 'scripts/fabrica/test_atualiza_clean.py', 'scripts/fabrica/test_conserto_verde.py', 'scripts/fabrica/test_fluxos_dos_agentes.py', 'scripts/fabrica/test_passo.py', 'scripts/fabrica/test_verde.py', 'scripts/freios/graves.py', 'scripts/freios/registrar_na_pr.py', 'scripts/freios/test_graves.py']
50 11761449 conflito Merge pull request #993 from itsfromvinicius/agent/issue-981-524056565 ['docs/agents/prova-dos-checks.md', 'scripts/prova_dos_checks/agregado.py', 'scripts/prova_dos_checks/mutantes.py', 'scripts/prova_dos_checks/test_agregado.py', 'scripts/prova_dos_checks/test_comando.py']
53 99b3d60c conflito Merge pull request #1062 from itsfromvinicius/pi/cinco-palavras ['scripts/aprender/test_cinco_palavras.py', 'scripts/aprender/vazamento.py']
55 608d26c4 conflito Merge pull request #983 from itsfromvinicius/agent/issue-970-524028891 ['scripts/freios/links.py', 'scripts/poda/arquitetura.py', 'scripts/poda/test_arquitetura.py']
57 bd99f7bd conflito Merge pull request #976 from itsfromvinicius/agent/issue-967-524028883 ['.sandcastle/agent-workflows/explore/plan-schema.ts', '.sandcastle/agent-workflows/explore/prompt.md', '.sandcastle/agent-workflows/explore/routes.test.ts', 'docs/fabrica.md']
58 5b823fb3 conflito Merge pull request #1059 from itsfromvinicius/pi/guarda-parte2 ['scripts/aprender/README.md', 'scripts/aprender/head_publico.py', 'scripts/aprender/test_head_publico.py', 'scripts/aprender/vazamento.py']
59 ca62fe0e conflito Merge pull request #975 from itsfromvinicius/agent/issue-781-523959075 ['.agents/skills/mutation-testing/SKILL.md', 'scripts/mutar/aqui.py', 'scripts/mutar/pedido.py', 'scripts/mutar/python_cosmic.py', 'scripts/mutar/test_aqui.py', 'scripts/mutar/test_paralelo.py']
{'limpo': 35, 'conflito': 25} total_s=2.38 revert_ms min/mediana/max=6.8/11.9/93.7
```

### Consulta às durações reais do Freios

```
403
x-ratelimit-limit: 60
x-ratelimit-remaining: 0
API rate limit exceeded
```

Sem dados: a recusa não foi contornada.

### O que o código faz hoje

- Não achei código que reverta a main sozinho. `scripts/fabrica/__main__.py:42` só orienta: "desfaça a mudança por PR no home-repo (git revert)".
- `scripts/crew_main_vermelha.py:10`: `INTERVALO = 300`.
- `scripts/crew_main_vermelha.py:12`: `CAMPOS = "conclusion,url,displayTitle,databaseId"`. Falta o SHA do commit, necessário para localizar a mudança.
- `scripts/crew_main_vermelha.py:45`: só `success` e `failure` contam; outras conclusões, como `timed_out`, são ignoradas.
- `scripts/crew_main_vermelha.py:69`: `if vermelha != estado.get("vermelha", False)`. Só avisa quando a cor muda.
- `scripts/crew_vigia.py:98`: texto do aviso; `:417` chama o detector.
- `.github/workflows/freios.yml:12-14`: um grupo de concorrência por ref; execução de push em andamento não é cancelada.
- `scripts/fabrica/porta.py:79-88`: `VETOS`, caminhos que hoje esperam o dono: Fábrica, workflows, freios, travas, segredos, publicação e licença.
- `scripts/crew_autopull.py:8` e `:57`: as máquinas buscam a main a cada 120 s com `merge --ff-only --autostash`.

### Fonte primária

https://git-scm.com/docs/git-revert

- "Reverting a merge commit declares that you will never want the tree changes brought in by the merge. As a result, later merges will only bring in tree changes introduced by commits that are not ancestors of the previously reverted merge."
- "This option specifies the parent number (starting from 1) of the mainline and allows revert to reverse the change relative to the specified parent."

## Resultado

Em parte. O procedimento funciona quando a mudança ruim é isolada, a falha se repete e nada posterior depende dela.

| Cenário | A mudança ruim saiu? | Trabalho dos outros | Desfecho |
|---|---|---|---|
| A: isolada | Sim | Intacto | Revertida, main verde |
| B: mesmas linhas | Não | Intacto | Parou no conflito, main vermelha |
| C: dependência com teste | Não | Intacto | Parou no reteste, main vermelha |
| C2: dependência sem teste | Sim | Quebrado no uso (`AttributeError`) | Fez push e anunciou main verde |
| D e D2: falham só juntas | A combinação foi desfeita | A mudança posterior foi retirada, qualquer que fosse | Main verde |
| E: falha que não se repete | Não havia culpada | Intacto | Parou |
| E2: falha intermitente azarada | Não havia culpada | Uma mudança inocente foi retirada | Fez push e anunciou main verde |
| E3: causa externa | Não havia culpada | Intacto | Parou |
| F: main avança no meio | Sim | Intacto, inclusive o merge que chegou no meio | Primeiro push recusado, segundo aceito |

Em todos, o histórico foi preservado. Quando o procedimento parou, a ponta da main não mudou.

**Tempo local, mediana da primeira execução, cenário A:** suíte vermelha 75,1 ms, detecção 1,0 ms, confirmação 61,5 ms, localização 182,5 ms, reversão 2,2 ms, reteste 59,7 ms, push 11,9 ms. Total de 392,3 ms.

**Histórico real:** 35 dos 60 últimos merges (58%) revertem sem conflito de texto na ponta atual e 25 (42%) conflitam. Os cinco mais novos revertem sem conflito.

**O que o ensaio mostrou:**
- Reteste verde não prova que o trabalho alheio sobreviveu: vale só para o que os testes cobrem.
- O primeiro merge que falha nem sempre é o culpado: pode ser a segunda metade de um par.
- Repetir o teste reduz o erro por falha intermitente, mas não o elimina.
- O aviso atual cita o merge da ponta. Em A, D, D2, E2 e F, não era o que foi revertido.
- Depois do revert, juntar a mesma branch de novo não traz de volta a mudança original. É preciso reverter o revert ou refazer o trabalho.

## Limites

- **Não foi no GitHub.** Sem login, não foram testados o repositório de teste no GitHub, a proteção da main, as permissões do robô nem os checks exigidos.
- **Tempo local não é tempo de produção.** A suíte do ensaio leva cerca de 60 ms. Na prática somam-se até 300 s de espera do detector e várias execuções da suíte real. O cenário A usou seis execuções da suíte, da main vermelha ao reteste.
- **Os 300 s foram simulados** pelo relógio passado ao detector.
- **A duração real do Freios não foi obtida:** a API pública recusou por limite de consultas.
- **A entrega do aviso a uma pessoa não foi medida.** Os 0,0 ms são só a montagem do texto. Os avisos de reversão, conflito e parada são texto do ensaio, não existem no produto.
- **A documentação do GitHub não foi lida,** por falta de permissão. Falta confirmar quantas execuções ficam pendentes por grupo e se um push feito com o token do próprio workflow dispara o Freios. O ensaio supôs uma execução só no último merge de cada leva.
- **A sequência de E2 foi montada de propósito.** Mostra que o erro é possível, não a frequência dele.
- **Os 60 merges não eram sabidamente ruins,** e nenhum teste rodou nos 35 sem conflito. Texto limpo não prova que funciona.
- **Não testados:** duas mudanças ruins ao mesmo tempo, outra pessoa revertendo antes, execuções encerradas por tempo e a suíte real.
- **O revert não desfaz** dado gravado ou migrado, post publicado, mensagem enviada nem código que as máquinas já buscaram e executaram.
