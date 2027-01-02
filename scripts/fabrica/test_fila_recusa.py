import contextlib
import io
import unittest
from unittest import mock

from scripts.fabrica import divisao, fila
from scripts.fabrica.test_divisao import DONO, PAI, GitHub


def pedido(numero, corpo="", *marcas):
    return fila.Pedido(numero, "01", frozenset(marcas or (fila.ESPERA,)), corpo)


def rodar(cliente, escrita, pedidos, lugares=5):
    with contextlib.redirect_stdout(io.StringIO()) as log:
        livres = fila.livres(cliente, pedidos, lugares, escrita)
    return livres, log.getvalue()


class Solta(unittest.TestCase):
    def setUp(self):
        self.issue = {"title": "#1600 · 2: Avisar o dono"}
        self.bloqueios, self.comentarios = [], []
        self.cliente, self.escrita = mock.Mock(repositorio="dono/repo"), mock.Mock()
        self.cliente.pedir.side_effect = lambda *_: self.issue
        self.cliente.todas.side_effect = lambda rota: self.comentarios if rota.endswith("/comments") else self.bloqueios
        self.escrita.pedir.side_effect = lambda _m, _r, dados: self.comentarios.append(dados)

    def recusado(self):
        livres, log = rodar(self.cliente, self.escrita, [pedido(1652)])
        self.assertEqual(set(), livres)
        self.assertIn("#1652", log)
        rodar(self.cliente, self.escrita, [pedido(1652)])
        self.escrita.pedir.assert_called_once()
        metodo, rota, dados = self.escrita.pedir.call_args.args
        self.assertEqual(("POST", "issues/1652/comments"), (metodo, rota))
        self.assertIn("O que fazer:", dados["body"])
        self.assertIn("<!-- factory:status -->", dados["body"])
        return dados["body"], log

    def test_titulo_reservado_sem_registro_ganha_um_aviso_so(self):
        corpo, log = self.recusado()
        self.assertIn("título", corpo)
        self.assertIn("Troque o título", corpo)
        self.assertIn("título", log)

    def test_vinculo_fora_do_repositorio_ganha_um_aviso(self):
        self.issue = {"title": "Avulsa", "parent_issue_url": "https://api.github.com/repos/outro/repo/issues/2"}
        self.assertIn("vínculo", self.recusado()[0])

    def test_filha_sem_marca_de_spec_dividida_ganha_um_aviso(self):
        self.issue = {"title": "Avulsa", "parent_issue_url": "https://api.github.com/repos/dono/repo/issues/2"}
        self.comentarios.append({"body": divisao.PLANO + "x -->"})
        self.assertIn("#2", self.recusado()[0])

    def test_dependencia_aberta_so_vai_para_o_log(self):
        self.issue = {"title": "Avulsa"}
        self.bloqueios = [{"state": "open", "number": 9}]
        livres, log = rodar(self.cliente, self.escrita, [pedido(7)])
        self.assertEqual(set(), livres)
        self.assertIn("#7 não ficou elegível: espera a dependência #9", log)
        self.escrita.pedir.assert_not_called()

    def test_pr_aberta_registrada_no_pedido_segura_so_ele(self):
        aberta = {"state": "open", "merged": False, "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        self.cliente.pedir.side_effect = lambda _, rota: aberta if rota == "pulls/5" else {"title": "Avulsa"}
        livres, log = rodar(self.cliente, self.escrita, [pedido(7, "Depende da PR: #5"), pedido(8, "Sem espera.")])
        self.assertEqual({8}, livres)
        self.assertIn("#7 não ficou elegível: espera a PR #5", log)
        self.escrita.pedir.assert_not_called()

    def test_sem_vaga_e_parado_so_vao_para_o_log(self):
        self.issue = {"title": "Avulsa"}
        parado = pedido(8, "", fila.ESPERA, "agent:blocked")
        livres, log = rodar(self.cliente, self.escrita, [pedido(7), pedido(9), parado], 1)
        self.assertEqual({7}, livres)
        self.assertNotIn("#7", log)
        self.assertIn("#9 não ficou elegível: sem vaga", log)
        self.assertIn("#8 não ficou elegível: parado por agent:blocked", log)
        self.escrita.pedir.assert_not_called()


class Tarefa(unittest.TestCase):
    def setUp(self):
        self.gh = GitHub()
        self.gh.confirmar()
        self.gh.dividir()
        self.gh.recursos[PAI]["labels"] = []
        self.escrita = mock.Mock()

    def tentar(self, numero=3):
        item = self.gh.recursos[f"issues/{numero}"]
        return rodar(self.gh, self.escrita, [pedido(numero, item["body"])])

    def aviso(self):
        return self.escrita.pedir.call_args.args[2]["body"]

    def test_tarefa_integra_entra_sem_aviso(self):
        self.assertEqual({3}, self.tentar()[0])
        self.escrita.pedir.assert_not_called()

    def test_spec_mudada_avisa_que_o_plano_mudou(self):
        self.gh.recursos[PAI]["body"] += "!"
        self.assertEqual(set(), self.tentar()[0])
        self.assertIn("a spec #2 mudou depois da divisão", self.aviso())
        self.assertIn("divida uma spec nova", self.aviso())
        self.assertNotIn("Devolva", self.aviso())

    def test_texto_restaurado_nao_pede_confirmacao_que_nao_resolve(self):
        self.gh.recursos["edicao"]["lastEditedAt"] = "2026-06-01T00:00:00Z"
        self.assertEqual(set(), self.tentar()[0])
        self.assertIn("perdeu a confirmação", self.aviso())
        self.assertIn("divida uma spec nova", self.aviso())
        self.assertNotIn("reaplique a etiqueta", self.aviso())

    def test_registro_alterado_avisa_com_o_motivo(self):
        self.gh.recursos[PAI + "/sub_issues"].pop()
        self.assertEqual(set(), self.tentar()[0])
        self.assertIn("A lista de filhas não corresponde ao plano", self.aviso())
        self.assertIn("Confira a spec #2,", self.aviso())

    def test_numero_que_a_spec_nao_registra_avisa_vinculo_invalido(self):
        corpo = self.gh.recursos["issues/3"]["body"]
        self.gh.recursos["issues/9/dependencies/blocked_by"] = []
        self.assertEqual(set(), rodar(self.gh, self.escrita, [pedido(9, corpo)])[0])
        self.assertIn("a spec #2 não registra esta tarefa", self.aviso())

    def test_dependencia_aberta_da_tarefa_e_espera(self):
        self.gh.recursos["issues/4/timeline"] = self.gh.recursos["issues/3/timeline"] = []
        recusa = divisao.impedimento(self.gh, self.gh.recursos["issues/4"]["body"], 4)
        self.assertEqual("", recusa.saida)

    def test_dependencia_fechada_sem_entrega_avisa(self):
        self.gh.recursos["issues/3"].update(state="closed", state_reason="not_planned")
        self.gh.recursos["issues/4/timeline"] = self.gh.recursos["issues/3/timeline"] = []
        self.assertEqual(set(), self.tentar(4)[0])
        self.assertIn("#3 fechou sem entrega", self.aviso())

    def sem_fim(self, etiqueta):
        comentarios = self.gh.recursos[PAI + "/comments"]
        comentarios[:] = [c for c in comentarios if not c["body"].startswith(divisao.FIM)]
        self.gh.recursos[PAI]["labels"] = [{"name": etiqueta}]
        return self.tentar()[1]

    def test_divisao_em_andamento_so_vai_para_o_log(self):
        self.assertIn("da spec #2 ainda não terminou", self.sem_fim(divisao.ETIQUETA))
        self.escrita.pedir.assert_not_called()

    def test_divisao_parada_ganha_aviso_mesmo_com_outra_etiqueta_na_spec(self):
        for etiqueta in ("a", "z"):
            with self.subTest(etiqueta):
                self.escrita.reset_mock()
                self.sem_fim(etiqueta)
                self.assertIn("O registro final mudou", self.aviso())


class Candidatos(unittest.TestCase):
    def test_um_pedido_de_fora_nao_esconde_os_seguintes(self):
        cliente = mock.Mock()
        cliente.todas.return_value = [
            {"event": "labeled", "label": {"name": fila.ESPERA}, "created_at": "01", "actor": DONO}
        ]
        itens = {n: {"labels": [{"name": fila.ESPERA}], "user": DONO} for n in (1, 2)}
        with (
            mock.patch.object(fila, "issues_com", side_effect=[itens, {}]),
            mock.patch.object(fila, "pode_pedir", return_value=bool),
            contextlib.redirect_stdout(io.StringIO()) as log,
        ):
            self.assertEqual([2], [p.numero for p in fila.pedidos(cliente, [], {1})])
        self.assertIn("#1 não ficou elegível: já está em implementação", log.getvalue())


if __name__ == "__main__":
    unittest.main()
