import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from scripts import crew_pesado, crew_suite

RAIZ = Path(__file__).resolve().parents[1]
SUITE = "python -m unittest discover"
FLUXO = ".github/workflows/suite-a-pedido.yml"
BARRADOS = (
    SUITE, "python3 -m unittest", "python -m unittest -v", "python -I -m unittest discover -s . -t . -p 'test*.py'",
    "python -m unittest scripts.freios.partes", "PARTE=1/4 python -m unittest scripts.freios.partes",
    "python scripts/freios/freios.py --tudo", "python3 -m scripts.freios.freios --tudo --base origin/main",
    "python scripts/freios/freios.py --tudo --so testes", "cd . && python -m unittest discover 2>&1 | tail -20",
    "nice -n 19 python -m unittest discover", "timeout 600 nice python -m unittest discover > /tmp/x.log 2>&1",
    "python scripts/crew.py pesado -- python -m unittest discover", "python /x/crew.py pesado --prioridade dono -- bash -c 'cd . && python -m unittest'",
    "bash -lc \"nice -n19 python -m unittest discover\"", "git status\npython -m unittest discover", "(python -m unittest discover); echo $?",
    "bash <<'EOF'\npython -m unittest discover\nEOF", "# conferir\npython -m unittest discover # tudo",
)
LIBERADOS = (
    "python -m unittest scripts.test_crew_suite", "python -m unittest scripts.test_crew_suite.Barra.test_focado",
    "python -m unittest scripts/test_crew_suite.py", "python -m unittest discover -s scripts/pesquisa -t .",
    "python -m unittest discover -p 'test_crew*.py'", "python -m unittest discover -k pesado", "python -m unittest -k pesado",
    "cd scripts && python -m unittest discover", "python scripts/freios/freios.py --commit", "python scripts/freios/freios.py --mensagem msg.txt",
    "python scripts/freios/freios.py --tudo --sem-testes", "python scripts/freios/freios.py --tudo --so tamanho",
    "python scripts/freios/freios.py --tudo --repo dono/outro", "python scripts/freios/freios.py --help",
    "echo python -m unittest discover", "echo 'x && python -m unittest discover'", "grep -rn 'python -m unittest discover' docs",
    "git commit -m 'roda python -m unittest discover'", "git commit -m \"$(cat <<'EOF'\npython -m unittest discover\nEOF\n)\"",
    "cat > a.md <<EOF\npython -m unittest discover\nEOF", "python -c 'print(\"-m unittest\")'", "echo ok # ; python -m unittest discover",
)


def git(pasta, *args):
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", *args],
                   cwd=pasta, env=ambiente, capture_output=True, check=True)


@unittest.skipIf(os.name == "nt", "a trava é da VPS, que é Linux")
class Repo(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.base = Path(base.name)
        self.repo, self.estado, bin_ = self.base / "repo", self.base / "estado", self.base / "bin"
        self.repo.mkdir()
        bin_.mkdir()
        self.gh = bin_ / "gh"
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SUITE_AQUI"}
        ambiente.update(CREW_CHIEF_AQUI="1", CREW_AGENT_NAME="w1", CREW_STATE_DIR=str(self.estado),
                        PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}")
        patch = mock.patch.dict(os.environ, ambiente, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        git(self.repo, "init", "-q", "-b", "pi/x")
        git(self.repo, "remote", "add", "origin", "https://github.com/dono/home-repo")
        self.commit("a")
        self.enviar()
        self.com_pr()

    def commit(self, nome):
        arquivo = self.repo / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text("1\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "x")

    def enviar(self, *branches):
        for branch in branches or ("pi/x",):
            git(self.repo, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")

    def falso_gh(self, corpo):
        self.gh.write_text(f"#!/bin/sh\n{corpo}\n", encoding="utf-8")
        self.gh.chmod(0o755)

    def com_pr(self):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        self.falso_gh(f"""echo '[{{"number": 7, "headRefOid": "{head}"}}]'""")

    def recusa(self, comando):
        return crew_suite.recusa_do_texto(comando, str(self.repo), str(self.estado))

    def registro(self):
        with open(self.estado / "_log" / "suite-aqui.jsonl", encoding="utf-8") as f:
            return [json.loads(linha) for linha in f]


class Barra(Repo):
    def test_cada_forma_da_suite(self):
        for comando in BARRADOS:
            with self.subTest(comando=comando):
                self.assertIn("gh pr checks 7 --watch", self.recusa(comando) or "")

    def test_focado_e_citacao_passam_sem_consultar_o_gh(self):
        marca = self.base / "consultou"
        self.falso_gh(f"touch {marca}")
        for comando in LIBERADOS:
            with self.subTest(comando=comando):
                self.assertIsNone(self.recusa(comando))
        self.assertFalse(marca.exists())

    def test_sem_pr_passa(self):
        self.falso_gh("echo '[]'")
        self.assertIsNone(self.recusa(SUITE))

    def test_gh_quebrado_lento_ou_com_lixo_passa(self):
        for corpo in ("exit 1", "echo nao-e-json", "exec sleep 20"):
            with self.subTest(corpo=corpo):
                self.falso_gh(corpo)
                with mock.patch.object(crew_suite, "ESPERA_DO_GH", 0.5):
                    antes = time.monotonic()
                    self.assertIsNone(self.recusa(SUITE))
                    self.assertLess(time.monotonic() - antes, 5)

    def test_outro_repo_passa(self):
        git(self.repo, "remote", "set-url", "origin", "https://github.com/dono/outro")
        self.assertIsNone(self.recusa(SUITE))

    def test_fora_da_vps_passa(self):
        del os.environ["CREW_CHIEF_AQUI"]
        self.assertIsNone(self.recusa(SUITE))

    def test_saida_com_motivo_passa_e_registra(self):
        for comando in (f'SUITE_AQUI="CI fora do ar" {SUITE}', f"export SUITE_AQUI='CI fora do ar'; {SUITE}"):
            with self.subTest(comando=comando):
                self.assertIsNone(self.recusa(comando))
                self.assertEqual((self.registro()[-1]["motivo"], self.registro()[-1]["worker"]), ("CI fora do ar", "w1"))
        self.assertIn("SUITE_AQUI=", self.recusa(f"SUITE_AQUI= {SUITE}"))

    def test_avisa_o_que_o_ci_nao_viu(self):
        self.assertNotIn("Atenção", self.recusa(SUITE))
        self.commit("b")
        (self.repo / "solto").write_text("1\n", encoding="utf-8")
        self.assertIn("há commit sem push e há arquivo sem commit", self.recusa(SUITE))


class APedido(Repo):
    def setUp(self):
        super().setUp()
        self.falso_gh("echo '[]'")

    def test_branch_enviada_com_o_fluxo(self):
        self.commit(FLUXO)
        self.enviar("main", "pi/x")
        texto = self.recusa(SUITE)
        self.assertIn("gh run list --workflow suite-a-pedido.yml --branch pi/x", texto)
        self.assertIn("gh workflow run suite-a-pedido.yml --ref pi/x", texto)
        self.assertNotIn("junte a main", texto)

    def test_branch_enviada_sem_o_fluxo_manda_juntar_a_main(self):
        git(self.repo, "checkout", "-q", "-b", "base")
        self.commit(FLUXO)
        self.enviar("main")
        git(self.repo, "checkout", "-q", "pi/x")
        self.assertIn("junte a main", self.recusa(SUITE))

    def test_branch_nunca_enviada_passa(self):
        self.commit(FLUXO)
        self.enviar("main")
        git(self.repo, "checkout", "-q", "-b", "pi/nova")
        self.assertIsNone(self.recusa(SUITE))


class NoPesado(Repo):
    def test_pesado_recusa_antes_de_entrar_na_fila(self):
        class Falha(Exception):
            def __init__(self, passo, erro):
                super().__init__(erro)

        crew = mock.Mock(STATE=str(self.estado))
        crew.module.return_value = crew_suite
        pedido = mock.Mock(comando=["--", sys.executable, "-m", "unittest", "discover"], max=None, prioridade=None)
        antes = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, antes)
        with mock.patch.object(crew_pesado, "crew", crew), mock.patch.object(crew_pesado, "Fail", Falha), \
                mock.patch.object(crew_pesado, "rodar") as rodar:
            with self.assertRaisesRegex(Falha, "gh pr checks 7"):
                crew_pesado.comando(pedido)
            rodar.assert_not_called()


HARNESS = """
const [raiz, pasta, comandos] = process.argv.slice(1);
const extensao = await import(`${raiz}/.pi/extensions/crew-suite.ts`);
let gancho;
extensao.default({ on: (evento, fn) => { gancho = fn; } });
const saidas = [];
for (const command of JSON.parse(comandos)) saidas.push((await gancho({ toolName: "bash", input: { command } }, { cwd: pasta })) ?? null);
console.log(JSON.stringify(saidas));
"""


@unittest.skipUnless(shutil.which("node"), "node não está instalado")
class Extensao(Repo):
    def test_comando_direto(self):
        feito = subprocess.run(["node", "--input-type=module", "-e", HARNESS, str(RAIZ), str(self.repo), json.dumps([SUITE, "ls", "echo unittest"])],
                               capture_output=True, text=True, timeout=60, check=True)
        suite, ls, citado = json.loads(feito.stdout)
        self.assertTrue(suite["block"])
        self.assertIn("gh pr checks 7 --watch", suite["reason"])
        self.assertEqual((ls, citado), (None, None))


if __name__ == "__main__":
    unittest.main()
