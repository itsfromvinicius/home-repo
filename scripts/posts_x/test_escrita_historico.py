import json
import tempfile
import unittest
from pathlib import Path

from scripts.posts_x import escrita_historico as historico


class Historico(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name) / "posts"
        self.pasta.mkdir()
        self.coleta = self.pasta.parent / "bruto/x-medicoes.jsonl"
        self.coleta.parent.mkdir()
        self.caderno = self.pasta / "caderno.jsonl"

    def linha(self, arquivo, dados):
        with arquivo.open("a", encoding="utf-8") as saida:
            saida.write(json.dumps(dados) + "\n")

    def caso(self, numero, ano, vistas=100, respostas=3, **extra):
        idade = extra.pop("idade", 24)
        no_ar = {"id": numero, "quando": f"{ano}-05-02T10:00:00Z"}
        linha = {"post": numero, "texto": "Sample", "versao": 1, "decisao": "aprovou", "no_ar": no_ar, "imagem": False}
        self.linha(self.caderno, linha | {"acao_pedida": "respostas", "formato": "post"} | extra)
        metricas = {"visualizacoes": vistas, "respostas": respostas, "salvos": 11}
        self.linha(self.coleta, {"post": f"x:{numero}", "idade_h": idade, "marca": "24h", "metricas": metricas})

    def ler(self):
        return historico.ler(self.pasta, "a", historico.Recorte("post", False, "respostas"))

    def test_amostra_na_mesma_janela_e_acao_sem_duplicar(self):
        self.caso("a", 2025)
        self.caso("a", 2025)
        self.caso("b", 2026, 200, 0)
        self.caso("c", 2026, 300, 1)
        self.caso("d", 2026, formato="quote")
        self.caso("e", 2026, imagem=True)
        self.caso("f", 2026, acao_pedida="salvos")
        self.caso("g", 2026, idade=28)
        self.caso("h", 2026, vistas=0)
        self.caso("i", 2026, respostas=None)
        self.caso("j", 2026, decisao="recusou")
        relatorio = self.ler()
        self.assertEqual(
            relatorio["anos"],
            [
                {"ano": 2025, "amostra": 1, "observadas": 3, "vistas": 100, "por_mil": 30},
                {"ano": 2026, "amostra": 2, "observadas": 1, "vistas": 500, "por_mil": 2},
            ],
        )
        self.assertEqual(relatorio["amostra"], 3)

    def test_sem_inventar_efeito_a_partir_da_decisao(self):
        self.assertEqual(self.ler()["amostra"], 0)
        self.caso("a", 2025, acao_pedida=None)
        self.caso("b", 2026)
        self.caso("c", 2025, formato=None)
        self.linha(self.caderno, {"post": "a", "decisao": "recusou", "versao": 2})
        self.caderno.write_bytes(self.caderno.read_bytes() + b'{"post":')
        relatorio = self.ler()
        self.assertEqual([x["decisao"] for x in relatorio["escolhas"]], ["aprovou", "recusou"])
        self.assertEqual(relatorio["anos"], [])
        self.assertEqual(relatorio["amostra"], 1)
        self.assertTrue(relatorio["incompleto"])
