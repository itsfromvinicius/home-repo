import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.fabrica import entrada, passo
from scripts.fabrica.test_passo import FUSAO, HEAD, REPO, simulado
from scripts.freios.github_api import Cliente, ErroDoGitHub

VARIAVEL = f"PASSO_12_{HEAD.upper()}"


class AgendaComVpsLigada(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(mock.patch.object(passo, "autorizada", return_value=True))
        self.github = simulado()
        self.reservas = {}

    def pedir(self, _cliente, metodo, rota, corpo=None):
        if not rota.startswith("actions/variables"):
            return self.github.pedir(metodo, rota, corpo)
        if metodo == "POST":
            if corpo["name"] in self.reservas:
                raise ErroDoGitHub("o GitHub respondeu 409 a actions/variables")
            self.reservas[corpo["name"]] = corpo["value"]
            return None
        nome = rota.rpartition("/")[2]
        if metodo == "DELETE":
            return self.reservas.pop(nome)
        return {"value": self.reservas[nome], "created_at": datetime.now(timezone.utc).isoformat()}

    def rodar(self):
        env = dict(
            GITHUB_REPOSITORY=REPO,
            GITHUB_TOKEN="teste",
            GITHUB_RUN_ID="11",
            FABRICA_VPS="ligada",
            RESERVA_PAT="teste",
            ACAO="agenda",
            LIGADA="true",
            PR="12",
            HEAD_SHA=HEAD,
        )
        with (
            mock.patch.object(Cliente, "pedir", lambda *args: self.pedir(*args)),
            mock.patch.object(Cliente, "todas", lambda _, rota: self.github.todas(rota)),
            mock.patch.object(passo, "exigir", self.github.gh),
        ):
            passo.main(env)

    def test_agenda_nao_mescla_a_ponta_que_a_vps_reservou(self):
        self.reservas[VARIAVEL] = "vps:em-andamento"
        self.rodar()
        self.assertNotIn(FUSAO, self.github.efeitos)
        self.assertEqual({VARIAVEL: "vps:em-andamento"}, self.reservas)
        self.reservas.clear()
        self.rodar()
        self.assertIn(FUSAO, self.github.efeitos)
        self.assertEqual({}, self.reservas)


if __name__ == "__main__":
    unittest.main()
