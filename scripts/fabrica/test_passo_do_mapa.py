import unittest

from scripts.fabrica.encaminhar import DONO, ESPERAR, NADA, Trava
from scripts.fabrica.passo_do_mapa import (
    ENCERRAR,
    EXECUTAR,
    PERGUNTAR,
    PESQUISAR,
    PROTOTIPAR,
    Mapa,
    Recibo,
    Ticket,
    passo,
    passos,
    versao_de,
)


def ticket(numero, tipo, etapa=None, **muda):
    return Ticket(numero, f"pergunta {numero}", (f"wayfinder:{tipo}",), etapa, **muda)


def recibo(numero, mapa="#921", conteudo=None):
    return Recibo(mapa, numero, versao_de(conteudo or f"pergunta {numero}"))


PERGUNTA_923 = ticket("#923", "grilling", PERGUNTAR)
PERGUNTA_924 = ticket("#924", "grilling", PERGUNTAR)
TAREFA_925 = ticket("#925", "task", EXECUTAR, bloqueadores=("#923", "#924"), autorizado=True)
RESPOSTAS = (recibo("#923"), recibo("#924"))


def mapa_921(*recibos, liberados=("#923", "#924", "#925"), tickets=(PERGUNTA_923, PERGUNTA_924, TAREFA_925)):
    return Mapa("#921", True, tickets, frozenset(liberados), recibos)


def sozinho(um, *recibos, pronto=True):
    return passo(Mapa("#926", pronto, (um,), frozenset({um.numero}), recibos), um)


class Rodada:
    def __init__(self):
        self.vistas = set()

    def evento(self, mapa):
        novos = passos(mapa, frozenset(self.vistas))
        self.vistas |= {um.chave for um in novos}
        return {um.casos[0]: (um.saida.tipo, um.saida.motivo) for um in novos}


class MapaDe921(unittest.TestCase):
    def test_de_ponta_a_ponta(self):
        rodada = Rodada()
        inicio = rodada.evento(mapa_921())
        self.assertEqual([DONO, DONO, ESPERAR], [inicio[n][0] for n in ("#923", "#924", "#925")])
        self.assertEqual({"#925": (ESPERAR, "depende de #924")}, rodada.evento(mapa_921(RESPOSTAS[0])))
        liberada = rodada.evento(mapa_921(*RESPOSTAS))
        self.assertEqual(["#925"], list(liberada))
        self.assertEqual(EXECUTAR, liberada["#925"][0])
        self.assertEqual({}, rodada.evento(mapa_921(*RESPOSTAS)))
        self.assertEqual({}, rodada.evento(mapa_921(*reversed(RESPOSTAS), *RESPOSTAS)))

    def test_historico_do_bloqueador_nao_repete_a_tarefa(self):
        velho = recibo("#923", conteudo="antigo")
        completo = mapa_921(*RESPOSTAS)
        historico = mapa_921(*RESPOSTAS, velho)
        for antes, depois in ((completo, historico), (historico, completo)):
            with self.subTest(antes=antes):
                rodada = Rodada()
                self.assertEqual(EXECUTAR, rodada.evento(antes)["#925"][0])
                self.assertEqual({}, rodada.evento(depois))

    def test_espera_pelos_recibos_atuais_nao_por_fechamento(self):
        for mapa, nomes in ((mapa_921(), "#923, #924"), (mapa_921(RESPOSTAS[0]), "#924")):
            self.assertEqual(f"receber os recibos atuais de {nomes}", passo(mapa, TAREFA_925).retomar_quando)

    def test_conteudo_mudado_invalida_so_a_resposta_afetada(self):
        rodada = Rodada()
        rodada.evento(mapa_921())
        rodada.evento(mapa_921(*RESPOSTAS))
        tickets = (PERGUNTA_923._replace(conteudo="outra pergunta"), PERGUNTA_924, TAREFA_925)
        depois = rodada.evento(mapa_921(*RESPOSTAS, tickets=tickets))
        self.assertEqual({"#923": DONO, "#925": ESPERAR}, {n: s[0] for n, s in depois.items()})
        self.assertEqual("depende de #923", depois["#925"][1])
        nova = recibo("#923", conteudo="outra pergunta")
        de_novo = rodada.evento(mapa_921(*RESPOSTAS, nova, tickets=tickets))
        self.assertEqual(["#925"], list(de_novo))
        self.assertEqual(EXECUTAR, de_novo["#925"][0])

    def test_recibo_de_outro_mapa_nao_vale_nem_muda_a_chave(self):
        alheios = (recibo("#923", mapa="#1"), recibo("#924", mapa="#1"))
        velho = recibo("#923", mapa="#1", conteudo="texto de outro mapa")
        self.assertEqual("depende de #923, #924", passo(mapa_921(*alheios), TAREFA_925).motivo)
        rodada = Rodada()
        rodada.evento(mapa_921(*RESPOSTAS))
        self.assertEqual({}, rodada.evento(mapa_921(*RESPOSTAS, *alheios, velho)))
        self.assertEqual({}, rodada.evento(mapa_921(*RESPOSTAS, recibo("#930"))))

    def test_recibo_com_o_conteudo_de_outro_ticket_nao_vale(self):
        trocado = recibo("#923", conteudo="pergunta #924")
        self.assertEqual("depende de #923", passo(mapa_921(trocado, RESPOSTAS[1]), TAREFA_925).motivo)

    def test_tarefa_com_conteudo_novo_libera_de_novo(self):
        rodada = Rodada()
        rodada.evento(mapa_921(*RESPOSTAS))
        nova = TAREFA_925._replace(conteudo="outra tarefa")
        tickets = (PERGUNTA_923, PERGUNTA_924, nova)
        self.assertEqual(["#925"], list(rodada.evento(mapa_921(*RESPOSTAS, tickets=tickets))))

    def test_bloqueador_desconhecido_segura(self):
        mapa = mapa_921(*RESPOSTAS, tickets=(PERGUNTA_923, TAREFA_925))
        self.assertEqual("depende de #924", passo(mapa, TAREFA_925).motivo)

    def test_recibos_sem_fronteira_esperam(self):
        mapa = mapa_921(*RESPOSTAS, liberados=())
        self.assertEqual((ESPERAR, "fora da fronteira"), passo(mapa, TAREFA_925)[:2])


class CasoDe926(unittest.TestCase):
    def test_pesquisa_completa_so_encerra_uma_vez(self):
        pesquisa = ticket("#927", "research", PESQUISAR)
        mapa = Mapa("#926", True, (pesquisa,), frozenset(), (recibo("#927", mapa="#926"),))
        rodada = Rodada()
        self.assertEqual(ENCERRAR, rodada.evento(mapa)["#927"][0])
        self.assertEqual({}, rodada.evento(mapa))
        self.assertEqual(ENCERRAR, passo(mapa, pesquisa._replace(etapa=None)).tipo)

    def test_encerramento_independe_dos_recibos_dos_bloqueadores(self):
        pesquisa = ticket("#927", "research", PESQUISAR, bloqueadores=("#923",))
        mapa = mapa_921(recibo("#927"), tickets=(PERGUNTA_923, pesquisa))
        rodada = Rodada()
        self.assertEqual(ENCERRAR, rodada.evento(mapa)["#927"][0])
        self.assertEqual({}, rodada.evento(mapa._replace(recibos=(*mapa.recibos, recibo("#923")))))
        outro = mapa._replace(numero="#999", recibos=(recibo("#927", mapa="#999"),))
        self.assertEqual(ENCERRAR, rodada.evento(outro)["#927"][0])

    def test_cada_etapa_pedida(self):
        casos = (
            ("research", PESQUISAR, PESQUISAR),
            ("prototype", PROTOTIPAR, PROTOTIPAR),
            ("task", EXECUTAR, EXECUTAR),
            ("grilling", PERGUNTAR, DONO),
        )
        for tipo, etapa, saida in casos:
            with self.subTest(tipo):
                um = ticket("#927", tipo, etapa, autorizado=saida == EXECUTAR)
                self.assertEqual(saida, sozinho(um).tipo)

    def test_etiqueta_fora_do_mapa_nao_atrapalha(self):
        um = ticket("#927", "research", PESQUISAR)._replace(rotulos=("agent:explore", "wayfinder:research"))
        self.assertEqual(PESQUISAR, sozinho(um).tipo)

    def test_mock_ou_pesquisa_nao_vira_implementacao(self):
        casos = (("prototype", EXECUTAR), ("research", EXECUTAR), ("task", PROTOTIPAR), ("task", PESQUISAR))
        for tipo, etapa in casos:
            with self.subTest(tipo=tipo, etapa=etapa):
                self.assertEqual(NADA, sozinho(ticket("#927", tipo, etapa, autorizado=True)).tipo)

    def test_sem_pedido_etiqueta_ou_autorizacao_nao_age(self):
        tarefa = ticket("#927", "task", EXECUTAR, autorizado=True)
        casos = {
            "sem etapa": tarefa._replace(etapa=None),
            "sem autorização": tarefa._replace(autorizado=False),
            "sem etiqueta do mapa": tarefa._replace(rotulos=("agent:implement",)),
            "duas etiquetas": tarefa._replace(rotulos=("wayfinder:task", "wayfinder:research")),
            "etiqueta desconhecida": tarefa._replace(rotulos=("wayfinder:map",)),
        }
        for nome, um in casos.items():
            with self.subTest(nome):
                self.assertEqual(NADA, sozinho(um).tipo)
        sem_etiqueta = sozinho(casos["sem etiqueta do mapa"])
        self.assertEqual("a etiqueta não diz uma única etapa", sem_etiqueta.motivo)

    def test_tarefa_ou_pergunta_ja_resolvida_nao_repete(self):
        for tipo, etapa in (("task", EXECUTAR), ("grilling", PERGUNTAR)):
            with self.subTest(tipo):
                um = ticket("#927", tipo, etapa, autorizado=True)
                self.assertEqual(NADA, sozinho(um, recibo("#927", mapa="#926")).tipo)

    def test_trava_vai_ao_dono(self):
        um = ticket("#927", "task", EXECUTAR, autorizado=True, travas=frozenset({Trava.GASTO}))
        self.assertEqual((DONO, "só o dono autoriza: gasto novo"), sozinho(um)[:2])

    def test_mapa_nao_pronto_aguarda(self):
        um = ticket("#927", "research", PESQUISAR)
        self.assertEqual(ESPERAR, sozinho(um, pronto=False).tipo)


if __name__ == "__main__":
    unittest.main()
