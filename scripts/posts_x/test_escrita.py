import io
import json
import tempfile
from importlib.util import find_spec
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import __main__, escrita, fila, responder, revisar


avaliar = escrita.avaliar


def contrato(entrada, cache):
    if find_spec("scripts.video.escrita.avaliacao"):
        return avaliar(entrada | {"codigo": None}, cache)
    grupo = json.dumps([entrada["versao"], entrada["pecas"]])
    return {
        "vencidas": [],
        "pecas": [p | {"chave": f"{grupo}:{p['id']}", "avaliacoes": [], "notas": []} for p in entrada["pecas"]],
    }


class Prova(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name) / "posts"
        self.post = {
            "id": "a",
            "titulo": "O farol",
            "estado": "aprovado",
            "versoes": [
                {"n": 1, "texto": "Chuva\nLuz\nFim"},
                {"n": 2, "texto": "Névoa\nLuz\nVolte", "cta": "Volte", "texto_arte": "Farol"},
            ],
            "comentarios": [{"versao": 1, "comentario": "Mude a abertura"}],
            "opcoes": {"textos": [{"text": "Outra rota", "text2": "Outra ilha"}]},
        }
        self.gravar()
        self.pedido = {"id": "a", "versao": 2}
        self.enterContext(patch.object(escrita, "avaliar", side_effect=contrato))

    def gravar(self):
        revisar.gravar(self.pasta, {"posts": [self.post]})

    def ler(self, **campos):
        return escrita.relatorio(self.pasta, self.pedido | campos)

    def test_comparar_sem_reescrever_escolhas_ou_fila(self):
        fila_falsa = self.pasta / "fila.json"
        fila_falsa.write_bytes(b"{}")
        antes = self.ler()
        self.assertEqual(
            [p["id"] for p in antes["atual"]["pecas"]], ["titulo", "gancho", "corpo", "final", "cta", "arte"]
        )
        self.assertEqual(antes["outras"][0]["versao"], "1")
        self.assertTrue(antes["outras"][1]["versao"].startswith("opcao-"))
        self.assertEqual(antes["outras"][1]["pecas"][-1]["texto"], "Outra ilha")
        salva = self.ler(salvar={"peca": "gancho", "nota": 0, "atendida": False, "selo": antes["selo"]})
        self.assertEqual(salva["atual"]["pecas"][1]["humana"], 0)
        self.assertFalse(salva["atendida"])
        self.assertEqual(revisar.ler(self.pasta)["posts"], [self.post])
        self.assertEqual(fila_falsa.read_bytes(), b"{}")
        self.assertEqual(self.ler(), salva)

    def test_edicao_vence_nota_e_impede_escrita_de_outra_aba(self):
        gravar = {"peca": "gancho", "nota": 5, "selo": self.ler()["selo"]}
        self.ler(salvar=gravar)
        with self.assertRaises(revisar.Recusa):
            self.ler(salvar=gravar | {"nota": 2})
        self.post["versoes"].append({"n": 3, "texto": "Sol"})
        self.gravar()
        with self.assertRaises(revisar.Recusa):
            self.ler(salvar=gravar)
        nova = self.ler(versao=3)
        self.assertIsNone(nova["atual"]["pecas"][1]["humana"])
        anterior = nova["outras"][0]["pecas"]
        self.assertEqual(next(p["humana"] for p in anterior if p["id"] == "gancho"), 5)

    def test_nota_editavel_e_limites(self):
        for nota in (True, -1, 6, 2.5, "3"):
            with self.subTest(nota), self.assertRaises(revisar.Recusa):
                self.ler(salvar={"peca": "gancho", "nota": nota, "selo": self.ler()["selo"]})
        for nota in (1, 5, None):
            self.ler(salvar={"peca": "gancho", "nota": nota, "selo": self.ler()["selo"]})
            self.assertEqual(self.ler()["atual"]["pecas"][1]["humana"], nota)

    def test_nota_da_alternativa_fica_com_seu_texto(self):
        antes = self.ler()
        opcao = antes["outras"][1]["versao"]
        self.ler(salvar={"versao": opcao, "peca": "gancho", "nota": 4, "selo": antes["selo"]})
        self.post["opcoes"]["textos"].insert(0, {"text": "Mais uma opção"})
        self.gravar()
        depois = self.ler()
        self.assertIsNone(depois["outras"][1]["pecas"][0]["humana"])
        self.assertEqual(depois["outras"][2]["pecas"][0]["humana"], 4)

    def test_acao_e_resposta_do_dono_nao_alteram_a_agenda(self):
        dados = self.ler()
        salvo = self.ler(salvar={"selo": dados["selo"], "acao": "salvos", "atendida": True})
        self.assertEqual(self.ler()["historico"]["acao"], "salvos")
        self.assertIs(salvo["atendida"], True)
        with self.assertRaises(revisar.Recusa):
            self.ler(salvar={"selo": salvo["selo"], "acao": "aprovar"})
        self.assertEqual(self.ler(), salvo)
        self.assertEqual(revisar.ler(self.pasta)["posts"], [self.post])

    def test_arquivo_danificado_nao_e_substituido(self):
        arquivo = self.pasta / "revisar/escrita.json"
        arquivo.write_bytes(b"{")
        with self.assertRaises(revisar.Recusa):
            self.ler(salvar={"nota": 1})
        self.assertEqual(arquivo.read_bytes(), b"{")

    def test_cli_mostra_mesmo_relatorio(self):
        saida = io.StringIO()
        with patch.object(fila, "PASTA", self.pasta), redirect_stdout(saida):
            __main__.main(["escrita", "a"])
        self.assertEqual(json.loads(saida.getvalue()), self.ler())

    def test_so_o_texto_identico_e_o_rascunho_original(self):
        item = {"id": "a", "rascunhos": {"reply": "Uma"}}
        with patch.object(responder, "dados", return_value={"itens": [item]}):
            original = self.ler(tipo="reply", texto="Uma")
            self.assertEqual(original["outras"], [])
            for texto in ("Outra", "Várias"):
                with self.subTest(texto=texto):
                    edicao = self.ler(tipo="reply", texto=texto)
                    self.assertNotEqual(edicao["atual"]["versao"], original["atual"]["versao"])
                    self.assertEqual([v["versao"] for v in edicao["outras"]], [original["atual"]["versao"]])

    def test_reply_e_quote_separados_sem_alterar_rascunho(self):
        item = {"id": "a", "texto": "Qual?", "rascunhos": {"reply": "Uma", "quote": "Outra"}}
        with patch.object(responder, "dados", return_value={"itens": [item]}):
            original = self.ler(tipo="reply")
            self.ler(tipo="reply", salvar={"peca": "gancho", "nota": 0, "selo": original["selo"]})
            novo = self.ler(tipo="reply", texto="Editada")
            self.assertIsNone(novo["atual"]["pecas"][0]["humana"])
            self.assertEqual(novo["outras"][0]["pecas"][0]["humana"], 0)
            self.assertEqual(novo["outras"][0]["pecas"][0]["texto"], "Uma")
            self.ler(tipo="reply", texto="Editada", salvar={"peca": "gancho", "nota": 3, "selo": novo["selo"]})
            self.assertEqual(self.ler(tipo="reply")["atual"]["pecas"][0]["humana"], 0)
            self.assertIsNone(self.ler(tipo="quote")["atual"]["pecas"][0]["humana"])
            self.assertEqual(item["rascunhos"]["reply"], "Uma")
            with self.assertRaises(revisar.Recusa):
                self.ler(tipo="reply", base="Velha")
