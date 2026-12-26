import json
import unittest
from datetime import UTC, datetime

from scripts.radar import leitores
from scripts.radar.fontes import Fonte

AGORA = datetime(2030, 5, 10, 12, 0, tzinfo=UTC)


def fonte(tipo):
    return Fonte("falsa", "Empresa", tipo, "feed", "https://exemplo.test/feed")


def mercado(ident, **campos):
    base = {"id": ident, "question": "Sai um modelo?", "outcomes": '["Yes","No"]', "outcomePrices": '["0.62","0.38"]'}
    return {**base, **campos}


class Leitores(unittest.TestCase):
    def test_rss_e_atom(self):
        rss = (
            "<rss><channel><item><title>Modelo novo</title><link>https://exemplo.test/a</link>"
            "<pubDate>Fri, 10 May 2030 09:00:00 GMT</pubDate></item></channel></rss>"
        )
        atom = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>v1.2</title><id>t:1</id>'
            '<link href="https://exemplo.test/b"/><updated>2030-05-10T10:00:00Z</updated></entry>'
            '<entry><title>v1.3-alpha.1</title><link href="https://exemplo.test/c"/>'
            "<updated>2030-05-10T11:00:00Z</updated></entry></feed>"
        )
        [um] = leitores.feed(rss, fonte("noticia"))
        self.assertEqual((um["data"], um["link"]), ("2030-05-10T09:00:00+00:00", "https://exemplo.test/a"))
        self.assertEqual([i["texto"] for i in leitores.feed(atom, fonte("release"))], ["falsa v1.2"])

    def test_pagina_so_com_data_de_publicacao(self):
        cabeca = '<meta property="og:title" content="Modelo &amp; agente"/>'
        achado = leitores.pagina(cabeca + '{"datePublished":"2030-05-10"}', "https://exemplo.test/news/x")
        self.assertEqual((achado["texto"], achado["so_dia"]), ("Modelo & agente", True))
        self.assertIsNone(leitores.pagina(cabeca, "https://exemplo.test/news/x"))

    def test_mercado_so_com_mudanca_grande(self):
        eventos = [{"markets": [
            mercado("preco", oneDayPriceChange=0.12, volume24hr=20000, volume1wk=900000),
            mercado("salto", oneDayPriceChange=0.01, volume24hr=60000, volume1wk=70000),
            mercado("parado", oneDayPriceChange=0.02, volume24hr=60000, volume1wk=900000),
            mercado("raso", oneDayPriceChange=0.5, volume24hr=100, volume1wk=100),
        ]}]
        achados = leitores.polymarket(json.dumps(eventos), None, AGORA)
        self.assertEqual([a["link"].rsplit("/", 1)[-1] for a in achados], ["preco", "salto"])
        self.assertIn('O mercado dá 62% para "Yes" às 12:00 UTC de 10/05', achados[0]["texto"])

    def test_x_so_contas_oficiais_fora_dos_salvos(self):
        def linha(secao, autor, numero):
            return json.dumps({"secao": secao, "autor": autor, "texto": "oi", "data": "2030-05-10T11:00:00Z",
                               "link": f"https://x.com/{autor}/status/{numero}"})

        corpo = "\n".join([linha("marcados", "OpenAI", 1), linha("seguindo", "OpenAI", 1),
                           linha("bookmarks", "OpenAI", 2), linha("marcados", "alguem", 3), "quebrada"])
        achados = leitores.posts_x(corpo, {"OpenAI": "OpenAI"})
        self.assertEqual({a["id"] for a in achados}, {"x:1"})
