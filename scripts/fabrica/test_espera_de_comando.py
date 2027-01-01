import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import cercar, espera_de_comando

AQUI = Path(__file__).parent
FLUXOS = AQUI.parents[1] / ".github/workflows"
VARIOS = " ".join(f"scripts.fabrica.test_{n}" for n in range(espera_de_comando.MAXIMO_DE_MODULOS + 1))
XARGS = "ls scripts/fabrica/test_*.py | sed 's/\\.py$//;s#/#.#g' | xargs -P4 -I{} python3 -m unittest {}"

RECUSADOS = (
    XARGS,
    "cat /tmp/modulos.txt | xargs -P4 -n1 python3 -m unittest > /tmp/saida.txt 2>&1 &",
    "cat /tmp/modulos.txt | xargs -P 4 -I {} sh -c 'timeout 300 python3 -m unittest {} > /tmp/{}.log 2>&1'",
    "sleep 540",
    "sleep 540; tail -5 /tmp/saida.txt",
    "sleep 590 && cat /tmp/tempos.txt",
    "sleep 480",
    f"python3 -m unittest {VARIOS}",
    f"cd /tmp && timeout 600 python -m unittest -v {VARIOS} 2>&1 | tail -20",
    "python3 -m unittest discover -s scripts",
    "python3 -m unittest",
    "python3 -m unittest scripts/fabrica/test_*.py",
    "python3 -m unittest $MODULOS",
    "for m in $(cat lista); do python3 -m unittest $m; done",
    "python3 -m pytest scripts/",
    "pytest",
    "python3 scripts/freios/freios.py --tudo --base origin/main",
    "sleep 9m",
    "sleep infinity",
    "sleep 40\nsleep 40",
    "echo ok # espera\nsleep 300",
    "bash -c 'sleep 300'",
    "nohup env A=1 sleep 300 &",
)
ACEITOS = (
    "sleep 5",
    "sleep 60",
    "python3 -m unittest scripts.fabrica.test_cercar scripts.fabrica.test_entrega",
    "python3 -m unittest -k sleep scripts.fabrica.test_cercar 2>&1 | tail -20",
    "python3 -m unittest " + " ".join(f"scripts.a.test_b.C.test_{n}" for n in range(30)),
    "python3 scripts/freios/freios.py --tudo --sem-testes --base origin/main",
    'grep -rn "sleep 540" scripts',
    'git commit -m "recusa sleep 590 e python3 -m unittest discover"',
    "cat > /tmp/x.sh <<'EOF'\nsleep 900\nEOF",
    "ls | xargs -P4 wc -l",
    "python3 -m pytest scripts/fabrica/test_cercar.py",
    "echo 'aspas abertas",
)


def chamada(comando, ferramenta="Bash"):
    return json.dumps({"tool_name": ferramenta, "tool_input": {"command": comando}})


NO_LIMITE = " ".join(f"scripts.a.test_{n}" for n in range(10))
NAS_BORDAS = (
    "sleep 61",
    "sleep 30 31",
    "sleep 1.5m",
    "sleep 1h",
    "sleep 1d",
    "sleep inf",
    "bash -lc 'sleep 300'",
    "bash -x -c 'sleep 300' nome",
    "true && sleep 300 || true",
    f"python3 -m unittest {NO_LIMITE} scripts.a.test_extra",
    "python3 -m unittest scripts.a.test_b; python3 -m unittest " + NO_LIMITE,
    "xargs -n 1 python3 -m unittest",
    "xargs -0 -r pytest scripts/a/test_b.py",
    "python3 -I -m unittest discover",
    "python3 -m pytest",
    "python3 -m pytest scripts/a/test_b.py $OUTROS.py",
    "python3 -m scripts.freios.freios --tudo",
    "timeout -s KILL 900 python3 -m unittest",
)
DENTRO_DAS_BORDAS = (
    f"python3 -m unittest {NO_LIMITE}",
    f"python3 -m unittest {NO_LIMITE} > saida.txt 2>&1",
    f"python3 -m unittest -k caso {NO_LIMITE}",
    "sleep 0.5m",
    "sleep 30 30",
    "sleep $N",
    "python3 -m unittest --help",
    "python3 -m unittest -h",
    "python3 -m pytest -k nome -m marca -n 4 scripts/a/test_b.py::C::t",
    "pytest " + " ".join(f"scripts/a/test_b.py::t{n}" for n in range(11)),
    "python3 -c 'print(1)'",
    "python3 scripts/crew.py mesa",
    "python3 -m scripts.freios.freios --arquivo x",
    "xargs -P4 -I {} echo {}",
    "bash scripts/x.sh",
)


class Bordas(unittest.TestCase):
    def test_um_passo_alem_do_limite_e_recusado(self):
        for comando in NAS_BORDAS:
            with self.subTest(comando):
                self.assertNotEqual("", espera_de_comando.recusa(comando))

    def test_no_limite_passa(self):
        for comando in DENTRO_DAS_BORDAS:
            with self.subTest(comando):
                self.assertEqual("", espera_de_comando.recusa(comando))

    def test_apostrofo_em_comentario_nao_desliga_a_recusa(self):
        for comando in (
            "# what's left\nsleep 540",
            "sleep 540 # it's",
            "echo 'a # b'; sleep 540",
            "echo a#b; sleep 540",
        ):
            with self.subTest(comando):
                self.assertNotEqual("", espera_de_comando.recusa(comando))
        for comando in ("echo ok # sleep 540", "# don't\nsleep 5", "git commit -m 'a\n# b\nsleep 540'"):
            with self.subTest(comando):
                self.assertEqual("", espera_de_comando.recusa(comando))

    def test_sleep_em_laco_conta_dez_vezes(self):
        for comando in (
            "for i in $(seq 1 30); do sleep 30; done",
            "until [ -f /tmp/fim ]; do sleep 7; done",
            "while sleep 7; do cat /tmp/saida.txt; done",
            "if true; then while true; do sleep 20; done; fi",
            "for a in 1 2; do for b in 1 2; do echo $b; done; sleep 20; done",
        ):
            with self.subTest(comando):
                self.assertIn("em laço, conta 10 vezes", espera_de_comando.recusa(comando))
        for comando in (
            "until curl -sf localhost:8000; do sleep 6; done",
            "for a in 1 2; do echo $a; done; sleep 30",
            "echo for; sleep 30",
        ):
            with self.subTest(comando):
                self.assertEqual("", espera_de_comando.recusa(comando))

    def test_a_mensagem_diz_qual_limite_estourou(self):
        self.assertIn("10 módulos", espera_de_comando.recusa("python3 -m unittest"))
        self.assertIn("60 s", espera_de_comando.recusa("sleep 61"))


class Recusa(unittest.TestCase):
    def test_comandos_das_execucoes_e_variantes(self):
        for comando in RECUSADOS:
            with self.subTest(comando):
                mensagem = espera_de_comando.recusa(comando)
                self.assertIn("testes do que mudou", mensagem)
                self.assertIn("CI", mensagem)

    def test_trabalho_normal_passa(self):
        for comando in ACEITOS:
            with self.subTest(comando):
                self.assertEqual("", espera_de_comando.recusa(comando))


class Gancho(unittest.TestCase):
    def setUp(self):
        self.pedido = Path(self.enterContext(tempfile.TemporaryDirectory())) / "pedido.md"

    def decidir(self, comando):
        erro = io.StringIO()
        return espera_de_comando.decidir(chamada(comando), self.pedido, erro), erro.getvalue()

    def test_recusa_sai_com_2_e_diz_o_que_fazer(self):
        codigo, erro = self.decidir("sleep 540")
        self.assertEqual(2, codigo)
        self.assertIn("testes do que mudou", erro)
        self.assertEqual((0, ""), self.decidir("sleep 5"))

    def test_so_o_pedido_que_declara_medir_a_suite_libera(self):
        for texto, codigo in (
            ("# Tempo\n\nMedir a suíte: sim\n", 0),
            ("medir a suite: SIM\r\n", 0),
            ("Não escreva Medir a suíte: sim aqui\n", 2),
            ("Medir a suíte: não\n", 2),
        ):
            with self.subTest(texto):
                self.pedido.write_text(texto, encoding="utf-8")
                self.assertEqual(codigo, self.decidir(XARGS)[0])

    def test_entrada_estranha_nao_trava_o_robo(self):
        for entrada in ("", "[]", "{}", json.dumps({"tool_input": {"command": 1}})):
            with self.subTest(entrada):
                self.assertEqual(0, espera_de_comando.decidir(entrada, self.pedido, io.StringIO()))

    def test_como_o_claude_code_chama(self):
        feito = subprocess.run(
            [sys.executable, "-I", str(AQUI / "espera_de_comando.py")],
            input=chamada("sleep 540"),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(2, feito.returncode)
        self.assertIn("testes do que mudou", feito.stderr)


class Ligado(unittest.TestCase):
    def config(self, job):
        modelo = json.loads((AQUI / "claude-gerenciado.json").read_text(encoding="utf-8"))
        return cercar.cercar(modelo, [], {"GITHUB_JOB": job} if job else {})

    def test_so_no_implement_e_no_implement_pr(self):
        for job in ("implement", "implement-pr"):
            [gancho] = self.config(job)["hooks"]["PreToolUse"]
            self.assertEqual("Bash|Monitor", gancho["matcher"])
            [acao] = gancho["hooks"]
            self.assertEqual(f"python3 -I {cercar.COPIA}/scripts/fabrica/espera_de_comando.py", acao["command"])
        for job in ("review", "explore", ""):
            self.assertNotIn("hooks", self.config(job))

    def test_os_dois_fluxos_guardam_o_pedido_onde_o_robo_nao_escreve(self):
        for nome, arquivo in (("implement", "ticket.md"), ("implement-pr", "review-spec.md")):
            texto = (FLUXOS / f"agent-{nome}.yml").read_text(encoding="utf-8")
            passo = f"sudo install -m 644 /tmp/{arquivo} {espera_de_comando.PEDIDO}"
            self.assertIn(passo, texto)
            self.assertLess(texto.index(passo), texto.rindex("secrets.CLAUDE_CODE_OAUTH_TOKEN"))


if __name__ == "__main__":
    unittest.main()
