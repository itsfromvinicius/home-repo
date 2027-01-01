import json
import os
import unittest

from scripts import test_logins_remoto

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


for nome in EMPRESTADOS:
    setattr(RecusaComMarcadorQueSobrou, nome, test_logins_remoto.ComoOWorkerDeOutraMaquinaPergunta.__dict__[nome])
