import email.message
import http.client
import io
import unittest
import urllib.request
import urllib.response
from types import SimpleNamespace
from unittest import mock

from scripts.radar import rede

INICIO = "https://a.test/feed"


class Saltos(unittest.TestCase):
    def pedir(self, destino, endereco="192.0.2.10"):
        visitados = []

        def responder(_, pedido):
            visitados.append(pedido.full_url)
            cabecalhos, codigo = email.message.Message(), 200
            if pedido.full_url == INICIO:
                cabecalhos["Location"], codigo = destino, 302
            resposta = urllib.response.addinfourl(io.BytesIO(b"corpo"), cabecalhos, pedido.full_url, codigo)
            resposta.msg = "x"
            return resposta

        enderecos = [(2, 1, 6, "", (endereco, 443))]
        with mock.patch.object(urllib.request.HTTPSHandler, "https_open", responder), \
                mock.patch.object(urllib.request.HTTPHandler, "http_open", responder), \
                mock.patch("socket.getaddrinfo", return_value=enderecos), \
                mock.patch("ipaddress.ip_address", lambda ip: SimpleNamespace(is_global=ip != "127.0.0.1")):
            try:
                corpo = rede.baixar(INICIO)[0]
            except rede.Falhou:
                corpo = None
        return corpo, visitados

    def test_segue_no_host_da_fonte(self):
        self.assertEqual(self.pedir("https://a.test/novo"), ("corpo", [INICIO, "https://a.test/novo"]))

    def test_recusa_outro_host_http_e_ip_local(self):
        for destino in ("https://mau.test/x", "http://a.test/x", "https://127.0.0.1/x", "http://127.0.0.1:9227/x"):
            with self.subTest(destino=destino):
                self.assertEqual(self.pedir(destino), (None, [INICIO]))

    def test_recusa_host_da_lista_que_aponta_para_a_propria_maquina(self):
        self.assertEqual(self.pedir("https://a.test/novo", endereco="127.0.0.1"), (None, []))

    def test_resposta_cortada_vira_falha(self):
        with mock.patch.object(rede, "_abrir", side_effect=http.client.IncompleteRead(b"")), \
                self.assertRaises(rede.Falhou):
            rede.baixar(INICIO)
