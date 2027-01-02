import http.client
import json
import os
import threading
import unittest
from unittest import mock

from scripts.test_crew_decisoes_recibo import CONVERSA
from scripts.test_crew_volta import VoltaCase

FOTOS = "## Evidence\n\n![antes](https://github.com/user-attachments/assets/a1)\n"


class RespostasCase(VoltaCase):
    def setUp(self):
        super().setUp()
        caminho = os.path.join(self.state, "conversa.py")
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(CONVERSA)
        self.avisos = []
        self.crew.tell_chief = lambda pane, texto, chefe="chief": self.avisos.append(texto)
        self.ligar_servidor(caminho)
        self.pedido()
        self.gh.entregar(11, muda="a página se atualiza sozinha", abre="")

    def ligar_servidor(self, conversa):
        servidor = self.crew.module("crew_decisoes_servidor").montar(0, [self.casa], conversa)
        threading.Thread(target=servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.porta_viva = servidor.server_port

    def abrir(self, caminho="/volta", host=None):
        porta, self.porta = self.porta, getattr(self, "porta_viva", self.porta)
        try:
            return super().abrir(caminho, host or self.casa.split("//")[1])
        finally:
            self.porta = porta

    def enviar(self, resposta, texto="", entrega=1011, **cabecalhos):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta_viva, timeout=5)
        self.addCleanup(conexao.close)
        todos = {
            "Host": self.casa.split("//")[1],
            "Origin": self.casa,
            "Content-Type": "application/json",
            "Dono": "sim",
        }
        corpo = json.dumps(dict(entrega=entrega, resposta=resposta, texto=texto))
        conexao.request("POST", "/api/volta", corpo, {k: v for k, v in dict(todos, **cabecalhos).items() if v})
        volta = conexao.getresponse()
        return volta.status, json.loads(volta.read())

    def entrega_com(self, corpo):
        self.gh.prs[1011]["body"] += "\n" + corpo
        return self.painel().split('id="pronto"')[1].split("</section>")[0]


class Abrir(RespostasCase):
    def test_testar_abre_endereco_seguro_ou_caminho_do_proprio_servidor(self):
        corpo = self.gh.prs[1011]["body"]
        for destino in ("https://exemplo.test/a_b?c=1&d=2", "/volta", "/a_b_/"):
            with self.subTest(destino):
                self.gh.prs[1011]["body"] = corpo
                pronto = self.entrega_com("## Summary\n\nTestar: %s\n\n%s" % (destino, FOTOS))
                self.assertIn('href="%s"' % destino.replace("&", "&amp;"), pronto)
                self.assertIn(">Testar</a>", pronto)
                self.assertNotIn("<img", pronto)

    def test_endereco_fora_da_regra_nao_vira_botao_nem_link(self):
        corpo = self.gh.prs[1011]["body"]
        ruins = (
            "http://exemplo.test/",
            "javascript:alert(1)",
            "//mau.test/x",
            "/\\mau.test",
            "https://dono@mau.test/",
            "https:///x",
            "https://[x/",
            "pagina.html",
            "/a b",
            "https://um.test/ https://dois.test/",
        )
        for destino in ruins:
            with self.subTest(destino):
                self.gh.prs[1011]["body"] = corpo
                pronto = self.entrega_com("## Summary\n\nTestar: %s\n" % destino)
                self.assertNotIn("href=", pronto)
                self.assertNotIn(">Testar<", pronto)
                self.assertNotIn("endereço de teste", pronto)

    def test_sem_linha_testar_mostra_as_imagens_da_evidence(self):
        pronto = self.entrega_com(
            FOTOS + '<img width="9" alt="depois" src="https://user-images.githubusercontent.com/b.png">\n'
        )
        self.assertIn('<img src="https://github.com/user-attachments/assets/a1" alt="antes"', pronto)
        self.assertIn('src="https://user-images.githubusercontent.com/b.png" alt="depois"', pronto)
        self.assertNotIn("href=", pronto)
        self.assertNotIn("Não há o que abrir.", pronto)

    def test_sem_imagem_da_evidence_diz_que_nao_ha_o_que_abrir(self):
        pronto = self.entrega_com(
            "## Summary\n\n![fora](https://github.com/x.png)\n\n## Evidence\n\n![mau](https://mau.test/x.png)\n"
            "<!-- ![oculta](https://github.com/y.png) -->\n```\n![codigo](https://github.com/z.png)\n```\n"
        )
        self.assertNotIn("data-entrega", pronto)
        informacao = self.abrir()[2].split('id="saber"')[1]
        self.assertIn("Não há o que abrir.", informacao)
        self.assertNotIn("<img", informacao)

    def test_so_a_volta_libera_imagem_de_fora(self):
        self.painel()
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta_viva, timeout=5)
        self.addCleanup(conexao.close)
        for caminho, libera in (("/volta", True), ("/", False)):
            conexao.request("GET", caminho, headers={"Host": self.casa.split("//")[1]})
            resposta = conexao.getresponse()
            resposta.read()
            politica = resposta.getheader("Content-Security-Policy")
            self.assertEqual("img-src 'self' data: blob: https:" in politica, libera, caminho)


class Avaliar(RespostasCase):
    def setUp(self):
        super().setUp()
        self.gh.prs[1011]["body"] += "\n## Summary\n\nTestar: /volta\n"
        self.painel()

    def test_ficou_bom_fica_guardado_e_continua_depois_de_reiniciar(self):
        status, feito = self.enviar("bom")
        self.assertEqual((status, feito["frase"]), (200, "Avaliação guardada: Ficou bom."))
        self.assertEqual(self.avisos, [])
        self.ligar_servidor(os.path.join(self.state, "conversa.py"))
        corpo = self.abrir()[2]
        self.assertIn("Avaliação guardada: Ficou bom.", corpo)
        self.assertIn('<div class="botoes"><button type="button" data-resposta="bom" aria-pressed="true">', corpo)
        self.assertIn('<p class="resposta" role="status">Avaliação guardada: Ficou bom.</p>', corpo)
        self.assertIn('<label for="ajuste-1011">O que ajustar</label><textarea id="ajuste-1011" ', corpo)

    def test_ajuste_chega_ao_chief_com_o_texto_e_a_entrega_uma_vez_so(self):
        for _ in range(2):
            status, feito = self.enviar("ajuste", "o botão\nficou <b>pequeno</b>")
            self.assertEqual((status, feito["frase"]), (200, "Ajuste enviado: o botão ficou <b>pequeno</b>"))
        self.crew.module("crew_volta_respostas").rodada()
        self.assertEqual(len(self.avisos), 1)
        for parte in ("o botão ficou <b>pequeno</b>", "a página se atualiza sozinha", "tarefa #11", "PR #1011"):
            self.assertIn(parte, self.avisos[0])
        corpo = self.abrir()[2]
        self.assertIn("Ajuste enviado: o botão ficou &lt;b&gt;pequeno&lt;/b&gt;", corpo)
        self.assertNotIn("<b>pequeno", corpo)

    def test_trocar_a_resposta_mostra_a_nova_e_avisa_quem_recebeu_o_ajuste(self):
        self.enviar("ajuste", "maior")
        self.enviar("ajuste", "menor")
        self.assertIn("menor", self.avisos[-1])
        self.assertIn("TROCOU", self.avisos[-1])
        self.enviar("bom")
        self.assertIn("Ficou bom", self.avisos[-1])
        self.assertEqual(len(self.avisos), 3)
        corpo = self.abrir()[2]
        self.assertIn("Avaliação guardada: Ficou bom.", corpo)
        self.assertNotIn("Ajuste enviado", corpo)
        self.enviar("bom")
        self.assertEqual(len(self.avisos), 3)

    def test_chief_fora_guarda_o_ajuste_e_a_rodada_entrega_uma_vez(self):
        def caiu(*_):
            raise self.crew.Fail("tell", "sem chief")

        with mock.patch.object(self.crew, "tell_chief", caiu), mock.patch("sys.stderr"):
            status, feito = self.enviar("ajuste", "maior")
        self.assertEqual((status, feito["frase"]), (200, "Ajuste guardado, ainda a caminho do Chief: maior"))
        self.crew.module("crew_volta_respostas").rodada()
        self.crew.module("crew_volta_respostas").rodada()
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("Ajuste enviado: maior", self.abrir()[2])

    def test_decisoes_quebradas_nao_seguram_o_ajuste(self):
        with mock.patch.object(self.crew, "tell_chief", side_effect=OSError("caiu")), mock.patch("sys.stderr"):
            self.enviar("ajuste", "maior")
        parar = mock.Mock()
        parar.is_set.side_effect = [False, True]
        with mock.patch.object(self.d, "rodada", side_effect=OSError("disco")), mock.patch("sys.stderr") as erro:
            self.crew.module("crew_decisoes_servidor").girar(parar)
        self.assertEqual(len(self.avisos), 1)
        self.assertIn('"step": "decisoes"', str(erro.write.call_args_list))

    def test_ajuste_trocado_antes_de_sair_nao_vai(self):
        with mock.patch.object(self.crew, "tell_chief", side_effect=OSError("caiu")), mock.patch("sys.stderr"):
            self.enviar("ajuste", "maior")
        self.enviar("bom")
        self.crew.module("crew_volta_respostas").rodada()
        self.assertEqual(self.avisos, [])

    def test_quem_nao_e_o_dono_nao_grava_nem_chega_ao_chief(self):
        for errado in (dict(Dono=None), dict(Origin="https://mau.teste"), dict(Host="mau.teste")):
            with self.subTest(errado):
                self.assertEqual(self.enviar("ajuste", "x", **errado)[0], 403)
        self.ligar_servidor(None)
        self.assertEqual(self.enviar("ajuste", "x")[0], 409)
        self.assertEqual(self.avisos, [])
        self.assertFalse(os.path.exists(self.crew.module("crew_volta_respostas").arquivo()))

    def test_pedido_torto_e_recusado(self):
        tortos = (
            dict(resposta="talvez"),
            dict(resposta="ajuste", texto="  "),
            dict(resposta="ajuste", texto="x" * 1501),
            dict(resposta="ajuste", texto=["x"]),
            dict(resposta="bom", entrega=999),
            dict(resposta="bom", entrega=[1011]),
        )
        for torto in tortos:
            with self.subTest(torto):
                self.assertEqual(self.enviar(**torto)[0], 409)
        self.assertEqual(self.avisos, [])
        self.assertFalse(os.path.exists(self.crew.module("crew_volta_respostas").arquivo()))

    def test_ajuste_no_limite_de_letras_chega_inteiro(self):
        self.assertEqual(self.enviar("ajuste", "x" * 1500)[0], 200)
        self.assertIn("x" * 1500, self.avisos[0])

    def test_leitura_antiga_sem_numero_ainda_abre(self):
        volta = self.crew.module("crew_volta")
        dados = dict(volta.ultima_leitura(), entregas=["entrega antiga"])
        with open(volta.arquivo(), "w", encoding="utf-8") as f:
            json.dump(dados, f)
        self.assertIn("entrega antiga", self.abrir()[2])


if __name__ == "__main__":
    unittest.main()
