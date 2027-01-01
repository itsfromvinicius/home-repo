import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import fila

PESSOA = {"id": 1}
FORA = {"id": 2}


def evento(marca, hora="01", acao="labeled", pessoa=PESSOA):
    return {"event": acao, "label": {"name": marca}, "created_at": hora, "actor": pessoa}


def pedido(numero, marca=fila.ESPERA, chegada="01"):
    return fila.Pedido(numero, chegada, frozenset({marca}))


def issue(*marcas):
    return {"state": "open", "labels": [{"name": marca} for marca in marcas], "user": PESSOA}


def vagas(ativas, pendentes):
    return fila.capacidade(fila.sobras(ativas, pendentes), lambda lugares: lugares)[0]


class Capacidade(unittest.TestCase):
    def test_rascunhos_sem_trabalho_deixam_todas_as_vagas(self):
        prs = [dict(issue(), draft=True) for _ in range(13)]
        self.assertEqual(5, vagas(0, fila.pendentes(prs)))

    def test_cinco_implementacoes_no_maximo(self):
        self.assertEqual(1, vagas(4, 0))
        self.assertEqual(0, vagas(5, 0))
        self.assertEqual(0, vagas(7, 0))

    def test_pr_em_revisao_ou_conserto_so_conta_no_limite_de_prs(self):
        prs = [issue("agent:review"), issue("agent:implement")]
        self.assertEqual(5, vagas(0, fila.pendentes(prs)))
        self.assertEqual(2, vagas(3, fila.pendentes(prs)))

    def test_dez_prs_com_trabalho_fecham_a_fila(self):
        prs = [issue(fila.IMPLEMENTAR) for _ in range(9)]
        self.assertEqual(1, vagas(0, fila.pendentes(prs)))
        self.assertEqual(0, vagas(1, fila.pendentes(prs)))
        prs.append(issue(fila.ATIVA))
        self.assertEqual(0, vagas(0, fila.pendentes(prs)))

    def test_paradas_e_espera_de_ci_nao_reservam_lugar(self):
        prs = [issue("agent:blocked"), issue("needs-a-human"), issue()] * 3
        self.assertEqual(5, vagas(0, fila.pendentes(prs)))

    def test_exploracao_nao_e_implementacao(self):
        self.assertFalse(fila.implementacao_ativa([evento("agent:explore"), evento(fila.ATIVA)]))
        self.assertTrue(fila.implementacao_ativa([evento(fila.IMPLEMENTAR), evento(fila.ATIVA)]))
        self.assertTrue(fila.implementacao_ativa([]))


class LimiteQueFecha(unittest.TestCase):
    quantos = 10

    def promover(self, prs, implementacoes, usadas=0, revisao="ligada"):
        ambiente = {"FILA_PAT": "x", "BASE_REF": "main", "FABRICA_TETO": "20", "FABRICA_REVISAO": revisao}
        fila_atual = [pedido(numero) for numero in range(1, self.quantos + 1)]
        with (
            mock.patch.object(fila, "Cliente"),
            mock.patch.object(fila, "issues_com", return_value=dict.fromkeys(range(100, 100 + implementacoes))),
            mock.patch.object(fila, "ocupa_vaga", return_value=True),
            mock.patch.object(fila, "prs_abertas", return_value=prs),
            mock.patch.object(fila, "pedidos", return_value=fila_atual),
            mock.patch.object(fila.achado, "descartar", return_value=fila_atual),
            mock.patch.object(fila, "livres", return_value=set()),
            mock.patch.object(fila, "reconciliar"),
            mock.patch.object(fila.entrada, "execucoes_de_hoje", return_value=usadas) as contar,
            mock.patch("builtins.print") as escrever,
        ):
            fila.main(ambiente, "promover")
        self.contar = contar
        return escrever.call_args.args[0]

    def test_limite_estourado_nunca_vira_vaga_negativa(self):
        self.assertIn(" 0 vagas", self.promover([], 7))
        self.assertIn("fechada pelo limite de 5 implementações.", self.promover([], 7, usadas=25))
        self.contar.assert_not_called()
        self.assertIn(" 0 vagas", self.promover([], 0, usadas=25))

    def test_com_uma_vaga_a_fila_nao_se_diz_fechada(self):
        linha = self.promover([], 4)
        self.assertIn(" 1 vagas", linha)
        self.assertNotIn("fechada", linha)

    def test_fila_vazia_nao_conta_vaga_nem_limite(self):
        self.quantos = 0
        linha = self.promover([], 7)
        self.assertEqual("Fila: 0 pedidos, 0 implementações ativas, 0 vagas, 0 elegíveis.", linha)

    def test_a_conta_do_dia_pede_lugar_para_as_issues_e_para_as_prs(self):
        prs = [issue("agent:review"), issue(), issue("agent:review", fila.ATIVA)]
        self.assertIn(" 1 vagas", self.promover(prs, 0, usadas=18))
        self.assertEqual(6, self.contar.call_args.args[3])

    def test_o_caso_das_08h36_abre_quatro_vagas(self):
        linha = self.promover([issue("agent:review") for _ in range(4)], 1)
        self.assertIn("10 pedidos, 1 implementações ativas, 4 vagas", linha)
        self.assertNotIn("fechada", linha)

    def test_dez_prs_pendentes_fecham_a_fila(self):
        linha = self.promover([issue("agent:review") for _ in range(10)], 0)
        self.assertIn("0 vagas", linha)
        self.assertIn("fechada pelo limite de 10 PRs.", linha)

    def test_log_nomeia_o_limite_de_implementacoes_e_os_dois_juntos(self):
        self.assertIn("fechada pelo limite de 5 implementações.", self.promover([], 5))
        linha = self.promover([issue("agent:review") for _ in range(5)], 5)
        self.assertIn("fechada pelo limite de 5 implementações e limite de 10 PRs.", linha)

    def test_pedido_de_pr_a_espera_passa_antes_da_issue_nova_no_teto_do_dia(self):
        prs = [issue("agent:review"), issue(fila.IMPLEMENTAR)]
        self.assertIn("1 vagas", self.promover(prs, 0, usadas=17))
        linha = self.promover(prs, 0, usadas=18)
        self.assertIn("0 vagas", linha)
        self.assertIn("fechada pelo teto do dia.", linha)

    def test_pr_rodando_ou_parada_nao_reserva_o_teto(self):
        prs = [issue(fila.ATIVA), issue("agent:review", "agent:blocked"), issue("agent:review", "needs-a-human")]
        self.assertIn("2 vagas", self.promover(prs, 0, usadas=18))

    def test_conserto_desligado_so_reserva_o_teto_para_a_revisao(self):
        self.assertIn(" 1 vagas", self.promover([issue("agent:review")], 0, usadas=18, revisao=""))
        self.assertIn(" 2 vagas", self.promover([issue(fila.IMPLEMENTAR)], 0, usadas=18, revisao=""))


class Pedidos(unittest.TestCase):
    def test_chegada_sobrevive_as_dois_sentidos_da_troca(self):
        eventos = [
            evento(fila.IMPLEMENTAR),
            evento(fila.ESPERA, "02"),
            evento(fila.IMPLEMENTAR, "02", "unlabeled"),
            evento(fila.IMPLEMENTAR, "03"),
            evento(fila.ESPERA, "03", "unlabeled"),
        ]
        self.assertEqual("01", fila.chegada(eventos, lambda _: True))
        eventos += [evento(fila.IMPLEMENTAR, "04", "unlabeled"), evento(fila.IMPLEMENTAR, "05")]
        self.assertEqual("05", fila.chegada(eventos, lambda _: True))

    def test_nao_promove_etiqueta_sem_autorizacao(self):
        self.assertIsNone(fila.chegada([evento(fila.ESPERA, pessoa=FORA)], lambda p: p == PESSOA))
        self.assertIsNone(fila.chegada([evento(fila.ESPERA), evento(fila.ESPERA, acao="unlabeled")], bool))

    def test_depende_da_issue_nativa_e_respeita_o_primeiro_livre(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {"title": "Avulsa"}
        cliente.todas.side_effect = lambda rota: [{"state": "open"}] if "/7/" in rota else [{"state": "closed"}]
        fila_atual = [pedido(7), pedido(9), pedido(8)]
        self.assertEqual(set(), fila.livres(cliente, fila_atual, 0))
        self.assertEqual({9}, fila.livres(cliente, fila_atual, 1))
        cliente.todas.return_value = []
        cliente.todas.side_effect = None
        self.assertEqual({7}, fila.livres(cliente, fila_atual, 1))

    def test_issue_em_espera_com_hora_volta_sozinha_sem_furar_as_vagas(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {"title": "Avulsa"}
        marca = "<!-- fabrica:tentativa head= causa=passageira chave=cota travada=nao execucao=5:1 -->"
        for hora, esperado in (("2999-01-01T00:00:00+00:00", {9}), ("2000-01-01T00:00:00+00:00", {7})):
            corpo = f"{marca}\n<!-- fabrica:volta {hora} -->"
            recibos = [dict(body=corpo, user={"login": "github-actions[bot]"})]
            cliente.todas.side_effect = lambda rota, r=recibos: r if "7/comments" in rota else []
            with self.subTest(hora):
                self.assertEqual(esperado, fila.livres(cliente, [pedido(7), pedido(9)], 1))
                self.assertEqual(set(), fila.livres(cliente, [pedido(7), pedido(9)], 0))

    def test_issue_a_espera_do_diagnostico_nao_ocupa_vaga(self):
        marca = "<!-- fabrica:tentativa head= causa={} chave=x travada={} execucao=5:1 -->"
        trabalho = dict(event="labeled", label={"name": fila.ATIVA}, created_at="2027-01-01T00:00:00Z")
        depois = trabalho | {"created_at": "2027-01-01T02:00:00Z"}
        casos = (
            ("agente%20terminou%20sem%20commit", [trabalho], False),
            ("agente%20terminou%20sem%20commit", [trabalho, depois], True),
            ("agente%20terminou%20sem%20commit", [trabalho, depois | {"label": {"name": "outra"}}], False),
            ("agente%20terminou%20sem%20commit", [trabalho, depois | {"event": "unlabeled"}], False),
            ("passageira", [trabalho], True),
            ("passageira travada", [trabalho], False),
            ("desconhecida travada", [trabalho], False),
            ("desconhecida travada", [trabalho, depois], True),
            (None, [trabalho], True),
            (None, [trabalho | {"label": {"name": "agent:explore"}}, trabalho], False),
        )
        for causa, eventos, ocupa in casos:
            recibos = []
            if causa:
                corpo = marca.format(causa.removesuffix(" travada"), "sim" if causa.endswith(" travada") else "nao")
                recibos = [dict(body=corpo, user={"login": "github-actions[bot]"}, created_at="2027-01-01T01:00:00Z")]
            cliente = mock.Mock()
            cliente.todas.side_effect = lambda rota, e=eventos, r=recibos: e if rota.endswith("events") else r
            with self.subTest(causa=causa, eventos=len(eventos)):
                self.assertEqual(ocupa, fila.ocupa_vaga(cliente, 7))

    def test_ordena_pela_chegada_e_exclui_ativas_e_autor_sem_escrita(self):
        cliente = mock.Mock()
        cliente.todas.side_effect = lambda rota: [evento(fila.ESPERA, "02" if "/1/" in rota else "01")]
        dados = {
            1: issue(fila.ESPERA),
            9: issue(fila.ESPERA),
            10: issue(fila.ESPERA),
            11: {**issue(fila.ESPERA), "user": FORA},
        }
        with (
            mock.patch.object(fila, "issues_com", side_effect=[dados, {}]),
            mock.patch.object(fila, "pode_pedir") as pode,
        ):
            pode.return_value = lambda pessoa: pessoa == PESSOA
            self.assertEqual([9, 1], [p.numero for p in fila.pedidos(cliente, [], {10})])


class Transicoes(unittest.TestCase):
    def setUp(self):
        self.cliente, self.escrita = mock.Mock(), mock.Mock()
        self.enterContext(mock.patch.object(fila, "em_admissao", return_value=set()))
        self.criar = mock.patch.object(fila, "criar_etiqueta")
        self.criar.start()
        self.addCleanup(self.criar.stop)

    def mudar(self, antes, livres, numero=None, horario=False):
        self.cliente.pedir.return_value = issue(*antes.etiquetas)
        self.cliente.todas.return_value = []
        if numero is not None:
            return fila.admitir(self.cliente, self.escrita, antes, numero in livres)
        return fila.reconciliar(self.cliente, self.escrita, fila.Fila([antes], livres), horario)

    def test_sem_vaga_muda_rotulo_sem_liberar_o_agente(self):
        self.assertFalse(self.mudar(pedido(7, fila.IMPLEMENTAR), set(), numero=7))
        self.assertEqual(
            self.escrita.pedir.call_args_list,
            [
                mock.call("POST", "issues/7/labels", {"labels": [fila.ESPERA]}),
                mock.call("DELETE", f"issues/7/labels/{fila.IMPLEMENTAR}"),
            ],
        )

    def test_quando_libera_a_vaga_a_escrita_dispara_o_evento(self):
        self.assertFalse(self.mudar(pedido(7), {7}))
        self.assertEqual(
            self.escrita.pedir.call_args_list,
            [
                mock.call("POST", "issues/7/labels", {"labels": [fila.IMPLEMENTAR]}),
                mock.call("DELETE", f"issues/7/labels/{fila.ESPERA}"),
            ],
        )

    def test_volta_por_horario_reemite_o_evento_perdido(self):
        self.assertFalse(self.mudar(pedido(7, fila.IMPLEMENTAR), {7}))
        self.escrita.pedir.assert_not_called()
        with mock.patch.object(fila.entrada, "duplicada", return_value=None):
            self.assertFalse(self.mudar(pedido(7, fila.IMPLEMENTAR), {7}, horario=True))
        self.escrita.pedir.assert_any_call("DELETE", f"issues/7/labels/{fila.IMPLEMENTAR}")
        self.escrita.pedir.assert_any_call("POST", "issues/7/labels", {"labels": [fila.IMPLEMENTAR]})

    def test_so_o_evento_com_a_etiqueta_atual_libera_o_agente(self):
        self.assertFalse(self.mudar(pedido(7), {7}, numero=7))
        self.assertTrue(self.mudar(pedido(7, fila.IMPLEMENTAR), {7}, numero=7))
        self.escrita.pedir.assert_not_called()

    def test_nao_recria_pedido_que_a_pessoa_removeu(self):
        self.cliente.pedir.return_value = issue()
        fila.reconciliar(self.cliente, self.escrita, fila.Fila([pedido(7)], {7}), True)
        self.escrita.pedir.assert_not_called()


class EntradaDaFila(unittest.TestCase):
    def setUp(self):
        self.hoje = self.enterContext(mock.patch.object(fila.entrada, "execucoes_de_hoje", return_value=0))

    def test_issue_etiquetada_direto_nao_toma_a_ultima_execucao_da_pr(self):
        revisao = [issue("agent:review")]
        for usadas, prs, admite in ((18, revisao, True), (19, revisao, False), (19, [], True), (20, [], False)):
            with self.subTest(usadas=usadas, prs=len(prs)):
                self.hoje.return_value = usadas
                self.assertEqual(admite, self.admitir_com([prs], [{}], FABRICA_TETO="20"))

    def admitir_com(self, prs, ativas, **chaves):
        leitura, escrita = mock.Mock(), mock.Mock()
        leitura.pedir.return_value = issue(fila.IMPLEMENTAR)
        leitura.todas.return_value = []
        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.object(fila, "Cliente", side_effect=[leitura, escrita]),
            mock.patch.object(fila, "prs_abertas", side_effect=prs),
            mock.patch.object(fila, "issues_com", side_effect=ativas),
            mock.patch.object(fila, "pedidos", return_value=[pedido(7, fila.IMPLEMENTAR)]),
        ):
            saida = Path(pasta) / "outputs"
            env = {"ISSUE_NUMBER": "7", "BASE_REF": "main", "FILA_PAT": "escrita", "GITHUB_OUTPUT": str(saida)}
            fila.main({**env, **chaves}, "admitir")
            return saida.exists()

    def test_publicar_entre_as_leituras_nao_perde_a_reserva(self):
        publicadas, reservas = [issue(fila.IMPLEMENTAR) for _ in range(9)], {90: issue(fila.ATIVA)}

        def publicar_depois_de_ler(vista):
            if reservas:
                publicadas.append(issue(fila.IMPLEMENTAR))
                reservas.clear()
            return vista

        def prs(*_):
            return publicar_depois_de_ler(publicadas.copy())

        def ativas(*_):
            return publicar_depois_de_ler(reservas.copy())

        self.assertFalse(self.admitir_com(prs, ativas))

    def test_prs_em_conserto_so_seguram_a_admissao_no_limite_de_dez(self):
        def ativas(*_):
            return {}

        for quantas, admite in ((5, True), (9, True), (10, False)):
            with self.subTest(quantas=quantas):

                def prs(*_, total=quantas):
                    return [dict(issue(fila.IMPLEMENTAR), draft=True) for _ in range(total)]

                self.assertEqual(admite, self.admitir_com(prs, ativas, FABRICA_REVISAO="ligada"))

    def test_sinaliza_vaga_so_com_pedido_e_dependencias_livres(self):
        leitura, escrita = mock.Mock(), mock.Mock()
        leitura.pedir.return_value = issue(fila.IMPLEMENTAR)
        leitura.todas.return_value = []
        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.object(fila, "Cliente", side_effect=[leitura, escrita, leitura, escrita]) as clientes,
            mock.patch.object(fila, "prs_abertas", return_value=[]),
            mock.patch.object(fila, "issues_com", return_value={}),
            mock.patch.object(fila, "pedidos", return_value=[pedido(7, fila.IMPLEMENTAR)]),
        ):
            saida = Path(pasta) / "outputs"
            env = {"ISSUE_NUMBER": "7", "BASE_REF": "main", "FILA_PAT": "escrita", "GITHUB_OUTPUT": str(saida)}
            fila.main(env, "admitir")
            self.assertEqual("liberado=sim\n", saida.read_text())
            self.assertEqual(mock.call({**env, "GITHUB_TOKEN": "escrita"}), clientes.call_args_list[1])
            saida.unlink()
            leitura.todas.return_value = [{"state": "open"}]
            fila.main(env, "admitir")
            self.assertFalse(saida.exists())
            escrita.pedir.assert_any_call("POST", "issues/7/labels", {"labels": [fila.ESPERA]})


if __name__ == "__main__":
    unittest.main()
