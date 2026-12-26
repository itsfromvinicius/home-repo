import contextlib
import io
import unittest

from scripts.freios import de_fora, principal
from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.contexto import carregar_json

SLUG = "itsfromvinicius/PerpetualMiner"
LICENCA = "licencas/agpl-3.0/LICENSE.md"
PARECIDOS = ("LICENSE.md", "licencas/agpl-3.0/OUTRO.md", "licencas/mit/LICENSE.md", "docs/licencas/agpl-3.0/LICENSE.md")
GRANDE = "texto " * carregar_json("limites.json")["tamanho"]["bytes_maximos"] + "\n"


class LicencaAgpl(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)

    def rodar(self, slug=SLUG):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = principal.main(["--tudo", "--so", "tamanho", "--raiz", str(self.repo.raiz), "--repo", slug, "--base", "nenhuma"])
        return codigo, saida.getvalue()

    def test_a_lista_tem_so_o_caminho_exato_da_licenca(self):
        excecoes = de_fora.ler_lista()["repos"][SLUG]["excecoes"]["tamanho"]
        self.assertEqual([item["glob"] for item in excecoes if "voz" not in item["glob"]], [LICENCA])

    def test_a_licenca_passa_acima_do_teto(self):
        self.repo.adicionar(LICENCA, GRANDE)
        self.assertEqual(self.rodar()[0], 0)

    def test_outro_arquivo_grande_continua_barrado(self):
        for caminho in (LICENCA, *PARECIDOS):
            self.repo.adicionar(caminho, GRANDE)
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 1)
        barrados = {linha.split(":")[0].strip() for linha in saida.splitlines() if "acima do teto de" in linha and "bytes," in linha}
        self.assertEqual(barrados, set(PARECIDOS))

    def test_o_mesmo_caminho_em_outro_repo_reprova(self):
        self.repo.adicionar(LICENCA, GRANDE)
        codigo, saida = self.rodar("dono/outro")
        self.assertEqual(codigo, 1)
        self.assertIn(LICENCA, saida)


if __name__ == "__main__":
    unittest.main()
