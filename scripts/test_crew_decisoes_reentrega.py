import threading
import types
import unittest

from scripts.test_crew_decisoes import PAGINA, DecisoesCase, ha


class DesfazerEPular(DecisoesCase):
    def desfeita_e_nao_sei(self):
        ident = self.perguntar()
        primeira = self.crew.decisions()[ident]["at"]
        self.responder(ident, opcao="Sim")
        self.desfazer(ident)
        segunda = self.crew.decisions()[ident]["reaberta_at"]
        self.pular(ident, "nao-sei")
        return ident, primeira, segunda

    def test_versao_desfeita_continua_recusada_depois_do_nao_sei(self):
        ident, primeira, _ = self.desfeita_e_nao_sei()
        self.assertEqual(self.faltam(), [])
        self.recusa("a pergunta mudou", ident, versao=primeira, opcao="Sim")
        with self.assertRaisesRegex(self.crew.Fail, "a pergunta mudou"):
            self.d.pular(dict(id=ident, versao=primeira, modo="depois"))

    def test_versao_nova_vale_depois_do_nao_sei_e_a_repeticao_nao_duplica(self):
        ident, _, segunda = self.desfeita_e_nao_sei()
        for _ in range(2):
            self.assertTrue(self.responder(ident, versao=segunda, opcao="Não")["ok"])
        self.passar(ident)
        self.assertEqual([texto for _, texto in self.levados], ["Não"])

    def test_reabrir_outra_vez_e_pular_para_depois_mantem_so_a_versao_nova(self):
        ident, _, segunda = self.desfeita_e_nao_sei()
        self.desfazer(ident)
        terceira = self.crew.decisions()[ident]["reaberta_at"]
        self.assertEqual(self.faltam(), [ident])
        self.pular(ident, "depois")
        self.recusa("a pergunta mudou", ident, versao=segunda, opcao="Sim")
        self.assertTrue(self.responder(ident, versao=terceira, opcao="Sim")["ok"])


class PaginaDepoisDoNaoSei(DecisoesCase):
    def test_mensagem_desfeita_do_lavish_nao_volta_e_a_nova_vale(self):
        self.sessao()
        sem_slide = dict(opcoes=None, recomendada=None, motivo=None, se_errar=None, visual=None)
        ident = self.perguntar(pagina=PAGINA, **sem_slide)
        self.mudar(ident, at=ha(900))
        self.sessao(("pode publicar", 300))
        self.d.rodada()
        self.passar(ident)
        self.desfazer(ident)
        self.pular(ident, "nao-sei")
        self.d.rodada()
        self.d.rodada()
        self.assertEqual(self.crew.decisions()[ident]["status"], "open")
        entregas = [texto for _, texto in self.levados if "pode publicar" in texto and "DESFEZ" not in texto]
        self.assertEqual(len(entregas), 1)
        self.mudar(ident, reaberta_at=ha(60))
        self.sessao(("pode publicar", 300), ("agora não", 30))
        self.d.rodada()
        resposta = self.crew.decisions()[ident]["answer"]
        self.assertIn("agora não", resposta)
        self.assertNotIn("pode publicar", resposta)


class AnswerSimultaneo(DecisoesCase):
    def answer(self, ident, texto="Sim, siga"):
        return self.crew.module("crew_conversa").answer(types.SimpleNamespace(id=ident, answer=texto))

    def durante_a_entrega(self, primeira, segunda, espera):
        envios, voltas, presa = [], [], []
        outra_chamada = threading.Thread(target=lambda: voltas.append(self.answer(segunda)))

        def entregar(d, texto):
            envios.append(d["id"])
            if len(envios) == 1:
                outra_chamada.start()
                outra_chamada.join(espera)
                presa.append(outra_chamada.is_alive())
            elif d["id"] == primeira:
                raise self.crew.Fail("send", "painel sumiu")

        self.crew.module("crew_conversa").entregar = entregar
        self.answer(primeira)
        outra_chamada.join()
        return envios, voltas, presa

    def test_dois_answer_iguais_ao_mesmo_tempo_enviam_uma_vez(self):
        ident = self.perguntar()
        envios, voltas, presa = self.durante_a_entrega(ident, ident, 1)
        self.assertEqual((envios, [v["repetida"] for v in voltas], presa), ([ident], [True], [True]))
        d = self.crew.decisions()[ident]
        self.assertEqual((d["status"], d["entrega"]), ("answered", "feita"))

    def test_uma_pergunta_em_entrega_nao_segura_a_outra(self):
        lenta, outra = self.perguntar(), self.perguntar("outra?")
        envios, voltas, presa = self.durante_a_entrega(lenta, outra, 10)
        self.assertEqual((envios, len(voltas), presa), ([lenta, outra], 1, [False]))
        self.assertEqual(self.crew.decisions()[outra]["entrega"], "feita")

    def durante_a_espera(self, ident, acontece):
        conversa, esperando = self.crew.module("crew_conversa"), threading.Event()
        trava, envios, erros = conversa.trava_da_resposta, [], []

        def tentar():
            try:
                self.answer(ident)
            except self.crew.Fail as e:
                erros.append(e.error)

        outra_chamada = threading.Thread(target=tentar)

        def trava_que_avisa(alvo):
            if threading.current_thread() is outra_chamada:
                esperando.set()
            return trava(alvo)

        def entregar(d, texto):
            envios.append(texto)
            if len(envios) == 1:
                outra_chamada.start()
                self.assertTrue(esperando.wait(10))
                acontece()

        conversa.trava_da_resposta, conversa.entregar = trava_que_avisa, entregar
        tentar()
        outra_chamada.join()
        return envios, erros

    def test_answer_que_esperava_nao_refaz_a_resposta_desfeita(self):
        ident = self.perguntar()
        envios, erros = self.durante_a_espera(ident, lambda: self.desfazer(ident))
        self.assertEqual((envios, len(erros)), (["Sim, siga"], 1))
        self.assertIn("o dono desfez", erros[0])
        self.assertEqual(self.crew.decisions()[ident]["status"], "open")
        self.assertEqual(self.faltam(), [ident])
        self.assertFalse(self.answer(ident)["repetida"])

    def test_answer_que_esperava_assume_quando_a_primeira_entrega_falha(self):
        ident = self.perguntar()

        def falha():
            raise self.crew.Fail("send", "painel sumiu")

        self.assertEqual(self.durante_a_espera(ident, falha), (["Sim, siga"] * 2, ["painel sumiu"]))
        d = self.crew.decisions()[ident]
        self.assertEqual((d["status"], d["entrega"]), ("answered", "feita"))

    def test_queda_depois_do_envio_reentrega(self):
        ident, envios = self.perguntar(), []

        def cai(d, texto):
            envios.append(texto)
            raise KeyboardInterrupt

        self.crew.module("crew_conversa").entregar = cai
        with self.assertRaises(KeyboardInterrupt):
            self.answer(ident)
        self.crew.module("crew_conversa").entregar = lambda d, texto: envios.append(texto)
        self.assertFalse(self.answer(ident)["repetida"])
        self.assertEqual((envios, self.crew.decisions()[ident]["entrega"]), (["Sim, siga"] * 2, "feita"))

    def test_pergunta_que_nao_existe_e_recusada(self):
        with self.assertRaisesRegex(self.crew.Fail, "no decision 'D99'"):
            self.answer("d99")


if __name__ == "__main__":
    unittest.main()
