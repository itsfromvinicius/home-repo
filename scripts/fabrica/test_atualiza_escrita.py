import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_escrita as escrita


class Leitura(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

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
