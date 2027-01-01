import contextlib
import hashlib
import os
import re
import runpy
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts.fabrica import sobras

RAIZ = Path(__file__).resolve().parents[2]
PASSOS = {
    "implement": "Check the agent committed",
    "implement-pr": "Pack the commits, the text and the screenshots",
    "review": "Pack the commits, the text and the screenshots",
}
VELHO = "scripts/velho.py"


def comando_do_passo(fluxo):
    texto = (RAIZ / f".github/workflows/agent-{fluxo}.yml").read_text(encoding="utf-8")
    padrao = rf"- name: {PASSOS[fluxo]}\n(?:        .*\n|          .*\n)*?        run: \|\n((?:          .*\n)+)"
    return textwrap.dedent(re.search(padrao, texto)[1])


def hash_do_git(texto):
    dados = texto.encode()
    return hashlib.sha1(b"blob %d\0%b" % (len(dados), dados), usedforsecurity=False).hexdigest()


class SobrasDoAgente(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.temp = Path(temporaria.name)
        self.repo = self.temp / "repo"
        for pasta in ("fabrica", "freios"):
            shutil.copytree(
                RAIZ / "scripts" / pasta,
                self.repo / "scripts" / pasta,
                ignore=shutil.ignore_patterns("__pycache__", "node_modules"),
            )
        shutil.copy(RAIZ / "scripts/__init__.py", self.repo / "scripts")
        shutil.copytree(self.repo / "scripts", self.temp / "fabrica/scripts")
        (self.repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
        self.escrever(VELHO, "velho\n")
        self.git("init", "-q")
        self.commit()
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("update-ref", "refs/remotes/origin/main", self.base)

    def git(self, *args):
        comando = ["git", "-c", "user.name=a", "-c", "user.email=a@b.invalid", "-c", "core.hooksPath=/dev/null", *args]
        return subprocess.run(comando, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def escrever(self, nome, texto):
        (self.repo / nome).write_text(texto, encoding="utf-8")

    def commit(self):
        self.git("add", "-A", "--", ".", f":!{VELHO}" if hasattr(self, "base") else ".")
        self.git("commit", "-qm", "x")

    def apagar(self):
        self.git("rm", "-q", "--cached", VELHO)
        self.git("commit", "-qm", "apaga")

    def rodar(self, fluxo, confiavel=RAIZ):
        shutil.rmtree(self.temp / "delivery", ignore_errors=True)
        ambiente = {
            **os.environ,
            "BASE": self.base,
            "HEAD_SHA": self.base,
            "GITHUB_SHA": self.base,
            "GITHUB_WORKSPACE": str(confiavel),
            "RUNNER_TEMP": str(self.temp),
            "GITHUB_OUTPUT": "/dev/null",
        }
        return subprocess.run(
            ["bash", "-c", comando_do_passo(fluxo).replace("/var/lib/fabrica-base", str(confiavel))],
            cwd=self.repo,
            env=ambiente,
            capture_output=True,
            text=True,
        )

    def passa(self, fluxo):
        feito = self.rodar(fluxo)
        self.assertEqual(0, feito.returncode, feito.stdout + feito.stderr)
        self.assertNotIn("uncommitted changes", feito.stdout)
        self.assertFalse((self.repo / VELHO).exists())

    def reprova(self, fluxo):
        feito = self.rodar(fluxo)
        self.assertIn("uncommitted changes", feito.stdout, feito.stderr)
        self.assertEqual(0 if fluxo == "implement-pr" else 1, feito.returncode, feito.stderr)

    def test_base_confiavel_sem_o_modulo_nao_derruba_a_entrega(self):
        (self.temp / "fabrica/scripts/fabrica/sobras.py").unlink()
        for fluxo in ("implement-pr", "review"):
            with self.subTest(fluxo):
                feito = self.rodar(fluxo, confiavel=self.temp / "fabrica")
                self.assertEqual(0, feito.returncode, feito.stdout + feito.stderr)

    def test_sobras_roda_da_copia_que_o_agente_nao_altera(self):
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.assertIn(
                    "PYTHONPATH=/var/lib/fabrica-base python3 -P -m scripts.fabrica.sobras", comando_do_passo(fluxo)
                )

    def test_apagar_pelo_indice_passa(self):
        self.apagar()
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.escrever(VELHO, "velho\n")
                self.passa(fluxo)

    def test_renomear_pelo_indice_passa(self):
        self.escrever("scripts/novo.py", "velho\n")
        self.git("rm", "-q", "--cached", VELHO)
        self.commit()
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.escrever(VELHO, "velho\n")
                self.passa(fluxo)
                self.assertTrue((self.repo / "scripts/novo.py").exists())

    def test_arquivo_solto_novo_reprova(self):
        self.apagar()
        self.escrever("scripts/solto.py", "velho\n")
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertTrue((self.repo / "scripts/solto.py").exists())

    def test_sobra_alterada_reprova(self):
        self.apagar()
        self.escrever(VELHO, "mudado\n")
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertEqual("mudado\n", (self.repo / VELHO).read_text(encoding="utf-8"))

    def test_sobra_trocada_por_link_nao_e_seguida(self):
        self.apagar()
        alvo = self.temp / "alvo"
        alvo.write_text("velho\n", encoding="utf-8")
        (self.repo / VELHO).unlink()
        (self.repo / VELHO).symlink_to(alvo)
        for fluxo in PASSOS:
            with self.subTest(fluxo):
                self.reprova(fluxo)
                self.assertTrue((self.repo / VELHO).is_symlink())
                self.assertTrue(alvo.exists())

    def test_instrucao_apagada_antes_da_revisao_nao_derruba_o_registro(self):
        self.escrever("AGENTS.md", "regras\n")
        (self.repo / ".claude/skills").mkdir(parents=True)
        (self.repo / ".claude/skills/x").symlink_to("../../AGENTS.md")
        self.commit()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        nomes = ("AGENTS.md", ".claude/skills/x")
        self.git("rm", "-q", "--cached", *nomes)
        self.git("commit", "-qm", "apaga as instruções")
        self.base = self.git("rev-parse", "HEAD").strip()
        (self.repo / ".git/info/exclude").write_text("/AGENTS.md\n/.claude/skills/x\n", encoding="utf-8")
        feito = self.rodar("review")
        self.assertEqual(0, feito.returncode, feito.stdout + feito.stderr)
        self.assertEqual([], [nome for nome in nomes if os.path.lexists(self.repo / nome)])
        self.escrever("AGENTS.md", "mudado\n")
        feito = self.rodar("review")
        self.assertEqual(1, feito.returncode)
        self.assertIn("escondidos", feito.stdout + feito.stderr)

    def limpar(self):
        with contextlib.chdir(self.repo):
            sobras.limpar(self.base)

    def test_sobra_ja_apagada_do_disco_nao_e_erro(self):
        self.git("rm", "-q", VELHO)
        self.git("commit", "-qm", "apaga")
        self.limpar()
        self.assertFalse((self.repo / VELHO).exists())

    def test_caminho_de_volta_no_indice_fica(self):
        self.apagar()
        self.git("add", VELHO)
        self.limpar()
        self.assertTrue((self.repo / VELHO).exists())

    def test_nome_com_curinga_vale_ao_pe_da_letra(self):
        for nome in ("scripts/a*.py", "scripts/ab.py"):
            self.escrever(nome, "x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "dois")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("--literal-pathspecs", "rm", "-q", "--cached", "scripts/a*.py")
        self.git("commit", "-qm", "apaga")
        self.limpar()
        self.assertFalse((self.repo / "scripts/a*.py").exists())
        self.assertTrue((self.repo / "scripts/ab.py").exists())

    def test_pasta_trocada_por_link_nao_e_seguida(self):
        (self.repo / "scripts/sub").mkdir()
        self.escrever("scripts/sub/x.py", "x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "sub")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-qr", "--cached", "scripts/sub")
        self.git("commit", "-qm", "apaga")
        shutil.move(self.repo / "scripts/sub", self.temp / "fora")
        (self.repo / "scripts/sub").symlink_to(self.temp / "fora")
        self.limpar()
        self.assertTrue((self.temp / "fora/x.py").exists())

    def test_link_apagado_pelo_commit_nao_e_sobra(self):
        (self.repo / "scripts/atalho").symlink_to("velho.py")
        self.git("add", "-A")
        self.git("commit", "-qm", "atalho")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "--cached", "scripts/atalho")
        self.git("commit", "-qm", "apaga")
        (self.repo / "scripts/atalho").unlink()
        self.escrever("scripts/atalho", "velho.py")
        self.limpar()
        self.assertTrue((self.repo / "scripts/atalho").exists())

    def test_varias_sobras_saem_de_uma_vez(self):
        nomes = [f"scripts/{letra}.py" for letra in "abcd"]
        for nome in nomes:
            self.escrever(nome, f"{nome}\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "quatro")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "--cached", *nomes)
        self.git("commit", "-qm", "apaga")
        self.limpar()
        self.assertEqual([], [nome for nome in nomes if (self.repo / nome).exists()])

    def test_alterada_de_hash_menor_ou_maior_fica(self):
        self.apagar()
        original = self.git("rev-parse", f"{self.base}:{VELHO}").strip()
        menor = next(t for t in (f"mudado {n}\n" for n in range(100_000)) if hash_do_git(t) < original)
        maior = next(t for t in (f"mudado {n}\n" for n in range(100_000)) if hash_do_git(t) > original)
        for texto in (menor, maior):
            with self.subTest(texto):
                self.escrever(VELHO, texto)
                self.limpar()
                self.assertTrue((self.repo / VELHO).exists())

    def test_link_que_o_robo_mudou_fica(self):
        atalho = self.repo / "scripts/atalho"
        atalho.symlink_to("velho.py")
        self.git("add", "-A")
        self.git("commit", "-qm", "atalho")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "--cached", "scripts/atalho")
        self.git("commit", "-qm", "tira")
        for destino in ("aaa.py", "zzz.py"):
            with self.subTest(destino):
                atalho.unlink()
                atalho.symlink_to(destino)
                self.limpar()
                self.assertTrue(atalho.is_symlink())

    def test_pasta_trocada_por_link_que_ordena_antes_ou_depois(self):
        for destino in ("aaa", "zzz"):
            with self.subTest(destino), contextlib.chdir(self.repo):
                (self.repo / destino).mkdir()
                (self.repo / f"m-{destino}").symlink_to(destino)
                self.assertTrue(sobras.passa_por_link_simbolico(f"m-{destino}/x.py"))

    def test_link_para_destino_que_ordena_depois_nao_e_seguido(self):
        self.apagar()
        alvo = self.temp / "zzz"
        alvo.write_text("velho\n", encoding="utf-8")
        (self.repo / VELHO).unlink()
        (self.repo / VELHO).symlink_to(alvo)
        self.limpar()
        self.assertTrue((self.repo / VELHO).is_symlink())

    def test_carregar_o_modulo_nao_apaga_nada(self):
        with contextlib.chdir(self.repo):
            self.assertIn("limpar", runpy.run_path(sobras.__file__, run_name="Importado"))


if __name__ == "__main__":
    unittest.main()
