import builtins
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import fluxos
from scripts.freios.github_api import ErroDoGitHub

SO_LE = "on: pull_request\npermissions: {contents: read}\njobs: {a: {runs-on: x}}\n"
LIGADO = {"FABRICA_AMBIENTE": "chaves da fabrica", "CHAVE_NO_REPOSITORIO": "nao"}
SO_MAIN = {"total_count": 1, "branch_policies": [{"name": "main", "type": "branch"}]}
LIMITADO = {"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}


class Nomes(unittest.TestCase):
    def test_reconhece_fluxo_em_qualquer_forma_de_escrever(self):
        for nome in (".github/workflows/x.yml", ".github/./Actions/x", "a/../.github/workflows/x", ".github"):
            self.assertTrue(fluxos.e_fluxo(nome), nome)
        for nome in (".github/CODEOWNERS", "docs/.github/workflows/x", ".github/workflows-novos/x", ".githooks/x"):
            self.assertFalse(fluxos.e_fluxo(nome), nome)

    def test_alcance_segue_a_resposta_conferida_e_so_sem_ela_a_variavel(self):
        casos = (
            ({}, False),
            ({"FABRICA_AMBIENTE": ""}, False),
            ({"FABRICA_AMBIENTE": "x"}, True),
            ({"FABRICA_AMBIENTE": "x", "FLUXOS_ABERTOS": ""}, False),
            ({"FLUXOS_ABERTOS": "sim"}, True),
        )
        for ambiente, alcanca in casos:
            with self.subTest(ambiente):
                self.assertIs(alcanca, fluxos.alcancam(ambiente))


class Escrita(unittest.TestCase):
    def test_so_passa_o_que_declara_leitura_por_inteiro(self):
        for texto in (
            SO_LE,
            "on: [push]\njobs: {a: {runs-on: x, permissions: {}}}\n",
            "on: push\npermissions: read-all\njobs: {a: {runs-on: x}}\n",
            "on: {schedule: [{cron: '0 0 * * *'}]}\npermissions: write-all\njobs: {a: {uses: ./x}}\n",
        ):
            with self.subTest(texto):
                self.assertFalse(fluxos.pede_escrita_no_ramo(texto))

    def test_duvida_conta_como_escrita(self):
        job = "{a: {runs-on: x, permissions: {contents: write}}}"
        for texto in (
            SO_LE.replace("{contents: read}", "{contents: write}"),
            SO_LE.replace("{contents: read}", "write-all"),
            SO_LE.replace("read", "write").replace("runs-on: x", "runs-on: x, permissions: {contents: read}"),
            SO_LE.replace("{contents: read}", "${{ x }}"),
            SO_LE.replace("permissions: {contents: read}\n", ""),
            SO_LE.replace("{a: {runs-on: x}}", job),
            SO_LE.replace("runs-on: x", "uses: ./.github/workflows/y.yml"),
            SO_LE.replace("runs-on: x", "runs-on: x, Permissions: write-all"),
            SO_LE.replace("on: pull_request", "on: [schedule, pull_request]").replace("read", "write"),
            SO_LE.replace("on: pull_request", "on: workflow_dispatch").replace("read", "write"),
            SO_LE.replace("on: pull_request", "x: 1"),
            SO_LE + "Permissions: write-all\n",
            SO_LE.replace("{a: {runs-on: x}}", "{}"),
            SO_LE.replace("{a: {runs-on: x}}", "{a: texto}"),
            "on: [",
            "texto",
            "",
            "--- a\n--- b\n",
            "a: !!python/object:x {}\n",
            "{" * 5000,
        ):
            with self.subTest(texto[:80]):
                self.assertTrue(fluxos.pede_escrita_no_ramo(texto))

    def test_sem_leitor_de_yaml_tudo_conta_como_escrita(self):
        importar = builtins.__import__

        def sem_yaml(nome, *resto):
            if nome == "yaml":
                raise ImportError(nome)
            return importar(nome, *resto)

        with mock.patch.object(builtins, "__import__", side_effect=sem_yaml):
            self.assertTrue(fluxos.pede_escrita_no_ramo(SO_LE))

    def test_fechado_recusa_todo_fluxo_sem_ler(self):
        nomes = [".github/workflows/x.yml", "a.py", ".github/actions/a/action.yml"]
        self.assertEqual([nomes[0], nomes[2]], fluxos.recusados(nomes, mock.Mock(side_effect=AssertionError), {}))
        self.assertEqual([], fluxos.recusados(["a.py"], mock.Mock(side_effect=AssertionError), {}))

    def test_arquivo_que_nao_e_texto_comum_e_recusado(self):
        nome = ".github/workflows/x.yml"
        self.assertEqual([nome], fluxos.recusados([nome], lambda: {nome: None}, {"FLUXOS_ABERTOS": "sim"}))


class Abertura(unittest.TestCase):
    def motivo(self, ambiente=LIGADO, politica=LIMITADO, regras=SO_MAIN):
        cliente = mock.Mock()
        cliente.pedir.side_effect = [politica, regras]
        motivo = fluxos.por_que_fechados(ambiente, cliente)
        if cliente.pedir.called:
            self.assertEqual("environments/chaves%20da%20fabrica", cliente.pedir.call_args_list[0].args[1])
        return motivo

    def test_abre_so_com_tudo_no_lugar(self):
        self.assertIsNone(self.motivo())

    def test_variavel_vazia_ou_chave_no_repositorio_fecha(self):
        self.assertIn("vazia", self.motivo({}))
        for valor in ("sim", "", None):
            self.assertIn("fora do environment", self.motivo({**LIGADO, "CHAVE_NO_REPOSITORIO": valor}))

    def test_environment_ausente_ou_que_aceita_outro_ramo_fecha(self):
        protegidos = {"protected_branches": True, "custom_branch_policies": False}
        for politica in (None, protegidos):
            self.assertIn("não limita", self.motivo(politica={"deployment_branch_policy": politica}))
        main = SO_MAIN["branch_policies"][0]
        for regras in (
            {"total_count": 0, "branch_policies": []},
            {"total_count": 2, "branch_policies": [main]},
            {"total_count": 2, "branch_policies": [main, {"name": "pi/*", "type": "branch"}]},
            {"total_count": 1, "branch_policies": [{"name": "*", "type": "branch"}]},
            {"total_count": 1, "branch_policies": [{"name": "main", "type": "tag"}]},
        ):
            self.assertIn("mais do que", self.motivo(regras=regras))
        cliente = mock.Mock()
        cliente.pedir.side_effect = ErroDoGitHub("404")
        self.assertIn("não consegui", fluxos.por_que_fechados(LIGADO, cliente))

    def test_grava_a_resposta_para_os_outros_jobs(self):
        for motivo, esperado in ((None, "abertos=sim\n"), ("x", "abertos=\n")):
            with (
                tempfile.TemporaryDirectory() as pasta,
                mock.patch.object(fluxos, "por_que_fechados", return_value=motivo),
                mock.patch.object(fluxos, "Cliente"),
                mock.patch("builtins.print"),
            ):
                saida = Path(pasta, "saida")
                fluxos.main({"GITHUB_OUTPUT": str(saida)})
                self.assertEqual(esperado, saida.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
