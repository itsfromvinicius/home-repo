import unittest

from scripts.guias.selecao import GUIAS
from scripts.guias.test_guias import CLI, Repositorio


class Indice(Repositorio):
    def test_comando_vivo_citado_so_no_indice_continua_sem_guia(self):
        self.escrever(f"{GUIAS}/SKILL.md", "`python -m scripts.video revisar`\n")
        self.escrever(f"{GUIAS}/kit.md", "kit\n")
        self.escrever(f"{GUIAS}/features/README.md", "| `cli` | `medir`, `portao`, `inedito` |\n")
        self.escrever(f"{GUIAS}/features/pagina.md", "`python -m scripts.video medir`\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.escrever("scripts/video/cli.py", CLI.replace('{"revisar":', '{"inedito": portao, "revisar":'))
        saida = self.mudar("scripts/video/portao.py")
        self.assertEqual(saida["conferir"], [])
        self.assertEqual(
            saida["superficie_sem_guia"],
            [
                {"arquivo": "scripts/video/cli.py", "comandos_novos": ["inedito"]},
                {"arquivo": "scripts/video/portao.py"},
            ],
        )
        self.assertLessEqual({"inedito", "portao"}, set(saida["nao_verificadas"]))


if __name__ == "__main__":
    unittest.main()
