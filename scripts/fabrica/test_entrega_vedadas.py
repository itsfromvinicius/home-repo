import contextlib
import os
import shutil
import unittest
from unittest.mock import patch

from scripts.fabrica import entrega, test_entrega

SO_LE = "on: pull_request\npermissions: {contents: read}\njobs: {a: {runs-on: x}}\n"
ESCREVE = SO_LE.replace("read", "write")


class Pastas(unittest.TestCase):
    git = test_entrega.Entrega.git
    commit = test_entrega.Entrega.commit
    passar = test_entrega.Entrega.passar
    saida = test_entrega.Entrega.saida
    trazer_main_confiavel = test_entrega.Entrega.trazer_main_confiavel

    def setUp(self):
        test_entrega.Entrega.setUp(self)
        for repositorio in ("origem", "limpo"):
            self.git("-C", str(self.raiz / repositorio), "config", "maintenance.auto", "false")

    def limpar(self):
        os.chdir(self.raiz / "origem")
        self.git("reset", "-q", "--hard", self.base)
        shutil.rmtree(self.raiz / "pacote", ignore_errors=True)
        (self.raiz / "saida").unlink(missing_ok=True)

    def test_toda_pasta_que_nao_e_fluxo_passa_em_qualquer_entrega(self):
        nomes = (".githooks/x", "scripts/freios/x.py", ".claude/x", ".github/x.md", "AGENTS.md", ".sandcastle/x")
        for nome in nomes:
            with self.subTest(nome), patch.dict(os.environ, {"FLUXOS_ABERTOS": ""}):
                self.commit(nome, "um")
                self.passar()
                self.assertNotIn("refused_folders", self.saida())
                self.limpar()

    def test_recusa_nao_culpa_fluxo_que_veio_do_merge_da_main(self):
        self.trazer_main_confiavel(".github/workflows/da-main.yml")
        self.commit(".github/workflows/meu.yml", "um")
        with self.assertRaises(entrega.Recusa):
            self.passar()
        self.assertIn("refused_folders=.github/workflows/meu.yml\n", self.saida())

    def test_pasta_trocada_por_link_e_recusada_mesmo_aberta(self):
        for nome in (".github", ".github/workflows", ".github/actions"):
            with self.subTest(nome), patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
                (self.raiz / "origem" / nome).parent.mkdir(exist_ok=True)
                (self.raiz / "origem" / nome).symlink_to("outra")
                self.git("add", "-A")
                self.git("commit", "-qm", "x")
                with self.assertRaises(entrega.Recusa):
                    self.passar()
                self.limpar()

    def test_fluxo_que_e_link_nao_tem_o_destino_lido_como_texto(self):
        pasta = self.raiz / "origem/.github/workflows"
        pasta.mkdir(parents=True)
        (pasta / "x.yml").symlink_to("outro.yml")
        self.base = self.commit(".github/workflows/outro.yml", SO_LE)
        self.assertEqual(
            {".github/workflows/outro.yml": SO_LE, ".github/workflows/x.yml": None}, entrega.fluxos_do_commit("HEAD")
        )
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main")
        self.commit(".github/actions/a/action.yml", "x")
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}), self.assertRaisesRegex(entrega.Recusa, "x.yml"):
            self.passar()

    def test_aberta_entrega_fluxo_que_so_le_e_recusa_o_que_escreve(self):
        casos = (
            (SO_LE, True),
            (ESCREVE, False),
            (SO_LE.replace("permissions: {contents: read}\n", ""), False),
            (": quebrado: [", False),
        )
        for texto, passa in casos:
            with self.subTest(texto), patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
                self.commit(".github/workflows/x.yml", texto)
                recusa = contextlib.nullcontext() if passa else self.assertRaisesRegex(entrega.Recusa, "x.yml")
                with recusa:
                    self.passar()
                self.limpar()

    def test_fluxo_da_principal_que_ganha_chave_ou_codigo_da_pr_nao_e_publicado(self):
        nome = ".github/workflows/x.yml"
        com_chave = ESCREVE.replace("on: pull_request", "on: schedule")
        self.base = self.commit(nome, com_chave)
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main")
        casos = (
            com_chave.replace("runs-on: x", "runs-on: '${{ secrets.X }}'"),
            com_chave.replace("runs-on: x", "runs-on: x, steps: [{run: gh pr checkout 1}]"),
            com_chave.replace("permissions: {contents: write}\n", ""),
        )
        for texto in casos:
            with self.subTest(texto), patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
                self.commit(nome, texto)
                with self.assertRaisesRegex(entrega.Recusa, "x.yml"):
                    self.passar()
                self.limpar()

    def test_renomear_fluxo_que_escreve_e_mudar_acao_usada_por_ele_sao_recusados(self):
        self.base = self.commit(".github/workflows/x.yml", ESCREVE + "# uses: ./.github/actions/a\n")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main")

        def renomear():
            self.git("mv", ".github/workflows/x.yml", ".github/workflows/y.yml")
            self.git("commit", "-qm", "move")

        casos = ((renomear, "y.yml"), (lambda: self.commit(".github/actions/a/action.yml", "x"), "x.yml"))
        for mudar, recusado in casos:
            with self.subTest(recusado), patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
                mudar()
                with self.assertRaisesRegex(entrega.Recusa, recusado):
                    self.passar()
                self.limpar()


if __name__ == "__main__":
    unittest.main()
