import os
import shutil
import unittest

from scripts.fabrica import entrega, test_entrega


class Vedadas(unittest.TestCase):
    git = test_entrega.Entrega.git
    commit = test_entrega.Entrega.commit
    passar = test_entrega.Entrega.passar
    saida = test_entrega.Entrega.saida

    def setUp(self):
        test_entrega.Entrega.setUp(self)
        for repositorio in ("origem", "limpo"):
            self.git("-C", str(self.raiz / repositorio), "config", "maintenance.auto", "false")

    def test_merge_da_main_que_muda_arquivo_vedado_e_aceito(self):
        self.commit(".github/x.yml", "um")
        self.git("switch", "-qc", "proposta")
        self.base = self.commit("b.txt", "um")
        self.git("switch", "-q", "main")
        principal = self.commit(".github/x.yml", "dois")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main", "proposta")
        self.git("switch", "-q", "proposta")
        self.git("merge", "-q", "--no-edit", principal)
        self.passar()
        self.assertNotIn("refused_folders", self.saida())

    def test_recusa_cada_pasta_vedada_e_diz_qual(self):
        for numero, pasta in enumerate((".githooks", "scripts/freios", ".github", ".claude")):
            with self.subTest(pasta=pasta):
                self.git("switch", "-q", "-C", f"ramo{numero}", self.base)
                self.commit(f"{pasta}/x", "um")
                with self.assertRaisesRegex(entrega.Recusa, f"changed {pasta.replace('.', '[.]')},"):
                    self.passar()
                self.assertIn(f"refused_folders={pasta}\n", self.saida())
                os.chdir(self.raiz / "origem")
                shutil.rmtree(self.raiz / "pacote")
                (self.raiz / "saida").unlink()

    def test_aceita_pastas_vizinhas_das_vedadas(self):
        for nome in ("docs/agents/x.md", "scripts/mutar/x.py", "scripts/freios-novos/x.py", ".githooks-doc.md"):
            self.commit(nome, "um")
        self.passar()
        self.assertNotIn("refused_folders", self.saida())


if __name__ == "__main__":
    unittest.main()
