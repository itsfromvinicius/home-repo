import unittest
from unittest import mock

from scripts.fabrica import entrada, laco, paradas, passo, rigor, travas
from scripts.fabrica import test_rigor as base
from scripts.fabrica.test_passo import ACHADO, HEAD, SEM_PROVA, VELHO
from scripts.freios.github_api import corpos_em_ordem


def assinada(nome, numero=2, **como):
    dados = base.oficial(numero, **como)
    return dict(dados, body=dados["body"].replace(f"agent-review (execução {numero})", nome))


def alvo_de(api):
    return paradas.Alvo(api, 12, HEAD, passo.exigir)


ANTIGA_COM_ACHADO = base.oficial(1, head=VELHO, achado=ACHADO)
NAO_BASTAM = {
    "nenhuma": [],
    "limpa em head antigo": [base.oficial(1, head=VELHO)],
    "duas limpas em head antigo": [base.oficial(1, head=VELHO), base.oficial(2, head=VELHO)],
    "achado antigo e nenhuma no head": [ANTIGA_COM_ACHADO, base.oficial(2, head=VELHO)],
    "a mais recente não é do head": [base.oficial(1), base.oficial(2, head=VELHO)],
    "quem achou aprova o conserto": [ANTIGA_COM_ACHADO, base.oficial(1)],
    "o primeiro que achou volta depois do segundo": [
        ANTIGA_COM_ACHADO,
        base.oficial(2, head=VELHO, achado=ACHADO),
        base.oficial(1),
    ],
    "limpa e depois achado no mesmo head": [base.oficial(1), base.oficial(2, achado=ACHADO)],
    "limpa e depois achado do mesmo revisor": [base.oficial(1), base.oficial(1, achado=ACHADO)],
    "achado depois de dois limpos": [base.oficial(1), base.oficial(2), base.oficial(3, achado=ACHADO)],
    "chief": [assinada("chief")],
    "worker chief": [assinada("worker chief")],
    "implementador": [assinada("agent-implement")],
    "conserto do robô": [assinada("agent-implement-pr (execução 9)")],
    "quem abriu a PR": [assinada("dono")],
    "só o registro do sim": [base.com_sim()],
    "chief na segunda linha de revisor": [assinada("outro\nRevisor: chief")],
    "achado e o chief aprova": [ANTIGA_COM_ACHADO, assinada("chief")],
}
BASTAM = {
    "uma só": [base.oficial(1)],
    "duas no mesmo head": [base.oficial(1), base.oficial(2)],
    "limpa antiga e o mesmo revisor na ponta": [base.oficial(1, head=VELHO), base.oficial(1)],
    "achado, conserto e outro revisor": [ANTIGA_COM_ACHADO, base.oficial(2)],
    "o chief depois não apaga": [base.oficial(1), assinada("chief", 3)],
}


class Sequencia(base.Caminho):
    def test_o_laco_so_mescla_com_independente_limpa_na_ponta(self):
        for casos, mescla in ((NAO_BASTAM, False), (BASTAM, True)):
            for nome, revisoes in casos.items():
                with self.subTest(nome):
                    api = base.Protegida(base.DA_FABRICA)
                    api.revisoes = [*revisoes, base.com_sim()]
                    self.assertEqual(mescla, base.ARMA in self.rodar(api))

    def test_conta_da_sequencia(self):
        for casos, falta in ((NAO_BASTAM, True), (BASTAM, False)):
            for nome, revisoes in casos.items():
                with self.subTest(nome):
                    registros = corpos_em_ordem(revisoes)
                    conta = rigor.falta_independente(registros, [base.DA_FABRICA], HEAD, "dono")
                    self.assertEqual(falta, conta)

    def test_limpa_de_outro_head_nunca_conta(self):
        registros = corpos_em_ordem([base.oficial(1)])
        for ponta in ("0" * 40, "f" * 40):
            self.assertTrue(rigor.falta_independente(registros, [base.DA_FABRICA], ponta, "dono"))

    def test_admissao_aceita_uma_limpa_e_recusa_quem_achou(self):
        api = base.Protegida(base.DA_FABRICA)
        casos = (
            ([base.oficial(1)], True),
            (NAO_BASTAM["quem achou aprova o conserto"], False),
            (BASTAM["achado, conserto e outro revisor"], True),
        )
        for revisoes, limpa in casos:
            with self.subTest(revisoes=len(revisoes), limpa=limpa):
                fontes = {"issues": [], "pulls/12/reviews": revisoes, "pulls/12/files": api.arquivos}

                def paginas(rota, fontes=fontes):
                    return next(itens for parte, itens in fontes.items() if parte in rota)

                with (
                    mock.patch.object(entrada, "paginas", paginas),
                    mock.patch.object(entrada, "Cliente", lambda _: api),
                ):
                    self.assertIs(limpa, entrada.revisada("o/r", api.pr))


class CleanSemProva(unittest.TestCase):
    def revisada(self, arquivo, corpo):
        api = base.Protegida(arquivo)
        api.pr["body"] = corpo
        fontes = {"issues": [], "pulls/12/reviews": api.revisoes, "pulls/12/files": api.arquivos}

        def paginas(rota):
            return next(itens for parte, itens in fontes.items() if parte in rota)

        with (
            mock.patch.object(entrada, "paginas", paginas),
            mock.patch.object(entrada, "Cliente", lambda _: api),
            mock.patch.object(rigor, "ler_prova", return_value=None) as ler,
        ):
            return entrada.revisada("o/r", api.pr), ler.called

    def test_entrada_aceita_a_revisao_que_o_laco_pede_por_falta_de_prova(self):
        com_prova = base.Protegida("x").pr["body"]
        for arquivo, corpo, esperado in (
            ("scripts/freios/achados.py", SEM_PROVA, (False, True)),
            ("scripts/freios/achados.py", com_prova, (True, True)),
            (".github/Workflows/x.yml", SEM_PROVA, (True, False)),
            ("docs/x.md", SEM_PROVA, (True, False)),
        ):
            with self.subTest(arquivo=arquivo, esperado=esperado):
                self.assertEqual(esperado, self.revisada(arquivo, corpo))


class Parada(base.Caminho):
    def test_evento_da_etiqueta_nao_apaga_o_motivo(self):
        for acao in ("labeled", "agenda", "reavaliar-parada"):
            with self.subTest(acao):
                api = base.Protegida(base.COMUM)
                api.revisoes = [base.oficial(pessoa="dúvida")]
                self.rodar(api)
                api.pr["labels"] = [{"name": "agent:blocked"}]
                with mock.patch.object(paradas, "pr_lida", side_effect=lambda d, *_, **__: paradas.Pr(**d)):
                    passo.automatico(api, 12, acao, HEAD)
                self.assertIn("Exige pessoa: dúvida", api.comentarios[0]["body"])

    def test_falha_depois_do_motivo_vale_mais(self):
        api = base.Protegida(base.COMUM)
        api.revisoes = [base.oficial(pessoa="dúvida")]
        self.rodar(api)
        api.pr["labels"] = [{"name": "agent:blocked"}]
        passo.automatico(api, 12, "falha-parada", HEAD)
        self.assertIn("a execução falhou", api.comentarios[0]["body"])

    def depois_do_evento(self, api):
        api.pr["labels"] = [{"name": "agent:blocked"}]
        with mock.patch.object(paradas, "pr_lida", side_effect=lambda d, *_, **__: paradas.Pr(**d)):
            passo.automatico(api, 12, "labeled", HEAD)
        return api.comentarios[0]["body"]

    def test_check_que_avermelha_depois_aparece_junto_do_motivo(self):
        api = base.Protegida(base.COMUM)
        api.revisoes = [base.oficial(pessoa="dúvida")]
        self.rodar(api)
        verde = self.depois_do_evento(api)
        self.assertNotIn("Check vermelho", verde)
        freios = next(um for um in api.checks if um["name"] == "Freios")
        freios["conclusion"] = "failure"
        for _ in range(2):
            vermelho = self.depois_do_evento(api)
            self.assertIn("Exige pessoa: dúvida", vermelho)
            self.assertEqual(1, vermelho.count("- Check vermelho agora: Freios"))
            self.assertIn("fabrica:motivo", vermelho)
        freios["conclusion"] = "success"
        self.assertEqual(verde, self.depois_do_evento(api))

    def test_achado_da_fabrica_so_pede_revisao_que_o_teto_aceita(self):
        for rodadas, acao in ((["success"], "peça agent:review"), (["success", "success"], "leve ao dono")):
            with self.subTest(rodadas=len(rodadas)):
                api = base.Protegida(base.DA_FABRICA)
                api.revisoes = [base.oficial(achado=ACHADO.replace("scripts/x.py", ".github/workflows/x.yml"))]
                api.execucoes["agent-review.yml"] = rodadas
                marca = f"<!-- factory:reviewed {HEAD} -->"
                api.comentarios = [dict(id=0, body=marca, user={"login": "dono"}, author_association="OWNER")]
                self.rodar(api)
                self.assertIn(acao, self.parada(api))

    def test_teto_e_veredito_invalido_tambem_guardam_o_motivo(self):
        for pedido, teto, motivo in (
            ("agent:blocked", None, "não vale como achado"),
            ("agent:implement", "teto de teste", "teto de teste"),
        ):
            with self.subTest(pedido):
                api = base.Protegida(base.COMUM)
                with mock.patch.object(entrada, "teto_da_pr", return_value=teto):
                    passo.encaminhar(api, api.pr, alvo_de(api), passo.Decisao(pedido, {}, "avaliar", False))
                self.assertIn(motivo, self.depois_do_evento(api))

    def test_parada_comum_nao_grava_o_motivo(self):
        api = base.Protegida(base.COMUM)
        paradas.parar(alvo_de(api), "motivo passageiro")
        self.assertNotIn("fabrica:motivo", api.comentarios[0]["body"])

    def test_marca_de_falha_so_acompanha_o_bloqueio(self):
        api = base.Protegida(base.COMUM)
        paradas.parar(alvo_de(api), "pergunta", paradas.PESSOA)
        self.assertNotIn("fabrica:falha", api.comentarios[0]["body"])
        paradas.parar(alvo_de(api), "caiu")
        self.assertIn("fabrica:falha", api.comentarios[0]["body"])
        paradas.parar(alvo_de(api), "pergunta", paradas.PESSOA)
        self.assertNotIn("fabrica:falha", api.comentarios[0]["body"])

    def test_aviso_de_outra_acao_nao_vira_bloqueio(self):
        api = base.Protegida(base.DA_FABRICA)
        aviso = paradas.Aviso("outro assunto", "chief", "Zele pelo registro.")
        dados = {"registros": corpos_em_ordem([base.oficial()]), "head": HEAD, "arquivos": [base.DA_FABRICA]}
        self.assertEqual((aviso, False), travas.travar(api, api.pr, dados, aviso))

    def test_lista_de_checks_incompleta_nao_vale(self):
        for total, lidos in ((0, 1), (1, 1), (2, 0)):
            with self.subTest(total=total):
                api = mock.Mock()
                api.pedir.return_value = {"total_count": total, "check_runs": ["um"]}
                self.assertEqual(["um"] * lidos, laco.checks(api, HEAD))

    def test_veto_desarma_uma_vez(self):
        api = base.Protegida(base.COMUM)
        api.pr["auto_merge"] = {"merge_method": "merge"}
        api.revisoes.append(dict(base.oficial(), body=f"Correção do registro {HEAD}"))
        self.assertEqual(1, sum("--disable-auto" in args for args in self.rodar(api)))

    def test_fluxo_alterado_so_espera_o_sim_na_mescla(self):
        for revisoes, mescla in (([base.oficial()], False), ([base.oficial(), base.com_sim()], True)):
            with self.subTest(mescla=mescla):
                api = base.Protegida(base.FLUXO)
                api.revisoes = revisoes
                chamadas = self.rodar(api)
                self.assertEqual(mescla, base.ARMA in chamadas)
                if not mescla:
                    self.assertIn("falta o sim do dono", self.parada(api))
                    self.assertIn("checks", self.parada(api))

    def test_link_com_revisao_limpa_nao_mescla_sozinho(self):
        api = base.Protegida("docs/ligacao.md")
        api.arvore = [{"path": "docs/ligacao.md", "mode": "120000"}]
        self.assertNotIn(base.ARMA, self.rodar(api))
        self.assertIn("link simbólico", self.parada(api))

    def test_achado_depois_do_conserto_volta_ao_robo_ate_o_teto(self):
        voltas = {"agent-review.yml": ["success", "success"], "agent-implement-pr.yml": ["success", "success"]}
        for execucoes, pedido in (({}, "agent:implement"), (voltas, "agent:blocked")):
            with self.subTest(pedido):
                api = base.Protegida(base.DA_FABRICA)
                api.revisoes = [base.oficial(1, head=VELHO, achado=ACHADO), base.oficial(2, achado=ACHADO)]
                api.execucoes.update(execucoes)
                self.assertEqual([pedido], self.etiquetas(self.rodar(api)))
                if execucoes:
                    self.assertIn("teto de rodadas", self.parada(api))
                    self.assertIn("Quem resolve: chief", self.parada(api))

    def test_perigo_5_na_segunda_revisao_ganha_o_ultimo_conserto(self):
        grave = ACHADO.replace("Perigo: 3 | Nota: 15", "Perigo: 5 | Nota: 25")
        for arquivo in (base.COMUM, base.DA_FABRICA):
            for consertos, pedido in ((["success"], "agent:implement"), (["success"] * 2, "agent:blocked")):
                with self.subTest(arquivo=arquivo, pedido=pedido):
                    api = base.Protegida(arquivo)
                    api.revisoes = [base.oficial(1, head=VELHO, achado=ACHADO), base.oficial(2, achado=grave)]
                    api.execucoes.update({"agent-review.yml": ["success"] * 2, "agent-implement-pr.yml": consertos})
                    self.assertEqual([pedido], self.etiquetas(self.rodar(api)))

    def test_ultimo_conserto_sem_liberacao_para_no_chief_sem_terceira_revisao(self):
        grave = ACHADO.replace("Perigo: 3 | Nota: 15", "Perigo: 5 | Nota: 25")
        api = base.Protegida(base.DA_FABRICA)
        api.revisoes = [base.oficial(1, head="c" * 40, achado=ACHADO), base.oficial(2, head=VELHO, achado=grave)]
        api.execucoes.update({"agent-review.yml": ["success"] * 2, "agent-implement-pr.yml": ["success"] * 2})
        self.assertEqual(["agent:blocked"], self.etiquetas(self.rodar(api)))
        self.assertIn("teto de rodadas", self.parada(api))
        self.assertIn("Quem resolve: chief", self.parada(api))

    def test_link_novo_com_nome_comum_segue_o_caminho_rigoroso(self):
        for modo, cortada, bloqueia in (
            ("120000", False, True),
            ("100644", False, False),
            ("160000", False, False),
            ("100644", True, True),
        ):
            with self.subTest(modo=modo, cortada=cortada):
                api = base.Protegida("docs/ligacao.md")
                api.revisoes = [base.oficial(pessoa="dúvida")]
                api.arvore = [{"path": "docs/ligacao.md", "mode": modo}, {"path": "docs/outro", "mode": "120000"}]
                api.cortada = cortada
                self.assertEqual(bloqueia, "agent:blocked" in self.etiquetas(self.rodar(api)))


if __name__ == "__main__":
    unittest.main()
