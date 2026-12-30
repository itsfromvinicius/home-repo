import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.contexto import RAIZ_PADRAO, carregar_json

SEGREDO = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
EMAIL = "fulano.de.tal" + "@" + "gmail.com"
SH = shutil.which("sh")


@unittest.skipUnless(SH, "sh é necessário")
class DadoQueOGanchoBarra(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name)
        self.repo.adicionar("inicio.md", "oi\n")
        self.repo.commitar("começo")
        for nome, modo in (("pre-commit", "--commit"), ("commit-msg", '--mensagem "$1"')):
            gancho = self.casa / nome
            gancho.write_text(
                f'#!{SH}\nexec "{sys.executable}" "{RAIZ_PADRAO}/scripts/freios/freios.py" {modo}\n', encoding="utf-8"
            )
            gancho.chmod(0o755)
        self.repo.git("config", "user.email", carregar_json("limites.json")["autoria"]["emails_do_dono"][0])
        self.repo.git("config", "core.hooksPath", str(self.casa))

    def tentar(self, conteudo, nome="novo.md", mensagem="tentativa", extra=()):
        self.repo.adicionar(nome, conteudo)
        antes = self.repo.git("rev-parse", "HEAD")
        with mock.patch.dict(os.environ, {"FREIOS_NOMES": str(self.casa / "nomes.txt")}):
            resposta = subprocess.run(
                ["git", "commit", "-q", "-m", mensagem, *extra],
                cwd=self.repo.raiz,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
        entrou = self.repo.git("rev-parse", "HEAD") != antes
        return entrou, resposta.stdout + resposta.stderr

    def barra(self, verificacao, valor, conteudo):
        entrou, saida = self.tentar(conteudo)
        self.assertFalse(entrou, saida)
        self.assertIn(f"✗ {verificacao}", saida)
        self.assertNotIn(valor, saida)

    def test_segredo_nao_entra_no_commit(self):
        self.barra("segredo", SEGREDO, f"o token é {SEGREDO}\n")

    def test_email_de_pessoa_nao_entra_no_commit(self):
        self.barra("dados_pessoais", EMAIL, f"fale com {EMAIL}\n")

    def test_nome_da_lista_nao_entra_no_commit(self):
        (self.casa / "nomes.txt").write_text("Fulana Inventada\n", encoding="utf-8")
        self.barra("dados_pessoais", "Fulana Inventada", "a Fulana Inventada pediu\n")

    def test_bom_nao_oculta_o_primeiro_nome(self):
        (self.casa / "nomes.txt").write_text("Zeta92\n", encoding="utf-8-sig")
        self.barra("dados_pessoais", "Zeta92", "Zeta92\n")

    def test_lista_vazia_nao_promete_cobertura_integral(self):
        (self.casa / "nomes.txt").write_bytes(b"")
        entrou, saida = self.tentar("abc\n")
        self.assertTrue(entrou, saida)
        self.assertIn("! dados_pessoais", saida)
        self.assertIn("cobertura parcial", saida)
        self.assertNotIn("✓ dados_pessoais", saida)
        self.assertNotIn("tudo certo", saida)

    def test_arquivo_de_credencial_nao_entra_no_commit(self):
        entrou, saida = self.tentar("PORTA=1\n", ".env")
        self.assertFalse(entrou, saida)
        self.assertIn("✗ segredo", saida)

    def test_email_errado_no_git_nao_entra_no_commit(self):
        self.repo.git("config", "user.email", "agente@example.com")
        entrou, saida = self.tentar("nada demais\n")
        self.assertFalse(entrou, saida)
        self.assertIn("este commit: autor agente@example.com, committer agente@example.com", saida)

    def test_autor_trocado_na_linha_de_comando_nao_entra(self):
        entrou, saida = self.tentar("nada demais\n", extra=["--author", "Agente <agente@example.com>"])
        self.assertFalse(entrou, saida)
        self.assertIn("este commit: autor agente@example.com", saida)
        self.assertNotIn("committer", saida)

    def test_coautor_na_mensagem_nao_entra_no_commit(self):
        entrou, saida = self.tentar("nada demais\n", mensagem="muda\n\nCo-Authored-By: Agente <agente@example.com>")
        self.assertFalse(entrou, saida)
        self.assertIn("a mensagem deste commit tem Co-authored-by", saida)

    def test_com_a_lista_o_texto_comum_entra_com_tudo_certo(self):
        (self.casa / "nomes.txt").write_text("Fulana Inventada\n", encoding="utf-8")
        entrou, saida = self.tentar("nada demais, escreva para nome@example.com\n")
        self.assertTrue(entrou, saida)
        self.assertIn("✓ dados_pessoais", saida)
        self.assertIn("tudo certo", saida)

    def test_sem_a_lista_o_commit_entra_mas_diz_que_nao_conferiu_os_nomes(self):
        entrou, saida = self.tentar("nada demais\n")
        self.assertTrue(entrou, saida)
        self.assertIn("! dados_pessoais: passou só em parte, NÃO conferi nomes de pessoa", saida)
        self.assertIn("nada reprovou, mas NÃO conferi nomes de pessoa", saida)
        self.assertNotIn("✓ dados_pessoais", saida)
        self.assertNotIn("tudo certo", saida)


if __name__ == "__main__":
    unittest.main()
