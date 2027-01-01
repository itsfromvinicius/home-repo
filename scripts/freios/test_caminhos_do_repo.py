import base64
import json
import unittest

from scripts.freios import caminhos_do_repo
from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.github_api import ErroDoGitHub, ler_pr
from scripts.freios.registro_da_pr import conferir, pr_lida
from scripts.freios.test_registro_da_pr import FECHA, HEAD, REPO, prova, revisao

LISTA = ".github/caminhos-sensiveis.json"


class Cliente:
    repositorio = REPO

    def __init__(self, na_base, falha=None, caminho="conexao/a.py"):
        self.na_base, self.falha, self.caminho, self.pedidos = na_base, falha, caminho, []

    def pedir(self, metodo, caminho, corpo=None):
        self.pedidos.append(caminho)
        if caminho == "pulls/7":
            return {
                "body": f"Categoria: recurso\nAtenção: BAIXA\n{FECHA}\n",
                "head": {"sha": HEAD},
                "base": {"ref": "principal"},
                "user": {"login": "dono"},
            }
        if caminho.startswith(f"contents/{LISTA}"):
            if self.falha or self.na_base is None:
                raise ErroDoGitHub(self.falha or f"o GitHub respondeu 404 a {caminho}")
            return {"encoding": "base64", "content": base64.b64encode(self.na_base.encode()).decode()}
        raise ErroDoGitHub(f"o GitHub respondeu 404 a {caminho}")

    def todas(self, caminho):
        if caminho.endswith("/files"):
            return [{"filename": self.caminho}]
        if caminho.endswith("/comments"):
            return [{"body": revisao(HEAD), "author_association": "OWNER"}]
        return []


def conferida(cliente, corpo=None):
    dados = ler_pr(cliente, "7")
    if corpo:
        dados["corpo"] = corpo
    return conferir(pr_lida(dados, REPO, "/nao-existe"))


class ListaDoRepo(unittest.TestCase):
    def test_caminho_da_lista_da_base_conta_como_alta(self):
        cliente = Cliente(json.dumps(["conexao/"]))
        ok, mensagem = conferida(cliente)
        self.assertFalse(ok, mensagem)
        self.assertIn("conta como ALTA, mas o corpo diz BAIXA: conexao/a.py", mensagem)
        self.assertNotIn("não se lê", mensagem)
        self.assertIn(f"contents/{LISTA}?ref=principal", cliente.pedidos)

    def test_o_minimo_comum_continua_valendo_com_lista_propria(self):
        for na_base in (json.dumps([]), json.dumps(["conexao/"]), None):
            with self.subTest(na_base=na_base):
                ok, mensagem = conferida(Cliente(na_base, caminho="AGENTS.md"))
                self.assertFalse(ok, mensagem)
                self.assertIn("conta como ALTA", mensagem)

    def test_repo_sem_lista_fica_so_com_o_minimo(self):
        ok, mensagem = conferida(Cliente(None))
        self.assertTrue(ok, mensagem)

    def test_lista_ilegivel_deixa_tudo_sensivel_e_diz_por_que(self):
        for ruim in ("{", '{"a": 1}', "[1]", '[""]'):
            with self.subTest(ruim=ruim):
                ok, mensagem = conferida(Cliente(ruim))
                self.assertFalse(ok, mensagem)
                self.assertIn(f"{LISTA} da base não se lê", mensagem)

    def test_lista_ilegivel_nao_impede_a_pr_alta_com_prova(self):
        corpo = f"Categoria: recurso\nAtenção: ALTA\n{FECHA}\n\n{prova(HEAD)}"
        ok, mensagem = conferida(Cliente("{"), corpo)
        self.assertTrue(ok, mensagem)

    def test_falha_que_nao_e_ausencia_nao_vira_lista_vazia(self):
        for falha in ("o GitHub respondeu 500 a x", "o GitHub respondeu 403 a x: sem permissão"):
            with self.subTest(falha=falha), self.assertRaises(ErroDoGitHub):
                ler_pr(Cliente("[]", falha=falha), "7")


class Entradas(unittest.TestCase):
    def test_pasta_arquivo_e_nome_em_qualquer_pasta(self):
        lista = caminhos_do_repo.ler_lista('["conexao/", "firebase.json", "**/CLAUDE.md"]')
        casos = {
            "conexao/a/b.py": True,
            "Conexao/a.py": True,
            "outra/conexao/a.py": False,
            "firebase.json": True,
            "FIREBASE.json": True,
            "a/firebase.json": False,
            "firebase.json.bak": False,
            "CLAUDE.md": True,
            "engine/claude.md": True,
            "a/b/c/claude.md": True,
            "engine/CLAUDE.md.bak": False,
            "engine/XCLAUDE.md": False,
        }
        for caminho, esperado in casos.items():
            with self.subTest(caminho=caminho):
                self.assertEqual(caminhos_do_repo.casa(caminho, lista), esperado)

    def test_entrada_que_nunca_casaria_torna_a_lista_ilegivel(self):
        for entrada in ("/conexao/", "./conexao/", "a\\b", "lib/*.js", "**/", "**/a/b", "**/(a)/b", " a", "a "):
            with self.subTest(entrada=entrada):
                self.assertEqual(caminhos_do_repo.ler_lista(json.dumps([entrada])), caminhos_do_repo.TUDO)
        self.assertTrue(caminhos_do_repo.casa("qualquer/coisa", caminhos_do_repo.TUDO))

    def test_trecho_vazio_ou_de_pontos_torna_a_lista_ilegivel(self):
        for entrada in ("/", "//", "conexao//", "a//b", "a/../b/", "a/./b", "..", "a/..", "**/.."):
            with self.subTest(entrada=entrada):
                self.assertEqual(caminhos_do_repo.ler_lista(json.dumps([entrada])), caminhos_do_repo.TUDO)
        for entrada in (".github/", ".env", "a..b/c", "a/b/", "**/.env"):
            with self.subTest(entrada=entrada):
                self.assertEqual(caminhos_do_repo.ler_lista(json.dumps([entrada])), (entrada,))


class Leitura(unittest.TestCase):
    def test_resposta_que_nao_e_um_arquivo_em_base64_nao_se_le(self):
        conteudo = base64.b64encode(b'["a"]').decode()
        self.assertEqual(caminhos_do_repo.ler_resposta({"encoding": "base64", "content": conteudo}), ("a",))
        for dados in (
            [],
            {"encoding": "none", "content": conteudo},
            {"encoding": "a", "content": conteudo},
            {"encoding": "z"},
        ):
            with self.subTest(dados=dados):
                self.assertEqual(caminhos_do_repo.ler_resposta(dados), caminhos_do_repo.TUDO)

    def test_o_aviso_so_sai_com_a_lista_ilegivel(self):
        for lista in ((), ("**/)",), ("conexao/",)):
            self.assertEqual(caminhos_do_repo.aviso(lista), "")
        self.assertIn("não se lê", caminhos_do_repo.aviso(caminhos_do_repo.TUDO))

    def test_da_base_local_le_o_commit_e_falha_fora_de_um_repo(self):
        repo = RepositorioTemporario()
        pasta = str(repo.raiz)
        with self.assertRaisesRegex(caminhos_do_repo.ListaNaoLida, "não li"):
            caminhos_do_repo.da_base_local(pasta)
        repo.adicionar("a.md", "x\n")
        repo.commitar("início")
        self.assertEqual(caminhos_do_repo.da_base_local(pasta), ())
        repo.adicionar(LISTA, '["conexao/"]')
        repo.commitar("lista")
        self.assertEqual(caminhos_do_repo.da_base_local(pasta), ("conexao/",))


if __name__ == "__main__":
    unittest.main()
