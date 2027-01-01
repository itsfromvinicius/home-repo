import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada

REPO = "dono/repo"
REAIS = {
    1195: (
        "docs/agents/sugestoes-x-neon.md",
        "scripts/coletor/rascunhos_x.py",
        "scripts/coletor/sugestoes_x.py",
        "scripts/coletor/sugestoes_x_checks.py",
        "scripts/coletor/test_leitor_vps_dados.py",
        "scripts/coletor/test_sugestoes_x.py",
        "scripts/coletor/test_teto_autor_x.py",
        "scripts/mutar/equivalentes.json",
    ),
    1189: (
        "docs/agents/responder-contribuicao.md",
        "scripts/posts_x/responder.py",
        "scripts/posts_x/responder_contribuicao.py",
        "scripts/posts_x/telas/responder-lista.mjs",
        "scripts/posts_x/telas/responder.mjs",
        "scripts/posts_x/telas/responder.test.cjs",
        "scripts/posts_x/test_responder_contribuicao.py",
        "scripts/posts_x/test_tela_responderam.py",
    ),
    1275: (
        "docs/agents/selecao-de-ideias.md",
        "scripts/mutar/equivalentes.json",
        "scripts/posts_x/ideias_hoje.py",
        "scripts/posts_x/resultado.py",
        "scripts/posts_x/telas/outras.css",
        "scripts/posts_x/telas/outras.mjs",
        "scripts/posts_x/telas/outras.test.cjs",
        "scripts/posts_x/test_resultado.py",
    ),
}
SINTETICA = (
    ".github/workflows/agent-review.yml",
    ".sandcastle/agent-workflows/review/prompt.md",
)


class RevisaSempre(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.git("init", "-qb", "main")
        for chave, valor in (
            ("user.name", "t"),
            ("user.email", "t@example.com"),
            ("core.hooksPath", "/dev/null"),
        ):
            self.git("config", chave, valor)
        self.escrever("README.md", ".github/workflows/agent-review.yml")
        self.base = self.gravar()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.pasta, text=True).strip()

    def escrever(self, *nomes, texto="base"):
        for nome in nomes:
            arquivo = self.pasta / nome
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text(texto, encoding="utf-8")

    def gravar(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def proposta(self, *nomes):
        self.git("checkout", "-qB", "proposta", "main")
        self.escrever(*nomes, texto="proposta")
        return self.pedir(nomes, self.gravar())

    def pedir(self, nomes, ponta, pedido="agent:review", **atual):
        self.git("checkout", "-q", "main")
        pr = {
            "number": 7,
            "user": {"login": "dono"},
            "base": {"sha": self.base},
            "head": {"sha": ponta, "ref": "pi/x", "repo": {"full_name": REPO}},
        }
        with (
            mock.patch.object(entrada, "gh", return_value={**pr, "changed_files": len(nomes), **atual}),
            mock.patch.object(entrada, "paginas", return_value=[{"filename": nome} for nome in nomes]),
            mock.patch.object(entrada, "revisada", return_value=False),
            mock.patch.object(entrada, "PASTA", self.pasta / ".github/workflows"),
        ):
            return entrada.resultado({"pull_request": pr, "label": {"name": pedido}}, REPO, None)

    def test_replay_das_prs_recusadas(self):
        for numero, nomes in {**REAIS, "sintética": SINTETICA}.items():
            with self.subTest(pr=numero):
                self.assertEqual("liberado=sim", self.proposta(*nomes))

    def test_conserto_aceita_qualquer_arquivo(self):
        for nomes in (*REAIS.values(), SINTETICA, ["scripts/freios/x.py"], [".githooks/x"], ["AGENTS.md"]):
            with self.subTest(nomes=nomes[:1]):
                self.assertEqual("liberado=sim", self.pedir(nomes, self.base, "agent:implement"))

    def test_arquivo_comum_continua_podendo_ser_corrigido(self):
        self.assertEqual("liberado=sim", self.proposta("scripts/a.py", "docs/b.md"))

    def test_so_conserto_confere_arquivos(self):
        self.git("checkout", "-qb", "fabrica", "main")
        self.escrever(*SINTETICA, texto="proposta")
        ponta = self.gravar()
        for pedido in ("agent:explore", "agent:spec"):
            with self.subTest(pedido=pedido):
                self.assertEqual("liberado=sim", self.pedir(SINTETICA, ponta, pedido))

    def test_as_travas_que_nao_sao_de_arquivo_ficam(self):
        head = self.git("rev-parse", "HEAD")
        self.assertIn("mudou depois", self.pedir(["docs/a.md"], head, head={"sha": "outro"}))
        self.assertIn(
            "bloqueada",
            self.pedir(["docs/a.md"], head, labels=[{"name": "agent:blocked"}]),
        )


if __name__ == "__main__":
    unittest.main()
