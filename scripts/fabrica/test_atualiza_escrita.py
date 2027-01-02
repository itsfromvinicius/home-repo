import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_escrita as escrita


class Leitura(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_nome_de_segredo_segue_a_lista_dos_freios(self):
        for nome in (".env", ".env.local", "a/ID_RSA", "chave.pem", ".npmrc"):
            self.assertTrue(escrita.e_segredo_pelo_nome(nome), nome)
        for nome in (".env.example", "a/.env.prod.sample", "chave.py", "environment.md"):
            self.assertFalse(escrita.e_segredo_pelo_nome(nome), nome)

    def recusa_do_diff(self, sinal, texto):
        antes = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -0,0 +1 @@\n+x\n"
        try:
            escrita.exigir_sem_segredo(f"{antes}diff --git a/b.py b/b.py\n@@ -1 +1 @@\n{sinal}{texto}")
        except escrita.Recusa as erro:
            return str(erro)
        return ""

    def test_linha_que_imita_o_cabecalho_do_diff_tambem_e_conferida(self):
        chave = "token = 'ghp_" + "a1B2" * 9 + "'"
        for texto in (chave, f"++ {chave}", f"@@ {chave}", f"diff --git {chave}"):
            with self.subTest(texto=texto[:5]):
                self.assertIn("arquivo `b.py` barrado", self.recusa_do_diff("+", texto))

    def test_segredo_que_sai_do_arquivo_nao_barra(self):
        self.assertEqual(self.recusa_do_diff("-", "token = 'ghp_" + "a1B2" * 9 + "'"), "")

    def test_sobra_que_o_repositorio_ignora_nao_entra_salvo_em_conflito(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.temp)
        subprocess.run(["git", "init", "-q"], check=True)
        Path(".gitignore").write_text("*.log\n", encoding="utf-8")
        entrega = self.temp / "entrega"
        entrega.mkdir()
        nomes = ("teste.log", "conflito.log", "novo.txt")
        itens = [{"nome": n, "tipo": "arquivo", "modo": "100644", "numero": i} for i, n in enumerate(nomes)]
        for item in itens:
            (entrega / str(item["numero"])).write_text("x", encoding="utf-8")
        (entrega / escrita.MANIFESTO).write_text(json.dumps(itens), encoding="utf-8")
        self.assertEqual(escrita.aplicar(entrega, ["conflito.log"]), ["conflito.log", "novo.txt"])
        self.assertFalse(Path("teste.log").exists())

    def test_leitura_recusa_pasta_trocada_por_link(self):
        (self.temp / "real").mkdir()
        (self.temp / "real/a").write_text("x", encoding="utf-8")
        (self.temp / "atalho").symlink_to(self.temp / "real")
        with self.assertRaisesRegex(escrita.Recusa, "durante a leitura"):
            escrita.ler_comum(self.temp / "atalho/a", "a")

    def test_leitura_nao_segue_link_nem_pasta_trocada(self):
        for real, atalho in (("real", "atalho"), ("a_real", "z_atalho")):
            (self.temp / real).mkdir()
            (self.temp / real / "a").write_text("x", encoding="utf-8")
            (self.temp / atalho).symlink_to(self.temp / real)
            with self.subTest(atalho=atalho), self.assertRaisesRegex(escrita.Recusa, "durante a leitura"):
                escrita.ler_comum(self.temp / atalho / "a", "a")
        (self.temp / "link").symlink_to(self.temp / "real/a")
        with patch.object(Path, "is_symlink", return_value=False), self.assertRaises(OSError):
            escrita.ler_comum(self.temp / "link", "a")


if __name__ == "__main__":
    unittest.main()
