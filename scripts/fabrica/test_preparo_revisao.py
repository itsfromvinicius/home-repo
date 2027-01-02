import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs

ABRIR = "scripts/fabrica/abrir_revisao.sh"
PASTA_PR = "working-directory: ${{ runner.temp }}/pr"
PLAYWRIGHT = "grep '^playwright==' scripts/video/requirements.txt"


class Preparo(unittest.TestCase):
    def test_o_pacote_do_playwright_entra_antes_de_baixar_o_navegador(self):
        pacote = subprocess.run(["bash", "-c", PLAYWRIGHT], cwd=RAIZ, capture_output=True, text=True, check=False)
        self.assertRegex(pacote.stdout, r"\Aplaywright==[\d.]+\n\Z")
        medir = (RAIZ / "scripts/fabrica/medir.sh").read_text(encoding="utf-8")
        for nome, texto in (("revisão", jobs("review")[1]["review"]), ("conserto", medir)):
            with self.subTest(nome):
                antes, baixa, _ = texto.partition("-m playwright install")
                self.assertTrue(baixa)
                self.assertIn(f'-m pip install --disable-pip-version-check "$({PLAYWRIGHT})"', antes)

    def test_so_a_principal_fornece_programas_ate_entregar_o_head_ao_agente(self):
        job = jobs("review")[1]["review"]
        antes, depois = job.split("      - name: Review the pull request\n")
        self.assertEqual(antes.count("actions/checkout@"), 1)
        self.assertIn("          ref: ${{ github.event.repository.default_branch }}\n", antes)
        self.assertNotRegex(
            antes.replace('blindar.sh . "$RUNNER_TEMP/pr"', ""),
            r"working-directory:|\$RUNNER_TEMP/pr|pull_request.head.sha.*\n.*ref:",
        )
        self.assertEqual(
            re.findall(r"uses: ([^@\s]+)", antes),
            [
                "actions/checkout",
                "actions/setup-python",
                "actions/setup-node",
                "actions/cache",
                "actions/download-artifact",
            ],
        )
        comandos = []
        for bloco in antes.split("        run: ")[1:]:
            linhas = bloco.split("\n\n")[0].splitlines()
            comandos.extend(linha.strip() for linha in linhas if linha != "|")
        self.assertEqual(
            [
                "python3 -I scripts/fabrica/selar.py HEAD",
                "python -I -m pip install --disable-pip-version-check -r scripts/freios/requirements.txt"
                " -r scripts/video/requirements-montar.txt",
                f'python -I -m pip install --disable-pip-version-check "$({PLAYWRIGHT})"',
                "python -I -m playwright install --with-deps webkit chromium",
                "npm ci --ignore-scripts --prefix scripts/freios",
                "npm ci --ignore-scripts --prefix .sandcastle",
                "npm install -g @anthropic-ai/claude-code@2.1.358",
                'bash scripts/fabrica/blindar.sh . "$RUNNER_TEMP/pr"',
                "npm install -g agent-browser@0.27.0",
                "agent-browser install",
                'git config user.name "agent-factory[bot]"',
                'git config user.email "48294278+itsfromvinicius@users.noreply.github.com"',
                f"bash {ABRIR}",
            ],
            comandos,
        )
        revisar, empacotar = depois.split("      - name: Pack the commits")
        self.assertIn(PASTA_PR, revisar)
        self.assertIn(PASTA_PR, empacotar.split("        run:")[0])
        self.assertIn(
            '"$GITHUB_WORKSPACE/.sandcastle/node_modules/.bin/tsx" --tsconfig "$RUNNER_TEMP/tsconfig.json" '
            '"$GITHUB_WORKSPACE/.sandcastle/agent-workflows/review/review.ts"',
            revisar,
        )
        self.assertIn("PYTHONPATH=/var/lib/fabrica-base python3 -P -m scripts.fabrica.entrega guardar", empacotar)


class ArvoreSeparada(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = self.temp / "main"
        self.base.mkdir()
        self.pr = self.temp / "pr"
        self.ambiente = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.temp),
            "GIT_CONFIG_NOSYSTEM": "1",
            "RUNNER_TEMP": str(self.temp),
            "GITHUB_WORKSPACE": str(self.base),
            "BRANCH": "pi/proposta",
        }
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "teste")
        self.git("config", "user.email", "teste@example.com")
        (self.base / ABRIR).parent.mkdir(parents=True)
        shutil.copyfile(RAIZ / ABRIR, self.base / ABRIR)
        (self.base / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
        (self.base / "scripts/freios").mkdir()
        (self.base / "scripts/freios/requirements.txt").write_text("base", encoding="utf-8")
        self.gravar()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-qb", "proposta")
        self.sinal = self.temp / "executou"
        for nome in (ABRIR, "scripts/fabrica/blindar.sh", ".githooks/post-checkout"):
            arquivo = self.base / nome
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text('#!/bin/sh\ntouch "$RUNNER_TEMP/executou"\n', encoding="utf-8")
            arquivo.chmod(0o755)
        (self.base / "scripts/freios/requirements.txt").write_text("proposta", encoding="utf-8")

    def git(self, *args, pasta=None):
        return subprocess.check_output(
            ["git", *args], cwd=pasta or self.base, env=self.ambiente, text=True, stderr=subprocess.PIPE
        ).strip()

    def gravar(self):
        self.git("add", ".")
        self.git("commit", "-qm", "dados")

    def abrir(self):
        self.gravar()
        self.ambiente["HEAD_SHA"] = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        (self.base / "scripts/freios/node_modules").mkdir()
        return subprocess.run(["bash", ABRIR], cwd=self.base, env=self.ambiente, capture_output=True, check=False)

    def test_arquivo_e_gancho_trocados_chegam_como_dados_sem_rodar(self):
        feito = self.abrir()
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertFalse(self.sinal.exists())
        self.assertEqual(self.git("rev-parse", "HEAD", pasta=self.pr), self.ambiente["HEAD_SHA"])
        self.assertEqual(self.git("branch", "--show-current", pasta=self.pr), "pi/proposta")
        self.assertEqual(self.git("status", "--porcelain", pasta=self.pr), "")
        self.assertIn("executou", (self.pr / ABRIR).read_text(encoding="utf-8"))
        self.assertEqual(self.git("config", "core.hooksPath", pasta=self.pr), str(self.base / ".githooks"))
        for pasta, valor in ((self.base, "base"), (self.pr, "proposta")):
            self.assertEqual((pasta / "scripts/freios/requirements.txt").read_text(encoding="utf-8"), valor)

    def test_revisor_grava_commit_sem_escrever_fora_da_proposta(self):
        feito = self.abrir()
        self.assertEqual(feito.returncode, 0, feito.stderr)
        gits = self.git("rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", pasta=self.pr)
        self.assertEqual(set(gits.splitlines()), {str(self.pr / ".git")})
        pastas = [self.base, *(p for p in self.base.rglob("*") if p.is_dir() and not p.is_symlink())]
        for pasta in pastas:
            self.addCleanup(pasta.chmod, pasta.stat().st_mode)
        for pasta in pastas:
            pasta.chmod(0o555)
        (self.pr / "scripts/freios/requirements.txt").write_text("conserto", encoding="utf-8")
        self.git("commit", "-qam", "conserto", pasta=self.pr)
        self.assertEqual(self.git("rev-parse", "HEAD^", pasta=self.pr), self.ambiente["HEAD_SHA"])
        self.assertEqual(self.git("status", "--porcelain", pasta=self.pr), "")

    def test_leitura_da_base_e_diff_da_proposta(self):
        self.ambiente["BRANCH"] = self.git("for-each-ref", "--format=%(refname:short)", "refs/remotes")
        feito = self.abrir()
        self.assertEqual(feito.returncode, 0, feito.stderr)
        pasta = RAIZ / ".sandcastle/agent-workflows/review"
        prompt = (pasta / "prompt.md").read_text(encoding="utf-8").replace("{{BASE_REF}}", "main")
        referencia = re.search(r"git show ([^:]+):<path>", prompt)[1]
        arquivo = "scripts/freios/requirements.txt"
        self.assertEqual(self.git("show", f"{referencia}:{arquivo}", pasta=self.pr), "base")
        codigo = (pasta / "review.ts").read_text(encoding="utf-8").replace("${BASE_REF}", "main")
        intervalo = re.search(r'git\("diff", `([^`]+)`', codigo)[1]
        self.assertIn(arquivo, self.git("diff", "--name-only", intervalo, pasta=self.pr).splitlines())

    def test_preparo_exige_a_base_atual(self):
        self.git("update-ref", "refs/remotes/origin/main", self.git("commit-tree", "HEAD^{tree}", "-m", "nova base"))
        self.assertNotEqual(self.abrir().returncode, 0)
        self.assertFalse(self.pr.exists())

    def test_link_da_pr_vira_texto_e_nao_redireciona_escrita(self):
        (self.base / "package.json").symlink_to(self.sinal)
        (self.base / "docs").mkdir()
        (self.base / "docs/chave.md").symlink_to("/proc/self/environ")
        feito = self.abrir()
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertFalse(self.sinal.exists())
        for nome, alvo in (("package.json", str(self.sinal)), ("docs/chave.md", "/proc/self/environ")):
            self.assertFalse((self.pr / nome).is_symlink())
            self.assertEqual((self.pr / nome).read_text(encoding="utf-8"), alvo)
        self.assertEqual(self.git("status", "--porcelain", pasta=self.pr), "")

    def abrir_com_instrucoes(self, mudar):
        self.gravar()
        self.git("checkout", "-q", "main")
        for nome in (
            "AGENTS.md",
            ".agents/skills/tdd/SKILL.md",
            ".agents/skills/com [espaço]/SKILL.md",
            "docs/CLAUDE.md",
        ):
            arquivo = self.base / nome
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text("principal", encoding="utf-8")
        (self.base / ".claude/skills").mkdir(parents=True)
        (self.base / ".claude/skills/tdd").symlink_to("../../.agents/skills/tdd")
        self.gravar()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-qB", "proposta")
        mudar()
        feito = self.abrir()
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertEqual(self.git("status", "--porcelain", pasta=self.pr), "")
        for nome in ("AGENTS.md", ".claude/skills/tdd/SKILL.md", ".agents/skills/com [espaço]/SKILL.md"):
            self.assertEqual((self.pr / nome).read_text(encoding="utf-8"), "principal", nome)
        self.assertEqual(os.readlink(self.pr / ".claude/skills/tdd"), "../../.agents/skills/tdd")

    def test_instrucao_apagada_volta_da_principal_sem_entrar_no_commit(self):
        def apagar():
            (self.base / "AGENTS.md").unlink()
            for pasta in (".agents", ".claude"):
                shutil.rmtree(self.base / pasta)

        self.abrir_com_instrucoes(apagar)
        self.git("add", "-A", pasta=self.pr)
        self.assertEqual(self.git("diff", "--cached", "--name-only", pasta=self.pr), "")

    def test_pasta_de_instrucao_trocada_por_link_volta_da_principal(self):
        def trocar():
            for pasta in (".agents", "docs"):
                shutil.rmtree(self.base / pasta)
                (self.base / pasta).symlink_to(self.temp)

        self.abrir_com_instrucoes(trocar)
        self.assertFalse((self.pr / "docs").is_symlink())
        self.assertFalse((self.temp / "CLAUDE.md").exists())

    def test_link_de_instrucao_alterado_volta_da_principal(self):
        def alterar():
            link = self.base / ".claude/skills/tdd"
            link.unlink()
            link.symlink_to(self.temp)

        self.abrir_com_instrucoes(alterar)

    def test_pasta_trocada_por_link_nao_impede_a_revisao(self):
        shutil.rmtree(self.base / "scripts/freios")
        (self.base / "scripts/freios").symlink_to(self.temp)
        self.gravar()
        self.ambiente["HEAD_SHA"] = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        (self.base / "scripts/freios/node_modules").mkdir()
        feito = subprocess.run(["bash", ABRIR], cwd=self.base, env=self.ambiente, capture_output=True, check=False)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertFalse((self.pr / "scripts/freios").is_symlink())
        self.assertFalse((self.temp / "node_modules").exists())

    def test_o_que_comanda_as_ferramentas_vem_da_principal(self):
        self.gravar()
        self.git("checkout", "-q", "main")
        for nome in ("CLAUDE.md", ".agents/skills/x/SKILL.md"):
            (self.base / nome).parent.mkdir(parents=True, exist_ok=True)
            (self.base / nome).write_text("base", encoding="utf-8")
        (self.base / ".claude/skills").mkdir(parents=True)
        (self.base / ".claude/skills/x").symlink_to("../../.agents/skills/x")
        self.gravar()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-qB", "proposta")
        (self.base / ".claude/skills/x").unlink()
        novos = (
            ".claude/settings.json",
            ".claude/skills/x/SKILL.md",
            ".mcp.json",
            "scripts/CLAUDE.md",
            "agent-browser.json",
            ".sandcastle/.env",
            "scripts/freios/node_modules/y/index.js",
        )
        for nome in ("CLAUDE.md", ".agents/skills/x/SKILL.md", *novos):
            (self.base / nome).parent.mkdir(parents=True, exist_ok=True)
            (self.base / nome).write_text("proposta", encoding="utf-8")
        self.git("add", "-f", *novos)
        self.gravar()
        self.ambiente["HEAD_SHA"] = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        (self.base / "scripts/freios/node_modules").mkdir(exist_ok=True)
        feito = subprocess.run(["bash", ABRIR], cwd=self.base, env=self.ambiente, capture_output=True, check=False)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        for nome in ("CLAUDE.md", ".agents/skills/x/SKILL.md"):
            self.assertEqual((self.pr / nome).read_text(encoding="utf-8"), "base")
        for nome in novos:
            with self.subTest(nome=nome):
                lido = self.pr / nome
                self.assertNotEqual(lido.is_file() and lido.read_text(encoding="utf-8"), "proposta")
                self.assertEqual(self.git("show", f"HEAD:{nome}", pasta=self.pr), "proposta")
        self.assertTrue((self.pr / ".sandcastle/.env").is_dir())
        self.assertEqual(os.readlink(self.pr / ".claude/skills/x"), "../../.agents/skills/x")
        self.assertEqual(self.git("status", "--porcelain", pasta=self.pr), "")
