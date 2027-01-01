import unittest

from scripts.fabrica import descoberta, passo_do_mapa

API = "https://api.github.com/repos/dono/repo"


def marcas(*nomes):
    return [{"name": nome} for nome in nomes]


def filha(numero, *extras, tipo="wayfinder:research", total=0, abertos=0, **campos):
    return {
        "number": numero,
        "title": f"Pergunta {numero}",
        "body": "Contexto da pesquisa.",
        "state": "open",
        "state_reason": None,
        "created_at": "2026-12-28",
        "assignees": [],
        "labels": marcas(*([tipo] if tipo else []), *extras),
        "repository_url": API,
        "parent_issue_url": f"{API}/issues/1",
        "issue_dependencies_summary": {"total_blocked_by": total, "blocked_by": abertos},
        **campos,
    }


def mapa(total, *etiquetas):
    return {
        "number": 1,
        "state": "open",
        "url": f"{API}/issues/1",
        "repository_url": API,
        "labels": marcas(*(etiquetas or ("agent:map", "wayfinder:map"))),
        "sub_issues_summary": {"total": total},
    }


def lida(*itens, completa=True):
    return descoberta.Leitura(list(itens), completa)


def bloqueio(numero, estado="open", motivo=None):
    return {"number": numero, "state": estado, "state_reason": motivo}


def retrato(*filhas, bloqueios=None, **campos):
    base = dict(
        mapa=mapa(len(filhas)),
        filhas=lida(*filhas),
        bloqueios={um["number"]: lida() for um in filhas},
        evidencias={um["number"]: "rev1" for um in filhas},
        pedidas=frozenset(),
    )
    base["bloqueios"].update(bloqueios or {})
    return descoberta.Retrato(**{**base, **campos})


def numeros(sugestoes):
    return [um.numero for um in sugestoes]


def motivos(resultado):
    return dict(resultado.retidas)


def olhar(*filhas, consumidor=True, **campos):
    return descoberta.descobrir(retrato(*filhas, **campos), consumidor)


class Tipo(unittest.TestCase):
    def test_so_a_research_livre_sai(self):
        resultado = olhar(
            filha(10),
            filha(11, "agent:implement", tipo=None),
            filha(12, tipo="wayfinder:grilling"),
            filha(13, tipo="wayfinder:prototype"),
            filha(14, state="closed"),
            filha(15, state="transferred"),
        )
        self.assertEqual([10], numeros(resultado.elegiveis))
        self.assertEqual({}, motivos(resultado))
        self.assertIsNone(resultado.motivo)

    def test_dois_tipos_ficam_retidos(self):
        resultado = olhar(filha(10, "wayfinder:grilling"))
        self.assertEqual({10: "mais de um tipo wayfinder:"}, motivos(resultado))

    def test_ordem_de_chegada_sem_repetir(self):
        tarde, cedo = filha(10, created_at="2026-12-30"), filha(11)
        resultado = olhar(tarde, cedo, cedo, mapa=mapa(3))
        self.assertEqual([11, 10], numeros(resultado.elegiveis))


class Reserva(unittest.TestCase):
    def test_etiqueta_de_pedido_ou_espera_retem(self):
        for nome in (
            "agent:implement",
            "agent:research",
            "agent:research-queued",
            "agent:in-progress",
            "agent:blocked",
            "needs-a-human",
            "needs-info",
            "needs-triage",
            "ready-for-human",
            "wontfix",
        ):
            with self.subTest(nome=nome):
                resultado = olhar(filha(10, nome), filha(11))
                self.assertEqual([11], numeros(resultado.elegiveis))
                self.assertEqual({10: f"já pedida ou aguardando: {nome}"}, motivos(resultado))

    def test_etiqueta_que_nao_pede_espera_nao_retem(self):
        for nome in ("ready-for-agent", "bug"):
            with self.subTest(nome=nome):
                self.assertEqual([10], numeros(olhar(filha(10, nome)).elegiveis))

    def test_responsavel_ou_responsavel_nao_lido_retem(self):
        for valor in ([{"login": "alguem"}], None):
            with self.subTest(valor=valor):
                resultado = olhar(filha(10, assignees=valor))
                self.assertEqual({10: "com responsável, ou ele não foi lido"}, motivos(resultado))


class Permissao(unittest.TestCase):
    def test_sem_autorizacao_do_mapa_nada_sai(self):
        for ruim in (mapa(1, "wayfinder:map"), {**mapa(1), "state": "closed"}):
            with self.subTest(mapa=ruim):
                resultado = olhar(filha(10), mapa=ruim)
                self.assertEqual(([], "o mapa não autoriza pesquisa"), (resultado.elegiveis, resultado.motivo))

    def test_mapa_nao_lido(self):
        self.assertEqual("não se leu o mapa", olhar(filha(10), mapa=None).motivo)

    def test_filha_de_outro_lugar_retem(self):
        for campo in ("repository_url", "parent_issue_url"):
            for valor in ("outro", "a", None):
                with self.subTest(campo=campo, valor=valor):
                    resultado = olhar(filha(10, **{campo: valor or ""}))
                    self.assertEqual({10: "não é filha deste mapa"}, motivos(resultado))


class Contexto(unittest.TestCase):
    def test_sem_titulo_ou_corpo_retem(self):
        for campos in ({"body": ""}, {"body": None}, {"body": "  \n"}, {"title": ""}):
            with self.subTest(campos=campos):
                resultado = olhar(filha(10, **campos))
                self.assertEqual({10: "sem contexto: falta título ou corpo"}, motivos(resultado))

    def test_evidencia_nao_lida_retem(self):
        resultado = olhar(filha(10), evidencias={})
        self.assertEqual({10: "não se leu a revisão da evidência"}, motivos(resultado))


class Dependencias(unittest.TestCase):
    def test_bloqueada_espera_e_a_independente_segue(self):
        resultado = olhar(filha(10, total=1, abertos=1), filha(11), bloqueios={10: lida(bloqueio(9))})
        self.assertEqual([11], numeros(resultado.elegiveis))
        self.assertEqual({10: "depende de #9"}, motivos(resultado))

    def test_bloqueio_concluido_libera(self):
        feito = lida(bloqueio(9, "closed", "completed"))
        self.assertEqual([10], numeros(olhar(filha(10, total=1), bloqueios={10: feito}).elegiveis))

    def test_fechado_sem_conclusao_e_ciclo_retem(self):
        largado = lida(bloqueio(9, "closed", "not_planned"))
        resultado = olhar(filha(10, total=1), bloqueios={10: largado})
        self.assertEqual({10: "#9 fechou sem resolução"}, motivos(resultado))
        volta = {10: lida(bloqueio(11)), 11: lida(bloqueio(10))}
        resultado = olhar(filha(10, total=1, abertos=1), bloqueios=volta)
        self.assertEqual({10: "os bloqueios formam um ciclo"}, motivos(resultado))

    def test_dependencias_lidas_que_contradizem_o_mapa(self):
        um = lida(bloqueio(9, "closed", "completed"))
        for total, abertos, leitura in ((1, 0, lida()), (0, 0, um), (1, 1, um)):
            with self.subTest(total=total, abertos=abertos):
                resultado = olhar(filha(10, total=total, abertos=abertos), filha(11), bloqueios={10: leitura})
                self.assertEqual([11], numeros(resultado.elegiveis))
                self.assertEqual({10: "as dependências lidas contradizem o mapa"}, motivos(resultado))

    def test_resumo_ausente_retem(self):
        for resumo in (None, {"blocked_by": 0}, {"total_blocked_by": 0}):
            with self.subTest(resumo=resumo):
                resultado = olhar(filha(10, issue_dependencies_summary=resumo))
                self.assertEqual({10: "as dependências lidas contradizem o mapa"}, motivos(resultado))

    def test_leitura_sem_sinal_de_completa_retem(self):
        for leitura in (None, descoberta.Leitura([]), descoberta.Leitura(None, True)):
            with self.subTest(leitura=leitura):
                resultado = olhar(filha(10), filha(11), bloqueios={10: leitura})
                self.assertEqual([11], numeros(resultado.elegiveis))
                self.assertEqual({10: "leitura dos bloqueios incompleta"}, motivos(resultado))

    def test_bloqueio_sem_estado_retem(self):
        resultado = olhar(filha(10, total=1), bloqueios={10: lida({"number": 9})})
        self.assertEqual({10: "não se leu os bloqueios"}, motivos(resultado))


class Completude(unittest.TestCase):
    def test_duas_fontes_cortadas_que_concordam_nao_liberam(self):
        cortada = descoberta.Leitura([], False)
        resultado = olhar(filha(10), filhas=descoberta.Leitura([filha(10)], False), bloqueios={10: cortada})
        self.assertEqual(([], "a lista de filhas do mapa está incompleta"), (resultado.elegiveis, resultado.motivo))
        self.assertEqual([10], numeros(olhar(filha(10)).elegiveis))

    def test_lista_do_mapa_incompleta_ou_ausente(self):
        casos = (
            dict(filhas=descoberta.Leitura([filha(10)])),
            dict(filhas=descoberta.Leitura(None, True)),
            dict(mapa=mapa(2)),
            dict(mapa={**mapa(1), "sub_issues_summary": None}),
        )
        for campos in casos:
            with self.subTest(campos=campos):
                resultado = olhar(filha(10), **campos)
                self.assertEqual("a lista de filhas do mapa está incompleta", resultado.motivo)
                self.assertEqual([], resultado.elegiveis)


class Versao(unittest.TestCase):
    def versao(self, item=None, evidencia="rev1"):
        resultado = olhar(item or filha(10), evidencias={10: evidencia})
        return resultado.elegiveis[0].versao

    def feita(self, tentativa=1):
        return frozenset({descoberta.Sugestao(10, self.versao(), tentativa)})

    def test_titulo_corpo_e_evidencia_mudam_a_versao(self):
        outras = [self.versao(filha(10, title="x")), self.versao(filha(10, body="x")), self.versao(evidencia="rev2")]
        self.assertEqual(4, len({self.versao(), *outras}))
        self.assertEqual(self.versao(), self.versao(filha(10, "bug")))

    def test_versao_ja_pesquisada_retem_e_a_nova_sai(self):
        self.assertEqual({10: "versão já pesquisada"}, motivos(olhar(filha(10), recibos=self.feita())))
        mudada = olhar(filha(10, body="novo"), recibos=self.feita())
        self.assertEqual([10], numeros(mudada.elegiveis))

    def test_recibo_de_outra_issue_nao_conta(self):
        for numero in (9, 11):
            with self.subTest(numero=numero):
                outro = frozenset({descoberta.Sugestao(numero, self.versao(), 1)})
                self.assertEqual([10], numeros(olhar(filha(10), recibos=outro).elegiveis))

    def test_recibo_de_outra_versao_nao_conta(self):
        for versao in ("", "z"):
            with self.subTest(versao=versao):
                outra = frozenset({descoberta.Sugestao(10, versao, 3)})
                self.assertEqual([10], numeros(olhar(filha(10), recibos=outra).elegiveis))

    def test_reaberta_com_tentativa_ja_ultrapassada(self):
        reaberta = filha(10, state_reason="reopened")
        resultado = olhar(reaberta, recibos=self.feita(3), tentativas={10: (self.versao(), 2)})
        self.assertIn("nova tentativa explícita", motivos(resultado)[10])

    def test_a_versao_de_um_recibo_guardado_nao_muda(self):
        esperada = passo_do_mapa.versao_de('["Pergunta 10", "Contexto da pesquisa.", "revisão 1"]')
        self.assertEqual(esperada, self.versao(evidencia="revisão 1"))

    def test_reaberta_sem_mudanca_pede_tentativa_explicita(self):
        reaberta = filha(10, state_reason="reopened")
        motivo = {10: "reaberta sem mudança conhecida: só com nova tentativa explícita"}
        self.assertEqual(motivo, motivos(olhar(reaberta, recibos=self.feita())))
        self.assertEqual(motivo, motivos(olhar(reaberta)))
        self.assertEqual(motivo, motivos(olhar(reaberta, tentativas={10: (self.versao(), 1)})))
        resultado = olhar(reaberta, recibos=self.feita(), tentativas={10: (self.versao(), 2)})
        self.assertEqual([(10, self.versao(), 2)], resultado.elegiveis)
        self.assertEqual([10], numeros(olhar(reaberta, tentativas={10: (self.versao(), 2)}).elegiveis))

    def test_pedida_sem_recibo_pede_tentativa_explicita(self):
        pedidas = frozenset({10})
        resultado = olhar(filha(10), filha(11), pedidas=pedidas)
        self.assertEqual([11], numeros(resultado.elegiveis))
        motivo = {10: "já pedida ou entregue sem recibo: só com nova tentativa explícita"}
        self.assertEqual(motivo, motivos(resultado))
        self.assertEqual(motivo, motivos(olhar(filha(10, body="novo"), pedidas=pedidas)))
        explicita = olhar(filha(10), pedidas=pedidas, tentativas={10: (self.versao(), 2)})
        self.assertEqual([(10, self.versao(), 2)], explicita.elegiveis)

    def test_pedida_com_recibo_segue_a_versao(self):
        pedidas = frozenset({10})
        repetida = olhar(filha(10), pedidas=pedidas, recibos=self.feita())
        self.assertEqual({10: "versão já pesquisada"}, motivos(repetida))
        mudada = olhar(filha(10, body="novo"), pedidas=pedidas, recibos=self.feita())
        self.assertEqual([10], numeros(mudada.elegiveis))

    def test_pedidos_anteriores_nao_lidos_nao_liberam(self):
        resultado = olhar(filha(10), pedidas=None)
        self.assertEqual(([], "não se leram os pedidos anteriores"), (resultado.elegiveis, resultado.motivo))

    def test_reaberta_com_mudanca_sai(self):
        resultado = olhar(filha(10, body="novo", state_reason="reopened"), recibos=self.feita())
        self.assertEqual([10], numeros(resultado.elegiveis))

    def test_tentativa_gasta_ou_de_outra_versao_nao_repete(self):
        gasta = olhar(filha(10), recibos=self.feita(2), tentativas={10: (self.versao(), 2)})
        self.assertEqual({10: "versão já pesquisada"}, motivos(gasta))
        self.assertEqual({10: "versão já pesquisada"}, motivos(olhar(filha(10), recibos=self.feita(2))))
        velha = olhar(filha(10), recibos=self.feita(), tentativas={10: ("outra", 2)})
        self.assertEqual({10: "versão já pesquisada"}, motivos(velha))


class Consumidor(unittest.TestCase):
    def test_elegivel_sem_consumidor_e_um_resultado_separado(self):
        resultado = olhar(filha(10), filha(11, "needs-info"), consumidor=False)
        self.assertEqual(([], [10]), (resultado.elegiveis, numeros(resultado.sem_consumidor)))
        self.assertEqual([11], list(motivos(resultado)))
        self.assertEqual([], olhar(filha(10)).sem_consumidor)


if __name__ == "__main__":
    unittest.main()
