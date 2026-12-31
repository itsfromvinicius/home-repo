import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from scripts.aprender.amostra import LISTAS
from scripts.freios.contexto import carregar_json

REPO = Path(__file__).resolve().parents[2]
REAL = "turquesa voa baixo sobre o farol"
CURTA = "girafa lilás"
DA_IA = "o pinguim coleciona selos antigos"
DO_LAVISH = "uma bicicleta verde atravessou nuvens"
DA_MESA = "três marmotas dançam no telhado"
INVENTADO = "conteúdo inventado"
EMAIL_DO_DONO = carregar_json("limites.json")["autoria"]["emails_do_dono"][0]
SEM_GANCHO = ("core.hooksPath=/dev/null",)
GH_SEM_CONTA = {"GH_TOKEN": "", "GITHUB_TOKEN": ""}
GH_SEM_RASTRO = {"GH_TELEMETRY": "false", "DO_NOT_TRACK": "true", "GH_NO_UPDATE_NOTIFIER": "1"}


class RepoComAcervo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        cls.modelo = Path(pasta.name) / "repo"
        ignorados = shutil.ignore_patterns("__pycache__", "video", "node_modules")
        shutil.copytree(REPO / "scripts", cls.modelo / "scripts", ignore=ignorados)
        shutil.copytree(REPO / ".githooks", cls.modelo / ".githooks")
        (cls.modelo / "scripts/aprender/nota.md").write_text("base\n", encoding="utf-8")
        identidade = ["-c", "user.name=t", "-c", f"user.email={EMAIL_DO_DONO}", "-c", SEM_GANCHO[0], "-c", "gc.auto=0"]
        for comando in (
            ["init", "-q"],
            ["config", "gc.autoDetach", "false"],
            ["config", "maintenance.autoDetach", "false"],
            ["add", "-A"],
            ["commit", "-q", "-m", "inicio"],
            ["update-ref", "refs/remotes/origin/main", "HEAD"],
        ):
            limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")} | {
                "GIT_CONFIG_NOSYSTEM": "1",
                "HOME": pasta.name,
            }
            subprocess.run(["git", *identidade, *comando], cwd=cls.modelo, env=limpo, check=True)

    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa, self.repo = Path(pasta.name) / "casa", Path(pasta.name) / "repo"
        self.persona = self.casa / "video-dados/persona"
        self.mesa = self.casa / "home-repo/state/crew/_mesa/conversa-do-dono.jsonl"
        self.escrever(self.persona / "bruto/whatsapp.jsonl", [{"texto": REAL}, {"texto": CURTA}])
        self.escrever(self.persona / "bruto/ia.jsonl", [{"texto": DA_IA}])
        self.escrever(self.persona / "bruto/lavish.jsonl", [{"texto": DO_LAVISH}])
        self.escrever(self.mesa, [{"resposta": DA_MESA}])
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": [r"\bberinjela\b"]})
        self.escrever(self.persona / "terceiros.txt", "Sicrana\n")
        shutil.copytree(self.modelo, self.repo)
        self.gh = self.casa / "bin/gh"
        self.escrever(self.gh, "#!/bin/sh\nexit 1\n")
        self.gh.chmod(0o755)
        self.enterContext(
            mock.patch.dict(os.environ, GH_SEM_CONTA | GH_SEM_RASTRO, GH_CONFIG_DIR=str(self.casa / "gh"))
        )

    def escrever(self, arquivo, dados):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(dados, list):
            dados = "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in dados)
        arquivo.write_text(dados if isinstance(dados, str) else json.dumps(dados), encoding="utf-8")

    def git(self, *args):
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
        limpo["PATH"] = f"{self.casa / 'bin'}{os.pathsep}{limpo['PATH']}"
        limpo |= {"HOME": str(self.casa), "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        nome = ["-c", "user.name=t", "-c", f"user.email={EMAIL_DO_DONO}"]
        return subprocess.run(["git", *nome, *args], cwd=self.repo, env=limpo, capture_output=True, text=True)

    def versionado(self, caminho):
        return self.git("ls-files", "--full-name", ":/").stdout.split("\n").index(caminho) + 1

    def commitar(self, mensagem, conteudo, onde="scripts/aprender/nota.md", config=()):
        self.escrever(self.repo / onde, conteudo + "\n")
        self.git("add", "-A")
        opcoes = [opcao for par in ("core.hooksPath=.githooks", *config) for opcao in ("-c", par)]
        return self.git(*opcoes, "commit", "-q", "-m", mensagem)

    def recusado(self, feito, trecho):
        self.assertNotEqual(feito.returncode, 0, feito.stderr)
        self.assertIn(trecho, feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def aceito(self, feito, aviso=""):
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn(aviso, feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def rodar(self, *argumentos):
        return subprocess.run(
            [sys.executable, "-m", "scripts.aprender.vazamento", "--tudo-que-sobe", *argumentos],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=os.environ | {"HOME": str(self.casa), "PYTHONDONTWRITEBYTECODE": "1"},
        )

    def conferir_texto(self, texto, *modo):
        mensagem = self.casa / "mensagem"
        self.escrever(mensagem, texto)
        return self.rodar(*modo, str(mensagem))
