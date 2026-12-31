import contextlib
import http.client
import io
import json
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import Mock, patch

from scripts.freios import registro_da_pr
from scripts.freios.github_api import Cliente, ErroDoGitHub, corpos_em_ordem, ler_pr
from scripts.freios.test_registro_da_pr import prova, repositorio_com_a_lista

HEAD = "c" * 40
REPO = "dono/repo"
REVISAO = f"Veredito: CLEAN\nHead: {HEAD}\nAutor: agente-a\nRevisor: agente-b\nRisco: BAIXA\n"
CORPO = f"Door: two-way\nAtenção: BAIXA\nCategoria: freio\nCloses https://github.com/{REPO}/issues/1\n"


class Servidor:
    def __init__(self, rotas):
        self.rotas = rotas
        self.pedidos = []
        servidor = self

        class Atendente(BaseHTTPRequestHandler):
            def responder(self):
                tamanho = int(self.headers.get("Content-Length") or 0)
                corpo = self.rfile.read(tamanho).decode("utf-8") if tamanho else None
                servidor.pedidos.append((self.command, self.path, corpo, self.headers.get("Authorization")))
                chave = self.path.split("?")[0]
                if chave not in servidor.rotas:
                    self.send_response(404)
                    self.end_headers()
                    return
                dados = json.dumps(servidor.rotas[chave]).encode("utf-8")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(dados)

            do_GET = do_POST = do_PATCH = responder

            def log_message(self, *argumentos):
                return None

        self.http = HTTPServer(("127.0.0.1", 0), Atendente)
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def __enter__(self):
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *erro):
        self.http.shutdown()
        self.http.server_close()


class MotivoDaRecusa(unittest.TestCase):
    def mensagem(self, codigo, corpo, cabecalhos=()):
        erro = urllib.error.HTTPError("u", codigo, "Forbidden", dict(cabecalhos), corpo)
        cliente = Cliente({"GITHUB_REPOSITORY": REPO, "GH_TOKEN": "teste"})
        with patch("urllib.request.urlopen", side_effect=erro), self.assertRaises(ErroDoGitHub) as pego:
            cliente.pedir("GET", "pulls/1")
        return str(pego.exception)

    def test_a_recusa_diz_se_foi_limite_ou_permissao_e_na_duvida_nao_diz(self):
        sem_nada, zerado = "o GitHub respondeu 403 a pulls/1", {"x-ratelimit-remaining": "0"}
        for corpo, cabecalhos, fim in (
            (b"API rate limit exceeded for user ID 1", {}, ": limite de uso"),
            (b"", zerado, ": limite de uso"),
            (b"Resource not accessible by integration", {"x-ratelimit-remaining": "9"}, ": sem permissão"),
            (b"Forbidden", {"x-ratelimit-remaining": "9"}, ""),
        ):
            with self.subTest(corpo=corpo, fim=fim):
                self.assertEqual(sem_nada + fim, self.mensagem(403, io.BytesIO(corpo), cabecalhos))

    def test_so_a_recusa_403_ganha_motivo(self):
        for codigo in (401, 404):
            with self.subTest(codigo):
                corpo = io.BytesIO(b"Resource not accessible")
                self.assertEqual(f"o GitHub respondeu {codigo} a pulls/1", self.mensagem(codigo, corpo))

    def test_corpo_ilegivel_nao_troca_o_erro(self):
        for falha in (TimeoutError(), http.client.IncompleteRead(b"")):
            with self.subTest(falha):
                corpo = io.BytesIO()
                corpo.read = Mock(side_effect=falha)
                self.assertEqual("o GitHub respondeu 403 a pulls/1", self.mensagem(403, corpo))


class Historico(unittest.TestCase):
    def test_graphql_recusa_resposta_parcial(self):
        with Servidor({"/graphql": {"data": {"repository": {}}}}) as servidor:
            cliente = Cliente({"GITHUB_API_URL": servidor.url, "GITHUB_REPOSITORY": REPO, "GH_TOKEN": "teste"})
            self.assertEqual(cliente.graphql("consulta", {"numero": 2}), {"repository": {}})
            metodo, rota, dados, autorizacao = servidor.pedidos[0]
            self.assertEqual((metodo, rota, autorizacao), ("POST", "/graphql", "Bearer teste"))
            self.assertEqual(json.loads(dados), {"query": "consulta", "variables": {"numero": 2}})
            servidor.rotas["/graphql"]["errors"] = [{"message": "sem histórico"}]
            with self.assertRaises(ErroDoGitHub):
                cliente.graphql("consulta", {})


def rotas_da_pr(arquivos, corpo=CORPO):
    return {
        f"/repos/{REPO}/pulls/7": {
            "body": corpo,
            "head": {"sha": HEAD},
            "user": {"login": "dono"},
            "created_at": "2026-03-01T00:00:00Z",
            "base": {"ref": "main"},
        },
        f"/repos/{REPO}/issues/7/comments": [
            {"body": REVISAO, "author_association": "OWNER", "created_at": "2026-01-02T00:00:00Z"},
            {"body": "fingi ser revisão", "author_association": "NONE", "created_at": "2026-01-03T00:00:00Z"},
        ],
        f"/repos/{REPO}/pulls/7/reviews": [],
        f"/repos/{REPO}/pulls/7/files": arquivos,
    }


def ambiente(servidor, **extra):
    return {
        "GITHUB_API_URL": servidor.url,
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_TOKEN": "segredo",
        "PR": "7",
        "HEAD": HEAD,
        **extra,
    }


def rodar_main(env):
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        codigo = registro_da_pr.main(env)
    return codigo, saida.getvalue()


class LeituraDoGitHub(unittest.TestCase):
    def test_le_corpo_head_autor_arquivos_e_so_registros_de_quem_pode(self):
        arquivos = [{"filename": "novo.py", "previous_filename": "velho.py"}]
        with Servidor(rotas_da_pr(arquivos)) as servidor:
            pr = ler_pr(Cliente(ambiente(servidor)), "7")
        self.assertEqual(pr["head"], HEAD)
        self.assertEqual(pr["autor"], "dono")
        self.assertEqual(pr["registros"], [REVISAO])
        self.assertEqual(pr["arquivos"], ["novo.py", "velho.py"])
        self.assertEqual(pr["criada"], "2026-03-01T00:00:00Z")
        self.assertEqual(pr["base"], "main")

    def test_manda_o_token_como_bearer(self):
        with Servidor(rotas_da_pr([])) as servidor:
            ler_pr(Cliente(ambiente(servidor)), "7")
        self.assertTrue(all(pedido[3] == "Bearer segredo" for pedido in servidor.pedidos))

    def test_erro_http_vira_erro_do_github(self):
        with Servidor({}) as servidor:
            with self.assertRaisesRegex(ErroDoGitHub, "404"):
                Cliente(ambiente(servidor)).pedir("GET", "pulls/7")

    def test_registros_em_ordem_de_data(self):
        registros = [
            {"body": "depois", "author_association": "OWNER", "created_at": "2026-02-01"},
            {"body": "antes", "author_association": "MEMBER", "submitted_at": "2026-01-01"},
        ]
        self.assertEqual(corpos_em_ordem(registros), ["antes", "depois"])

    def test_comentario_nao_tem_commit_e_revisao_incompleta_nao_herda_a_ponta(self):
        dados = dict(author_association="MEMBER", body="Veredito: FINDINGS")
        comentario, incompleta, sem_data = corpos_em_ordem(
            [
                dict(dados, created_at="2026-01-01"),
                dict(dados, submitted_at="2026-01-02"),
                dict(dados, created_at="2026-01-03", commit_id=HEAD),
            ]
        )
        self.assertFalse(hasattr(comentario, "commit_id"))
        self.assertIsNone(getattr(incompleta, "commit_id", HEAD))
        self.assertEqual(getattr(sem_data, "commit_id", None), HEAD)
        self.assertFalse(hasattr(sem_data, "revisao_do_dono"))

    def test_pagina_ate_o_lote_incompleto(self):
        cheio = [{"n": i} for i in range(100)]
        chamadas = []

        class Falso(Cliente):
            def __init__(self):
                pass

            def pedir(self, metodo, caminho, corpo=None):
                chamadas.append(caminho)
                return cheio if caminho.endswith("&page=1") else [{"n": 100}]

        self.assertEqual(len(Falso().todas("x")), 101)
        self.assertEqual(len(chamadas), 2)


class MainDoRegistro(unittest.TestCase):
    def test_passa_com_a_pr_valida(self):
        with Servidor(rotas_da_pr([{"filename": "wiki/index.md"}])) as servidor:
            codigo, saida = rodar_main(ambiente(servidor))
        self.assertEqual(codigo, 0, saida)
        self.assertIn("registro da PR ok", saida)

    def test_categoria_vale_so_para_a_pr_aberta_depois_que_a_lista_chegou_a_base(self):
        sem_categoria = rotas_da_pr(
            [{"filename": "scripts/logins.py"}], CORPO.replace("Categoria: freio\n", "") + prova(HEAD)
        )
        for merge_em, codigo_esperado in (("2026-03-02T00:00:00Z", 0), ("2026-02-28T20:00:00-03:00", 1)):
            repo = repositorio_com_a_lista(merge_em)
            self.addCleanup(repo.limpar)
            with self.subTest(merge_em=merge_em), Servidor(sem_categoria) as servidor:
                codigo, saida = rodar_main(ambiente(servidor, GITHUB_WORKSPACE=str(repo.raiz)))
                self.assertEqual(codigo, codigo_esperado, saida)

    def test_falha_com_caminho_sensivel_e_corpo_baixa(self):
        with Servidor(rotas_da_pr([{"filename": ".github/workflows/freios.yml"}])) as servidor:
            codigo, saida = rodar_main(ambiente(servidor))
        self.assertEqual(codigo, 1, saida)
        self.assertIn("caminho sensível", saida)

    def test_head_que_mudou_durante_a_execucao(self):
        with Servidor(rotas_da_pr([])) as servidor:
            codigo, saida = rodar_main(ambiente(servidor, HEAD="d" * 40))
        self.assertEqual(codigo, 1)
        self.assertIn("um commit novo chegou", saida)

    def test_uso_errado_sai_com_2(self):
        codigo, saida = rodar_main({"PR": "x"})
        self.assertEqual(codigo, 2)
        self.assertIn("uso:", saida)

    def test_github_fora_do_ar_sai_com_2(self):
        with Servidor({}) as servidor:
            codigo, saida = rodar_main(ambiente(servidor))
        self.assertEqual(codigo, 2)
        self.assertIn("Não consegui ler a PR 7", saida)


if __name__ == "__main__":
    unittest.main()
