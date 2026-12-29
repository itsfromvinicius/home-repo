import unittest

from scripts.fabrica import despacho as d


class Executor:
    fontes, artefato, erro = ("fonte-1",), "", None
    ao_consultar = ao_executar = staticmethod(lambda: None)

    def __init__(self, **campos):
        vars(self).update(campos)
        self.chamadas = []

    def consultar(self, pedido):
        self.chamadas.append("consultar")
        self.ao_consultar()
        return self.fontes

    def executar(self, pedido, fontes):
        self.recebidas = fontes
        self.chamadas.append("executar")
        if self.erro:
            raise self.erro
        self.ao_executar()
        return self.artefato


def pedido(tipo, **campos):
    return d.Pedido("969", tipo, "v1", **{"autorizado": True, "liberado": True, **campos})


def rodar(um, executor, versao="v1", **guardados):
    return d.despachar(um, executor, lambda: versao, d.Guardado(**guardados))


def executor_de(tipo, **campos):
    return Executor(artefato="art-7f3a" if tipo == d.PROTOTYPE else "", **campos)


ESPERADO = {d.RESEARCH: d.CONCLUIDO, d.TASK: d.CONCLUIDO, d.PROTOTYPE: d.AGUARDANDO, d.GRILL: d.AGUARDANDO}


class IdaEVolta(unittest.TestCase):
    def test_quatro_tipos_isolados_e_no_mapa_devolvem_recibo(self):
        for mapa in ("", "926"):
            for tipo, estado in ESPERADO.items():
                with self.subTest(tipo=tipo, mapa=mapa):
                    um = rodar(pedido(tipo, mapa=mapa), executor_de(tipo))
                    self.assertEqual(
                        (um.contrato, um.mapa, um.ticket, um.tipo, um.versao, um.estado),
                        (d.CONTRATO, mapa, "969", tipo, "v1", estado),
                    )

    def test_so_o_grill_consulta_e_consulta_antes_de_perguntar(self):
        grill, pesquisa = Executor(), Executor()
        um = rodar(pedido(d.GRILL), grill)
        rodar(pedido(d.RESEARCH), pesquisa)
        self.assertEqual(grill.chamadas, ["consultar", "executar"])
        self.assertEqual(um.fontes, ("fonte-1",))
        self.assertEqual(grill.recebidas, um.fontes)
        self.assertEqual(pesquisa.chamadas, ["executar"])

    def test_fontes_precisam_ser_uma_colecao_de_referencias_opacas(self):
        for fontes in ("texto", ["a", "pasta/arquivo"], ["a b"], [""], [3], ["a" * 65], {"fonte": 1}):
            with self.subTest(fontes=fontes):
                executor = Executor(fontes=fontes)
                um = rodar(pedido(d.GRILL), executor)
                self.assertEqual((um.estado, um.fontes, executor.chamadas), (d.FALHOU, (), ["consultar"]))
        fontes = ["A_1", "b" * 64]
        executor = Executor(fontes=fontes)
        um = rodar(pedido(d.GRILL), executor)
        self.assertEqual((um.estado, um.fontes, executor.recebidas), (d.AGUARDANDO, tuple(fontes), tuple(fontes)))

    def test_grill_sem_fonte_nao_pergunta(self):
        executor = Executor(fontes=())
        um = rodar(pedido(d.GRILL), executor)
        self.assertEqual(um.estado, d.FALHOU)
        self.assertEqual(executor.chamadas, ["consultar"])

    def test_artefato_do_prototipo_e_referencia_opaca_e_obrigatoria(self):
        um = rodar(pedido(d.PROTOTYPE), Executor(artefato="art-7f3a"))
        self.assertEqual(um.artefato, "art-7f3a")
        for ruim in ("", "/home/x/tela.html", "tela.html", "<html>oi</html>", "a" * 65):
            with self.subTest(ruim=ruim):
                um = rodar(pedido(d.PROTOTYPE), Executor(artefato=ruim))
                self.assertEqual((um.estado, um.artefato), (d.FALHOU, ""))


class Recusas(unittest.TestCase):
    def test_recusa_nao_chama_o_executor(self):
        casos = [(tipo, {"autorizado": False}, "v1", "sem permissão") for tipo in d.TIPOS]
        casos += [
            (d.TASK, {"liberado": False}, "v1", "não liberado"),
            (d.TASK, {}, "v2", "versão antiga"),
            ("deploy", {}, "v1", "tipo desconhecido"),
        ]
        for tipo, campos, versao, motivo in casos:
            with self.subTest(tipo=tipo, motivo=motivo):
                executor = Executor()
                um = rodar(pedido(tipo, **campos), executor, versao)
                self.assertEqual((um.estado, um.motivo, um.contrato), (d.RECUSADO, motivo, d.CONTRATO))
                self.assertEqual(executor.chamadas, [])

    def test_versao_vazia_nao_age(self):
        um = rodar(d.Pedido("969", d.TASK, "", autorizado=True, liberado=True), Executor(), "")
        self.assertEqual(um.estado, d.RECUSADO)

    def test_recusa_guardada_nao_trava_o_pedido_autorizado(self):
        negado = rodar(pedido(d.TASK, autorizado=False), Executor())
        um = rodar(pedido(d.TASK), Executor(), recibos=(negado,))
        self.assertEqual(um.estado, d.CONCLUIDO)


class Repeticao(unittest.TestCase):
    def test_evento_duplicado_nao_repete_o_efeito(self):
        for tipo in d.TIPOS:
            with self.subTest(tipo=tipo):
                primeiro = rodar(pedido(tipo), executor_de(tipo))
                executor = executor_de(tipo)
                for tentativa in (1, 2):
                    um = rodar(pedido(tipo, tentativa=tentativa), executor, recibos=(primeiro,))
                    self.assertIs(um, primeiro)
                self.assertEqual(executor.chamadas, [])

    def test_recibo_de_outro_mapa_ticket_tipo_ou_versao_nao_conta(self):
        base = rodar(pedido(d.TASK), Executor())
        for campo, valor in (("mapa", "1"), ("ticket", "1"), ("tipo", d.RESEARCH), ("versao", "v0")):
            with self.subTest(campo=campo):
                executor = Executor()
                rodar(pedido(d.TASK), executor, recibos=(base._replace(**{campo: valor}),))
                self.assertEqual(executor.chamadas, ["executar"])

    def test_falha_so_repete_com_tentativa_nova(self):
        falha = rodar(pedido(d.TASK), Executor(erro=RuntimeError("/segredo/caminho")))
        self.assertEqual((falha.estado, falha.motivo), (d.FALHOU, "o executor falhou: RuntimeError"))
        executor = Executor()
        self.assertIs(rodar(pedido(d.TASK), executor, recibos=(falha,)), falha)
        self.assertEqual(executor.chamadas, [])
        um = rodar(pedido(d.TASK, tentativa=2), executor, recibos=(falha,))
        self.assertEqual((um.estado, um.tentativa), (d.CONCLUIDO, 2))

    def test_falha_depois_do_efeito_tambem_deixa_recibo(self):
        for valor in (None, 42, [], False, "falha-na-leitura"):
            with self.subTest(valor=valor):
                executor = Executor(artefato=valor)

                def versao(executor=executor, valor=valor):
                    if executor.chamadas and valor == "falha-na-leitura":
                        raise OSError("detalhe reservado")
                    return "v1"

                tarefa = pedido(d.TASK)
                um = d.despachar(tarefa, executor, versao)
                self.assertEqual((um.estado, um.artefato), (d.FALHOU, ""))
                self.assertNotIn("detalhe reservado", str(um))
                self.assertIs(rodar(tarefa, executor, recibos=(um,)), um)
                self.assertEqual(executor.chamadas, ["executar"])

    def test_evento_atrasado_devolve_a_falha_mais_nova(self):
        um = rodar(pedido(d.TASK), Executor(erro=OSError()))
        dois = um._replace(tentativa=2)
        executor = Executor()
        self.assertIs(rodar(pedido(d.TASK, tentativa=2), executor, recibos=(dois, um)), dois)
        self.assertEqual(executor.chamadas, [])

    def test_sucesso_ou_espera_vale_mais_que_falha_de_tentativa_maior(self):
        for tipo in (d.TASK, d.GRILL):
            with self.subTest(tipo=tipo):
                certo = rodar(pedido(tipo), Executor())
                falha = certo._replace(estado=d.FALHOU, tentativa=2)
                executor = Executor()
                self.assertIs(rodar(pedido(tipo, tentativa=3), executor, recibos=(falha, certo)), certo)
                self.assertEqual(executor.chamadas, [])


class Resposta(unittest.TestCase):
    def test_resposta_registrada_conclui_sem_perguntar_de_novo(self):
        for tipo in (d.GRILL, d.PROTOTYPE):
            with self.subTest(tipo=tipo):
                espera = rodar(pedido(tipo), executor_de(tipo))
                executor = Executor()
                respostas = (d.Resposta("969", "v1", tipo),)
                um = rodar(pedido(tipo), executor, recibos=(espera,), respostas=respostas)
                self.assertEqual((um.estado, um.fontes, um.artefato), (d.CONCLUIDO, espera.fontes, espera.artefato))
                self.assertIs(rodar(pedido(tipo), executor, recibos=(espera, um), respostas=respostas), um)
                self.assertEqual(executor.chamadas, [])

    def test_pergunta_ja_respondida_nao_volta_mesmo_sem_recibo(self):
        executor = Executor()
        um = rodar(pedido(d.GRILL), executor, respostas=(d.Resposta("969", "v1", d.GRILL),))
        self.assertEqual((um.estado, executor.chamadas), (d.CONCLUIDO, []))

    def test_resposta_de_outra_versao_mapa_ou_ticket_nao_vale(self):
        for outra in (
            d.Resposta("969", "v0", d.GRILL),
            d.Resposta("969", "v1", d.GRILL, "1"),
            d.Resposta("1", "v1", d.GRILL),
        ):
            with self.subTest(outra=outra):
                um = rodar(pedido(d.GRILL), Executor(), respostas=(outra,))
                self.assertEqual(um.estado, d.AGUARDANDO)

    def test_no_mapa_so_a_resposta_da_etapa_e_do_mapa_conclui(self):
        for tipo, outro in ((d.PROTOTYPE, d.GRILL), (d.GRILL, d.PROTOTYPE)):
            with self.subTest(tipo=tipo):
                etapa = pedido(tipo, mapa="926")
                espera = rodar(etapa, executor_de(tipo))
                certa = d.Resposta("969", "v1", tipo, "926")
                executor = Executor()
                for errada in (certa._replace(tipo=outro), certa._replace(mapa=""), certa._replace(mapa="outro")):
                    self.assertIs(rodar(etapa, executor, recibos=(espera,), respostas=(errada,)), espera)
                fim = rodar(etapa, executor, recibos=(espera,), respostas=(certa,))
                self.assertTrue(d.libera(fim, "v1"))
                self.assertEqual(fim.artefato, espera.artefato)
                self.assertEqual(executor.chamadas, [])

    def test_resposta_sozinha_nao_substitui_prototipo_ou_nova_tentativa(self):
        etapa = pedido(d.PROTOTYPE)
        respostas = (d.Resposta("969", "v1", d.PROTOTYPE),)
        executor = executor_de(d.PROTOTYPE)
        espera = rodar(etapa, executor, respostas=respostas)
        self.assertEqual((espera.estado, executor.chamadas), (d.AGUARDANDO, ["executar"]))
        self.assertFalse(d.libera(espera, "v1"))
        falha = rodar(etapa, Executor())
        for estado in (d.FALHOU, d.SUPERADO):
            antes = falha._replace(estado=estado, artefato="art-antigo")
            self.assertIs(rodar(etapa, executor, recibos=(antes,), respostas=respostas), antes)
        self.assertEqual(executor.chamadas, ["executar"])
        nova = rodar(etapa._replace(tentativa=2), executor, recibos=(falha,), respostas=respostas)
        self.assertEqual((nova.estado, nova.tentativa), (d.AGUARDANDO, 2))

    def test_prototipo_invalido_guardado_nao_libera(self):
        etapa = pedido(d.PROTOTYPE)
        resposta = d.Resposta("969", "v1", d.PROTOTYPE)
        espera = rodar(etapa, executor_de(d.PROTOTYPE))
        for campos in ({"artefato": ""}, {"artefato": "a/b"}, {"contrato": d.CONTRATO + 1}):
            for estado in (d.AGUARDANDO, d.CONCLUIDO):
                with self.subTest(campos=campos, estado=estado):
                    antes = espera._replace(estado=estado, **campos)
                    self.assertFalse(d.libera(antes, "v1"))
                    executor = Executor()
                    fim = rodar(etapa, executor, recibos=(antes,), respostas=(resposta,))
                    self.assertIs(fim, antes)
                    self.assertFalse(d.libera(fim, "v1"))
                    self.assertEqual(executor.chamadas, [])

    def test_resposta_nao_dispensa_o_trabalho_de_pesquisa_e_tarefa(self):
        for tipo in (d.RESEARCH, d.TASK):
            with self.subTest(tipo=tipo):
                executor = Executor()
                rodar(pedido(tipo), executor, respostas=(d.Resposta("969", "v1", tipo),))
                self.assertEqual(executor.chamadas, ["executar"])


class ConteudoMudou(unittest.TestCase):
    def test_mudanca_durante_a_execucao_nao_libera(self):
        versao = ["v1"]
        executor = Executor(ao_executar=lambda: versao.__setitem__(0, "v2"))
        um = d.despachar(pedido(d.TASK), executor, lambda: versao[0])
        self.assertEqual(um.estado, d.SUPERADO)
        self.assertFalse(d.libera(um, "v1"))

    def test_grill_nao_pergunta_se_mudou_durante_a_consulta(self):
        versao = ["v1"]
        executor = Executor(ao_consultar=lambda: versao.__setitem__(0, "v2"))
        um = d.despachar(pedido(d.GRILL), executor, lambda: versao[0])
        self.assertEqual((um.estado, executor.chamadas), (d.SUPERADO, ["consultar"]))
        self.assertEqual(um.fontes, ("fonte-1",))

    def test_superado_so_repete_com_tentativa_nova(self):
        velho = rodar(pedido(d.TASK), Executor())._replace(estado=d.SUPERADO)
        executor = Executor()
        self.assertIs(rodar(pedido(d.TASK), executor, recibos=(velho,)), velho)
        rodar(pedido(d.TASK, tentativa=2), executor, recibos=(velho,))
        self.assertEqual(executor.chamadas, ["executar"])


class Liberacao(unittest.TestCase):
    def test_so_recibo_concluido_do_conteudo_e_contrato_atuais_libera(self):
        certo = rodar(pedido(d.TASK), Executor())
        self.assertTrue(d.libera(certo, "v1"))
        self.assertFalse(d.libera(certo, "v2"))
        self.assertFalse(d.libera(certo._replace(contrato=d.CONTRATO + 1), "v1"))
        for tipo in (d.GRILL, d.PROTOTYPE):
            with self.subTest(tipo=tipo):
                self.assertFalse(d.libera(rodar(pedido(tipo), executor_de(tipo)), "v1"))


if __name__ == "__main__":
    unittest.main()
