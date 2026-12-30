import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class EnsaioCase(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta)
        self.porta = porta_livre()
        self.casa = "http://127.0.0.1:%d" % self.porta
        self.de_verdade = os.path.join(self.pasta, "de-verdade")
        self.ambiente = dict(os.environ, TIME_STATE_DIR=self.de_verdade, CREW_STATE_DIR=self.de_verdade)
        self.estado = os.path.join(self.pasta, "ensaio")
        self.ligar()

    def comando(self, *mais):
        return [sys.executable, "-m", "scripts.decisoes_ensaio", "--pasta", self.estado, *mais]

    def ligar(self):
        self.servidor = subprocess.Popen(
            self.comando("--porta", str(self.porta)), cwd=RAIZ, env=self.ambiente, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(self.desligar, self.servidor)
        self.assertIn(self.casa, self.servidor.stdout.readline())

    def desligar(self, processo):
        processo.kill()
        processo.wait()
        processo.stdout.close()

    def pedir(self, caminho, corpo=None):
        pedido = urllib.request.Request(
            self.casa + caminho,
            data=None if corpo is None else json.dumps(corpo).encode(),
            headers={"Origin": self.casa, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(pedido, timeout=10) as volta:
            return json.load(volta)

    def respostas(self):
        saida = subprocess.run(
            self.comando("--respostas"), cwd=RAIZ, env=self.ambiente, capture_output=True, text=True, check=True
        )
        return json.loads(saida.stdout)


class Ensaio(EnsaioCase):
    def test_cada_pergunta_explica_as_opcoes_e_diz_a_recomendada_e_por_que(self):
        faltam = self.pedir("/api/lista")["faltam"]
        self.assertEqual(len(faltam), 3)
        for cartao in faltam:
            self.assertTrue(cartao["saber"] and cartao["motivo"] and cartao["se_errar"])
            self.assertTrue(all(o["texto"] for o in cartao["opcoes"]))
            self.assertIn(cartao["recomendada"], [o["nome"] for o in cartao["opcoes"]])

    def test_responde_com_as_proprias_palavras_volta_atras_e_nada_sai_do_ensaio(self):
        primeira, segunda = self.pedir("/api/lista")["faltam"][:2]
        dito = "quero ver as 8 mais velhas primeiro"
        feita = self.pedir("/api/responder", dict(id=primeira["id"], versao=primeira["versao"], texto=dito))
        self.pedir("/api/responder", dict(id=segunda["id"], versao=segunda["versao"], opcao=segunda["recomendada"]))
        self.pedir("/api/desfazer", dict(id=segunda["id"], versao=self.respostas()[1]["quando"]))
        ditas = [r["resposta"] for r in self.respostas()]
        self.assertEqual(ditas, [dito, None, None])
        self.assertEqual(feita["respondida"]["resposta"], dito)
        self.assertFalse(os.path.exists(self.de_verdade))

    def test_as_respostas_trazem_as_notas_e_o_nao_sei(self):
        primeira, segunda = self.pedir("/api/lista")["faltam"][:2]
        nota = dict(id=primeira["id"], evento="0123456789abcdef", texto="não entendi 12")
        self.pedir("/api/anotar", nota)
        self.pedir("/api/pular", dict(id=segunda["id"], versao=segunda["versao"], modo="nao-sei"))
        ditas = self.respostas()
        self.assertEqual([r["notas"] for r in ditas], [["não entendi 12"], [], []])
        self.assertEqual([r["nao_sei"] for r in ditas], [False, True, False])

    def test_pergunta_mal_escrita_e_recusada_com_o_motivo(self):
        with open(os.path.join(self.pasta, "1.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        volta = subprocess.run(
            self.comando("--perguntas", self.pasta, "--pasta", os.path.join(self.pasta, "outro")),
            cwd=RAIZ,
            env=self.ambiente,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(volta.returncode, 1)
        self.assertIn("falta a pergunta", volta.stderr)
        self.assertNotIn("Traceback", volta.stderr)

    def test_recusa_pasta_com_estado_que_nao_e_do_ensaio(self):
        os.makedirs(self.de_verdade)
        with open(os.path.join(self.de_verdade, "decisions.jsonl"), "w", encoding="utf-8"):
            pass
        volta = subprocess.run(
            self.comando("--pasta", self.de_verdade, "--porta", str(self.porta)),
            cwd=RAIZ,
            env=self.ambiente,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(volta.returncode, 1)
        self.assertIn("use --pasta com uma pasta nova", volta.stderr)
        self.assertEqual(os.listdir(self.de_verdade), ["decisions.jsonl"])

    def test_as_perguntas_continuam_na_pagina_depois_de_oito_dias(self):
        self.desligar(self.servidor)
        fila = os.path.join(self.estado, "decisions.jsonl")
        antes = (datetime.datetime.now().astimezone() - datetime.timedelta(days=8)).isoformat()
        with open(fila, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(dict(id="D%d" % n, at=antes)) + "\n" for n in (1, 2, 3))
        self.ligar()
        self.assertEqual(len(self.pedir("/api/lista")["faltam"]), 3)

    def test_religar_guarda_o_que_ja_foi_respondido(self):
        cartao = self.pedir("/api/lista")["faltam"][0]
        self.pedir("/api/responder", dict(id=cartao["id"], versao=cartao["versao"], opcao="Todas"))
        self.desligar(self.servidor)
        self.ligar()
        self.assertEqual(len(self.pedir("/api/lista")["faltam"]), 2)
        self.assertEqual(self.respostas()[0]["resposta"], "Todas")

    def historico(self, busca=""):
        return self.pedir("/api/historico?busca=" + busca)["itens"]

    def test_a_pagina_do_ensaio_leva_o_historico_com_o_mapa_antigo(self):
        esperado = {"/": "/historico.js", "/historico.js": "Concluídos", "/historico.css": "#historico"}
        for caminho, trecho in esperado.items():
            with urllib.request.urlopen(self.casa + caminho, timeout=10) as volta:
                self.assertIn(trecho, volta.read().decode())
        self.assertEqual([i["chave"] for i in self.historico("%23973")], ["#921"])

    def test_endereco_estranho_recebe_so_a_recusa(self):
        with socket.create_connection(("127.0.0.1", self.porta), timeout=10) as s:
            s.sendall(b"GET /api/historico HTTP/1.1\r\nHost: outro.test\r\n\r\n")
            with s.makefile("rb") as volta:
                tudo = volta.read()
        self.assertEqual(tudo.count(b"HTTP/1."), 1)
        self.assertIn(b" 403 ", tudo)
        self.assertNotIn(b"itens", tudo)

    def test_respondida_ha_49_horas_continua_no_historico(self):
        cartao = self.pedir("/api/lista")["faltam"][0]
        self.pedir("/api/responder", dict(id=cartao["id"], versao=cartao["versao"], opcao="Todas"))
        antes = (datetime.datetime.now().astimezone() - datetime.timedelta(hours=49)).isoformat()
        with open(os.path.join(self.estado, "decisions.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(id=cartao["id"], answered_at=antes)) + "\n")
        self.assertEqual(self.pedir("/api/lista")["respondidas"], [])
        self.assertIn(cartao["id"], [i["chave"] for i in self.historico()])

    def test_pular_nao_escolhe_nem_entra_no_historico(self):
        cartao = self.pedir("/api/lista")["faltam"][0]
        self.pedir("/api/pular", dict(id=cartao["id"], versao=cartao["versao"], modo="depois"))
        self.assertNotIn(cartao["id"], [i["chave"] for i in self.historico()])
        self.assertEqual(len(self.pedir("/api/lista")["faltam"]), 3)
        self.assertEqual([r["resposta"] for r in self.respostas()], [None, None, None])


if __name__ == "__main__":
    unittest.main()
