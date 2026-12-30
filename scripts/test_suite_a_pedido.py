import re
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
REF_DA_PR = "          ref: ${{ github.event.pull_request.head.sha }}\n"


def ler(nome):
    return (WORKFLOWS / nome).read_text(encoding="utf-8")


def passos(texto):
    return re.search(r"(?m)^    steps:\n((?:(?:      .*)?\n)+)", texto)[1].rstrip("\n") + "\n"


def nomes(texto):
    return set(re.findall(r"(?m)^    name: (.+)$", texto))


class SuiteAPedido(unittest.TestCase):
    def setUp(self):
        self.texto = ler("suite-a-pedido.yml")

    def test_so_roda_quando_alguem_pede(self):
        self.assertEqual(re.search(r"(?ms)^on:\n(.*?)^\S", self.texto)[1].split(), ["workflow_dispatch:"])

    def test_so_le_o_codigo_e_nao_recebe_segredo(self):
        self.assertEqual(self.texto.count("permissions:"), 1)
        self.assertIn("\npermissions:\n  contents: read\n\n", self.texto)
        for proibido in ("secrets", "github.token", "write", "inputs."):
            self.assertNotIn(proibido, self.texto)

    def test_roda_as_mesmas_4_partes_do_ci(self):
        testes = ler("freios.yml").split("\n  testes:\n")[1].split("\n  auditoria:\n")[0]
        self.assertIn(REF_DA_PR, testes)
        self.assertEqual(passos(self.texto), passos(testes).replace(REF_DA_PR, ""))
        for linha in ("parte: [1, 2, 3, 4]", "fail-fast: false", "timeout-minutes: 15"):
            self.assertIn(linha, self.texto)
            self.assertIn(linha, testes)

    def test_robo_roda_em_job_proprio_com_os_mesmos_passos_do_ci(self):
        def robo(fluxo):
            self.assertEqual(fluxo.count("\n  robo:\n"), 1)
            trecho = fluxo.split("\n  robo:\n")[1]
            return re.split(r"(?m)^  \S", trecho)[0].rstrip()

        ci = robo(ler("freios.yml"))
        pedido = robo(self.texto)
        self.assertIn(REF_DA_PR, ci)
        self.assertIn("run: python -m scripts.testes_sem_pulo scripts/robo_facebook", pedido)
        esperado = ci.replace("name: Robô do Facebook no servidor falso", "name: Robô a pedido no servidor falso")
        condicao = "    if: github.event_name == 'push' || github.event.pull_request.draft == false\n"
        self.assertIn(condicao, ci)
        self.assertEqual(pedido, esperado.replace(REF_DA_PR, "").replace(condicao, ""))

    def test_nenhum_nome_se_passa_por_check_de_outro_fluxo(self):
        for outro in WORKFLOWS.glob("*.yml"):
            if outro.name != "suite-a-pedido.yml":
                with self.subTest(outro=outro.name):
                    self.assertFalse(nomes(self.texto) & nomes(outro.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
