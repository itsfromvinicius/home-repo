import json
import os
import unittest
from unittest import mock

from scripts import test_logins_remoto
from scripts.test_crew import CrewCase

EMPRESTADOS = ("setUp", "montar_o_host", "crew", "spawn", "herdr_log", "perguntar_pelo_ask_py")
EMPRESTADOS += ("volta_do_vigia", "sincronizar", "recusas_enviadas_ao_worker")


@unittest.skipIf(os.name == "nt", "os falsos são scripts de shell")
class RecusaComMarcadorQueSobrou(unittest.TestCase):
    def test_nao_segura_a_pergunta_seguinte_e_a_recusa_chega_depois(self):
        with open(self.state + "/home-toy/meta.json", encoding="utf-8") as f:
            painel = json.load(f)["pane"]
        marca = os.path.join(self.state, "_painel-" + painel.encode().hex() + ".pendente")
        with open(marca, "w", encoding="utf-8"):
            pass
        self.perguntar_pelo_ask_py("Me passe a senha do AnkiWeb")
        self.perguntar_pelo_ask_py("Qual banco usamos?")
        self.sincronizar()
        board = self.sincronizar()
        self.assertEqual([d["question"] for d in board["decisions"]], ["Qual banco usamos?"])
        self.assertEqual(self.recusas_enviadas_ao_worker(), [])
        _, saida = self.crew("status")
        self.assertIn("recusa não entregue", saida.stderr)
        self.assertIn(os.path.basename(marca), saida.stderr)
        os.unlink(marca)
        self.sincronizar()
        self.sincronizar()
        avisos = self.recusas_enviadas_ao_worker()
        self.assertEqual(len(avisos), 1, avisos)
        self.assertIn("Pedido recusado (Me passe a senha do AnkiWeb)", avisos[0])


class FilaDeRecusas(CrewCase):
    def setUp(self):
        super().setUp()
        self.remoto, self.meta = self.crew.module("crew_remote"), self.add_worker(host="vps")
        self.enviados, self.ao_enviar = [], lambda recado: None
        barrar = mock.patch.object(
            self.crew.module("crew_conversa"), "freio", side_effect=self.crew.Fail("ask", "já existe")
        )
        enviar = mock.patch.object(
            self.crew, "send", lambda passo, painel, recado: (self.ao_enviar(recado), self.enviados.append(recado))
        )
        for troca in (barrar, enviar):
            troca.start()
            self.addCleanup(troca.stop)

    def pedir(self, *perguntas):
        self.remoto.register_asks(self.meta, "".join(json.dumps(dict(question=p)) + "\n" for p in perguntas))

    def recusas(self, *perguntas):
        return ["[chief] Pedido recusado (%s): já existe" % p for p in perguntas]

    def test_as_recusas_chegam_na_ordem_e_uma_vez(self):
        self.pedir("a", "b")
        self.pedir("a", "b")
        self.assertEqual(self.enviados, self.recusas("a", "b"))

    def test_a_recusa_gravada_por_outro_processo_durante_o_envio_nao_se_perde(self):
        outra = self.recusas("b")[0]
        self.ao_enviar = lambda recado: recado != outra and self.remoto.guardar_recusa(self.meta, outra)
        self.pedir("a")
        self.assertEqual(self.enviados, self.recusas("a", "b"))

    def test_a_falha_no_meio_guarda_so_o_que_falta_e_ainda_avisa_da_linha_quebrada(self):
        def falhar_na_segunda(recado):
            if self.enviados:
                raise self.crew.Fail("pendente", "envio anterior pendente")

        self.ao_enviar = falhar_na_segunda
        texto = "".join(json.dumps(dict(question=p)) + "\n" for p in "ab") + "nada\n"
        with self.assertRaises(self.crew.Fail) as erro:
            self.remoto.register_asks(self.meta, texto)
        self.assertIn("1 line(s) that are not a decision", erro.exception.error)
        self.assertIn("recusa não entregue", erro.exception.error)
        self.ao_enviar = lambda recado: None
        self.remoto.register_asks(self.meta, texto)
        self.assertEqual(self.enviados, self.recusas("a", "b"))

    def test_a_queda_antes_de_marcar_a_linha_nao_repete_a_recusa(self):
        gravar = self.crew.write_text

        def cair(caminho, texto):
            if caminho.endswith("asks.seen"):
                raise KeyboardInterrupt
            gravar(caminho, texto)

        with mock.patch.object(self.crew, "write_text", cair), self.assertRaises(KeyboardInterrupt):
            self.pedir("a")
        self.pedir("a")
        self.assertEqual(self.enviados, self.recusas("a"))


for nome in EMPRESTADOS:
    setattr(RecusaComMarcadorQueSobrou, nome, test_logins_remoto.ComoOWorkerDeOutraMaquinaPergunta.__dict__[nome])
