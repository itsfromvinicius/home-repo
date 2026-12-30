import contextlib
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts import chave_pagina
from scripts.chave_pagina import DA_PAGINA, DO_INSTAGRAM

APP, PAGINA, CONTA_INSTAGRAM = "111", "222", "conta-falsa"
PESSOA, CHAVE, SEGREDO_DA_META = "PessoaLongaFalsa1", "PaginaLongaFalsa2", "SegredoNaRespostaDaMeta"
AGORA = 1_798_000_000
DIA = 24 * 3600


class Atendente(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        partes = urlsplit(self.path)
        consulta = {nome: valores[0] for nome, valores in parse_qs(partes.query).items()}
        codigo, corpo = self.server.mundo.responder(partes.path.strip("/"), consulta)
        corpo = corpo.encode() if isinstance(corpo, str) else json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


class Mundo:
    def __init__(self):
        comum = {"is_valid": True, "app_id": APP}
        self.fichas = {
            PESSOA: {**comum, "type": "USER", "scopes": sorted(DA_PAGINA), "expires_at": AGORA + 60 * DIA},
            CHAVE: {
                **comum,
                "type": "PAGE",
                "profile_id": PAGINA,
                "expires_at": 0,
                "data_access_expires_at": AGORA + 90 * DIA,
            },
        }
        self.contas = [{"id": "999", "access_token": "OutraPagina"}, {"id": PAGINA, "access_token": CHAVE}]
        self.quem_sou = PAGINA
        self.instagram = CONTA_INSTAGRAM
        self.quebrado = {}
        self.caminhos = []

    def responder(self, caminho, consulta):
        self.caminhos.append(caminho)
        if caminho in self.quebrado:
            return self.quebrado[caminho]
        if caminho == "debug_token":
            return 200, {"data": self.fichas[consulta["input_token"]]}
        if caminho == "me/accounts":
            return 200, {"data": self.contas}
        if caminho == "me" and consulta["access_token"] == CHAVE:
            return 200, {"id": self.quem_sou}
        if caminho == PAGINA:
            return 200, {"id": PAGINA, "instagram_business_account": {"id": "77", "username": self.instagram}}
        return 400, {"error": {"code": 100, "message": SEGREDO_DA_META}}


class TestChavePagina(unittest.TestCase):
    def setUp(self):
        self.mundo = Mundo()
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Atendente)
        servidor.mundo = self.mundo
        threading.Thread(target=servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.grafo = f"http://127.0.0.1:{servidor.server_port}"
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.pagina = self.pasta / "facebook-pagina/pagina.json"
        self.instagram = self.pasta / "instagram-apagar/acesso.json"
        self.pagina.parent.mkdir()
        self.pagina.write_text('{"token": "antiga"}')
        self.contas = self.pasta / "apagador/contas.json"
        self.contas.parent.mkdir()
        self.contas.write_text(json.dumps({"app": APP, "pagina": PAGINA, "instagram": CONTA_INSTAGRAM}))
        self.contas.chmod(0o600)

    def rodar(self, escrito=PESSOA + "\n", instagram=False):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = chave_pagina.rodar(escrito, instagram, chave_pagina.Ambiente(self.pasta, self.grafo, AGORA))
        for segredo in (PESSOA, CHAVE, SEGREDO_DA_META, "OutraPagina"):
            self.assertNotIn(segredo, saida.getvalue())
        return codigo, saida.getvalue()

    def recusa(self, trecho, **como):
        codigo, dito = self.rodar(**como)
        self.assertEqual(codigo, 1)
        self.assertIn(trecho, dito)
        self.assertEqual(json.loads(self.pagina.read_text()), {"token": "antiga"})
        self.assertFalse(self.instagram.exists())

    def test_guarda_a_chave_da_pagina_e_so_ela(self):
        self.assertEqual(self.rodar(), (0, "Página: deu certo\n"))
        guardada = json.loads(self.pagina.read_text())
        self.assertEqual(guardada, {"pagina": PAGINA, "token": CHAVE, "vence_em": "2027-03-23"})
        self.assertEqual(self.pagina.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.instagram.exists())
        self.assertNotIn(PAGINA, self.mundo.caminhos)

    def test_chave_da_pessoa_que_nao_serve(self):
        casos = {
            "chave inválida": {"is_valid": False},
            "outro app": {"app_id": "1"},
            "não é chave de pessoa": {"type": "PAGE"},
            "falta permissão pages_manage_posts": {"scopes": ["pages_show_list", "pages_read_engagement"]},
            "falta estender": {"expires_at": AGORA + 3600},
        }
        certa = self.mundo.fichas[PESSOA]
        for trecho, troca in casos.items():
            with self.subTest(trecho):
                self.mundo.fichas[PESSOA] = {**certa, **troca}
                self.recusa(trecho)

    def test_chave_da_pessoa_que_nunca_vence_serve(self):
        self.mundo.fichas[PESSOA]["expires_at"] = 0
        self.assertEqual(self.rodar(), (0, "Página: deu certo\n"))

    def test_chave_da_pagina_que_nao_serve(self):
        casos = (
            ("é de outra Página", {"profile_id": "999"}),
            ("é de outra Página", {"type": "USER"}),
            ("tem data para vencer", {"expires_at": AGORA + 3600}),
        )
        certa = self.mundo.fichas[CHAVE]
        for trecho, troca in casos:
            with self.subTest(troca):
                self.mundo.fichas[CHAVE] = {**certa, **troca}
                self.recusa(trecho)
        self.mundo.fichas[CHAVE], self.mundo.quem_sou = certa, "999"
        self.recusa("abre outra conta")

    def test_sem_o_arquivo_local_das_contas(self):
        self.contas.unlink()
        self.recusa("falta o arquivo local")
        self.assertEqual(self.mundo.caminhos, [])

    def test_a_nossa_pagina_nao_veio(self):
        self.mundo.contas.pop()
        self.recusa("a nossa Página não veio")

    def test_erro_da_meta_mostra_so_o_tipo(self):
        for corpo, trecho in (
            ({"error": {"code": 190, "message": SEGREDO_DA_META}}, "recusou (400, 190)"),
            ({"error": {"code": SEGREDO_DA_META}}, "recusou (400, sem código)"),
            (SEGREDO_DA_META, "não é JSON (400)"),
        ):
            with self.subTest(trecho):
                self.mundo.quebrado["me/accounts"] = (400, corpo)
                self.recusa(trecho)
        self.mundo.quebrado["me/accounts"] = (200, {"data": [SEGREDO_DA_META]})
        self.recusa("inesperado, AttributeError")

    def test_entrada_que_nao_e_chave_nem_sai_daqui(self):
        for escrito in ("", "duas chaves", '{"token": "x"}'):
            with self.subTest(escrito):
                self.recusa("não parece uma chave", escrito=escrito)
        self.assertEqual(self.mundo.caminhos, [])

    def test_instagram_guarda_a_chave_da_pessoa(self):
        self.mundo.fichas[PESSOA]["scopes"] = sorted(DA_PAGINA | DO_INSTAGRAM)
        self.assertEqual(self.rodar(instagram=True), (0, "Página: deu certo\nInstagram: deu certo\n"))
        self.assertEqual(json.loads(self.instagram.read_text()), {"token": PESSOA})
        self.assertEqual(self.instagram.stat().st_mode & 0o777, 0o600)

    def test_falha_do_instagram_nao_trava_a_pagina(self):
        for trecho in ("falta permissão instagram_basic, instagram_manage_contents", "não é a nossa"):
            with self.subTest(trecho):
                codigo, dito = self.rodar(instagram=True)
                self.assertEqual(codigo, 3)
                self.assertIn("Página: deu certo", dito)
                self.assertIn(trecho, dito)
                self.assertEqual(json.loads(self.pagina.read_text())["token"], CHAVE)
                self.assertFalse(self.instagram.exists())
            self.mundo.fichas[PESSOA]["scopes"] = sorted(DA_PAGINA | DO_INSTAGRAM)
            self.mundo.instagram = "outra"


if __name__ == "__main__":
    unittest.main()
