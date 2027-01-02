import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from scripts.fabrica import destravar, entrega, estado, etiqueta_repetida, reserva_pr
from scripts.fabrica.test_aviso_atrasado import FIX, REVIEW, Reserva
from scripts.fabrica.test_passo import HEAD, REPO, VELHO

CONSERTADO = "d" * 40


class PedidoRepetido(Reserva):
    def setUp(self):
        super().setUp()
        self.executar()
        self.api.efeitos.clear()
        self.env.update(IDENTIDADE="77", PONTA=HEAD, FAILED="false")

    def repetir(self, nome):
        self.pr["labels"].append(dict(name=nome))

    def marcas(self):
        return [marca["name"] for marca in self.pr["labels"]]

    def test_1585_o_parecer_e_publicado_e_sobra_uma_etiqueta(self):
        self.repetir(REVIEW)
        reserva_pr.main(self.env, ["vigiar"])
        self.assertEqual([estado.ATIVA], self.marcas())
        self.pr["head"]["sha"] = CONSERTADO
        self.env["PONTA"] = CONSERTADO
        self.repetir(REVIEW)
        reserva_pr.main(self.env, ["vigiar"])
        self.assertEqual([estado.ATIVA], self.marcas())
        with patch.object(entrega, "tentar_revincular"):
            reserva_pr.main(self.env, ["vigiar", "fim"])
        self.assertEqual([], self.marcas())

    def test_commit_novo_continua_recusando_a_publicacao(self):
        self.repetir(REVIEW)
        self.pr["head"]["sha"] = VELHO
        with self.assertRaisesRegex(SystemExit, "head mudou"):
            reserva_pr.main(self.env, ["vigiar"])
        self.assertEqual([estado.ATIVA, REVIEW], self.marcas())
        self.assertEqual([], self.api.efeitos)

    def test_pedido_de_outra_etapa_nao_e_engolido(self):
        for extras in ((FIX,), (REVIEW, FIX)):
            with self.subTest(extras=extras):
                self.pr["labels"] = [dict(name=estado.ATIVA)]
                for nome in extras:
                    self.repetir(nome)
                with self.assertRaisesRegex(SystemExit, "outra reserva"):
                    reserva_pr.main(self.env, ["vigiar"])
                self.assertEqual([estado.ATIVA, *extras], self.marcas())
                self.assertEqual([], self.api.efeitos)

    def test_so_a_repetida_sai_das_etiquetas_devolvidas(self):
        self.repetir("wayfinder:task")
        self.repetir(REVIEW)
        pr = reserva_pr.vigiar(self.api, self.evento, "77", HEAD)
        self.assertEqual([estado.ATIVA, "wayfinder:task"], [marca["name"] for marca in pr["labels"]])

    def test_reserva_que_mudou_nao_retira_a_etiqueta(self):
        self.repetir(REVIEW)
        self.eventos[-1]["id"] = 78
        with self.assertRaises(SystemExit):
            reserva_pr.main(self.env, ["vigiar"])
        self.assertEqual([estado.ATIVA, REVIEW], self.marcas())


class Api:
    repositorio = REPO

    def __init__(self, marcas):
        self.marcas, self.escritas = list(marcas), []
        self.execucoes, self.atualizacoes = [], []
        casa = {"full_name": REPO, "default_branch": "main"}
        self.pr = dict(number=7, state="open", draft=False, created_at="2026-12-01T00:00:00Z")
        self.pr |= dict(head=dict(sha=HEAD, ref="ramo", repo=casa), base=dict(ref="main", repo=casa))
        self.pr |= dict(user=dict(id=1, login="a"))

    def item(self):
        return dict(number=7, state="open", pull_request={}, labels=[{"name": m} for m in self.marcas])

    def pedir(self, metodo, rota, corpo=None):
        if metodo == "POST":
            self.escritas.append((metodo, corpo["labels"][0]))
            self.marcas += corpo["labels"]
        elif metodo == "DELETE":
            nome = rota.rpartition("/")[2]
            self.escritas.append((metodo, nome))
            self.marcas.remove(nome)
        elif rota == "pulls/7":
            return self.pr
        elif rota == "issues/7":
            return self.item()
        elif rota.startswith("actions/workflows/agent-update-branch.yml"):
            return {"workflow_runs": self.atualizacoes}
        else:
            return {"workflow_runs": self.execucoes if "branch=ramo" in rota else []}
        return None


class Presas(unittest.TestCase):
    def acertar(self, api):
        contexto = destravar.Contexto(api, api, {}, datetime(2027, 1, 2, tzinfo=UTC))
        etiqueta_repetida.acertar(contexto, api.item())

    def test_par_sem_execucao_viva_vira_um_pedido_novo(self):
        for pedido in (REVIEW, FIX):
            with self.subTest(pedido):
                api = Api([pedido, estado.ATIVA])
                api.execucoes = [dict(id=1, status="completed")]
                self.acertar(api)
                self.assertEqual([pedido], api.marcas)
                self.assertEqual(("POST", pedido), api.escritas[-1])

    def test_execucao_viva_segue_sozinha(self):
        for campo, situacao in (("execucoes", "in_progress"), ("atualizacoes", "action_required")):
            with self.subTest(campo):
                api = Api([REVIEW, estado.ATIVA])
                setattr(api, campo, [dict(id=1, status=situacao)])
                self.acertar(api)
                self.assertEqual([], api.escritas)

    def test_execucao_viva_da_outra_etapa_tambem_segura_o_par(self):
        for pedido, fluxo in ((FIX, "agent-review.yml"), (REVIEW, "agent-implement-pr.yml")):
            with self.subTest(pedido):
                api = Api([pedido, estado.ATIVA])
                pedir, viva = api.pedir, {"workflow_runs": [dict(id=1, status="in_progress")]}
                rota_viva = f"actions/workflows/{fluxo}/runs?branch=ramo"
                api.pedir = lambda metodo, rota, corpo=None, pedir=pedir, viva=viva, rota_viva=rota_viva: (
                    viva if rota.startswith(rota_viva) else pedir(metodo, rota, corpo)
                )
                self.acertar(api)
                self.assertEqual([], api.escritas)

    def test_o_que_nao_e_par_repetido_fica_como_esta(self):
        for marcas in (
            [estado.ATIVA],
            [REVIEW, FIX],
            [REVIEW],
            [estado.ATIVA, REVIEW, estado.BLOQUEIO],
            [estado.ATIVA, estado.BLOQUEIO],
            [estado.ATIVA, REVIEW, FIX],
            [estado.ATIVA, REVIEW, "agent:chief"],
        ):
            with self.subTest(marcas=marcas):
                api = Api(marcas)
                self.acertar(api)
                self.assertEqual([], api.escritas)

    def test_etiqueta_que_muda_durante_a_conferencia_nao_e_mexida(self):
        for depois in ([REVIEW, estado.ATIVA, "outra"], [REVIEW]):
            with self.subTest(depois=depois):
                api = Api([REVIEW, estado.ATIVA])
                item = api.item()
                api.marcas = depois
                etiqueta_repetida.acertar(destravar.Contexto(api, api, {}, None), item)
                self.assertEqual([], api.escritas)

    def test_rascunho_e_issue_ficam_como_estao(self):
        api = Api([REVIEW, estado.ATIVA])
        api.pr["draft"] = True
        self.acertar(api)
        item = api.item()
        del item["pull_request"]
        etiqueta_repetida.acertar(destravar.Contexto(api, api, {}, None), item)
        self.assertEqual([], api.escritas)

    def test_a_varredura_acerta_o_par(self):
        api = Api([REVIEW, estado.ATIVA])
        lista = [api.item()]
        pedir = api.pedir
        api.pedir = lambda metodo, rota, corpo=None: (
            (lista if "in-progress" in rota else []) if rota.startswith("issues?") else pedir(metodo, rota, corpo)
        )
        with patch.object(destravar, "tratar"):
            destravar.varrer(destravar.Contexto(api, api, {}, None))
        self.assertEqual([REVIEW], api.marcas)


if __name__ == "__main__":
    unittest.main()
