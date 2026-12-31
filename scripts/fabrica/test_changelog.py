import contextlib
import io
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import changelog
from scripts.fabrica.__main__ import main
from scripts.freios.github_api import ErroDoGitHub

HOME = "itsfromvinicius/home-repo"
MINER = "itsfromvinicius/PerpetualMiner"


def pr(numero, mesclada, corpo="", arquivos=(), **outros):
    return {
        "number": numero,
        "title": f"PR fictícia {numero}",
        "body": corpo,
        "merged_at": mesclada,
        "updated_at": mesclada or "2026-12-27T12:00:00Z",
        "base": {"ref": outros.get("base", "main")},
        "arquivos": [{"filename": nome, "additions": mais, "deletions": menos} for nome, mais, menos in arquivos],
    }


def issue(numero, criada, e_pr=False, fechada=None):
    dados = {"number": numero, "title": f"Pedido fictício {numero}", "created_at": criada, "closed_at": fechada}
    return {**dados, "pull_request": {}} if e_pr else dados


PRS = {
    HOME: [
        pr(1, "2026-12-27T02:59:59Z", "**Categoria:** freio", [("scripts/freios/a.py", 900, 0)]),
        pr(
            2,
            "2026-12-27T03:00:00Z",
            "**Categoria:** Refatoracao\nCloses https://github.com/itsfromvinicius/home-repo/issues/10",
            [("scripts/fabrica/a.py", 30, 10), ("scripts/fabrica/test_a.py", 5, 0), ("scripts/crew.py", 3, 0)],
        ),
        pr(
            3,
            "2026-12-28T02:59:59Z",
            "Sem issue\n```\nCategoria: freio\nCloses #11\n```",
            [("scripts/video/b.py", 7, 1)],
        ),
        pr(4, "2026-12-28T03:00:00Z", "**Categoria:** freio", [("scripts/freios/a.py", 500, 0)]),
        pr(5, "2026-12-27T15:00:00Z", "**Categoria:** conserto", [("scripts/crew.py", 400, 0)], base="outra"),
        pr(6, None),
    ],
    MINER: [
        pr(7, "2026-12-27T12:00:00Z", "Categoria: conserto\nRefs #2", [("src/miner.py", 2, 2), ("uv.lock", 999, 0)])
    ],
}
PEDIDOS = {
    HOME: [
        issue(14, "2026-12-28T03:00:00Z"),
        issue(13, "2026-12-27T10:00:00Z", e_pr=True),
        issue(11, "2026-12-27T09:00:00Z"),
        issue(10, "2026-12-27T08:00:00Z"),
        issue(9, "2026-12-27T02:59:59Z"),
    ],
    MINER: [issue(2, "2026-12-27T08:00:00Z"), issue(3, "2026-12-27T08:00:00Z")],
}


class GitHubFalso:
    prs = PRS
    pedidos = PEDIDOS

    def __init__(self, env):
        self.repositorio = env["GITHUB_REPOSITORY"]

    def pedir(self, metodo, caminho, corpo=None):
        if self.repositorio not in self.prs:
            raise ErroDoGitHub(f"o GitHub respondeu 404 a {caminho}")
        partes = urlsplit(caminho)
        pagina = int(parse_qs(partes.query)["page"][0])
        itens = (self.prs if partes.path == "pulls" else self.pedidos)[self.repositorio]
        if parse_qs(partes.query)["state"] == ["open"]:
            itens = [item for item in itens if not item["closed_at"]]
        campo = "updated_at" if partes.path == "pulls" else "created_at"
        ordenados = sorted(itens, key=lambda item: item[campo], reverse=True)
        return ordenados[(pagina - 1) * 2 : pagina * 2]

    def todas(self, caminho):
        numero = int(caminho.split("/")[1])
        return next(item for item in self.prs[self.repositorio] if item["number"] == numero)["arquivos"]


def rodar(dia="2026-12-27", cliente=GitHubFalso, agora="2026-12-30T12:00:00Z"):
    saida, erros = io.StringIO(), io.StringIO()
    with (
        mock.patch.object(changelog, "Cliente", cliente),
        mock.patch.object(changelog, "POR_PAGINA", 2),
        mock.patch.object(changelog, "agora", return_value=agora),
        contextlib.redirect_stdout(saida),
        contextlib.redirect_stderr(erros),
    ):
        codigo = main(["changelog", dia])
    return codigo, saida.getvalue(), erros.getvalue()


def secao(texto, titulo):
    depois = texto.split(f"\n## {titulo}", 1)[1]
    return depois.split("\n## ", 1)[0]


class ChangelogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codigo, cls.texto, _ = rodar()

    def test_dia_vira_a_meia_noite_de_fortaleza_e_so_conta_a_main(self):
        self.assertEqual(self.codigo, 0)
        self.assertIn("3 entregas, 60 linhas (5 de teste)", self.texto)
        for fora in ("PR fictícia 1\n", "PR fictícia 4", "PR fictícia 5", "PR fictícia 6"):
            self.assertNotIn(fora, self.texto)

    def test_tres_vistas_com_tamanho_ao_lado_da_contagem(self):
        projeto = secao(self.texto, "Por projeto")
        self.assertIn("### home-repo: 2 entregas, 56 linhas (5 de teste)", projeto)
        self.assertIn("### PerpetualMiner: 1 entrega, 4 linhas (0 de teste)", projeto)
        area = secao(self.texto, "Por área")
        self.assertIn("### Fábrica: 1 entrega, 48 linhas (5 de teste)", area)
        self.assertIn("### Vídeo: 1 entrega, 8 linhas (0 de teste)", area)
        self.assertIn("### sem dado: 1 entrega, 4 linhas (0 de teste)", area)
        self.assertNotIn("## Por frente", self.texto)
        tipo = secao(self.texto, "Por tipo")
        self.assertIn("### refatoração: 1 entrega, 48 linhas", tipo)
        self.assertIn("### conserto: 1 entrega, 4 linhas", tipo)

    def test_area_e_a_de_mais_linhas_e_nao_a_de_mais_arquivos(self):
        class Misturadas(GitHubFalso):
            prs = {
                HOME: [
                    pr(
                        30,
                        "2026-12-27T12:00:00Z",
                        arquivos=[
                            ("scripts/crew.py", 1, 0),
                            ("scripts/crew_a.py", 1, 0),
                            ("scripts/crew_b.py", 3, 0),
                            ("scripts/video/a.py", 3, 0),
                            ("scripts/video/b.py", 3, 0),
                        ],
                    ),
                    pr(31, "2026-12-27T12:00:00Z", arquivos=[("README.md", 2, 0)]),
                ],
                MINER: [],
            }

        area = secao(rodar(cliente=Misturadas)[1], "Por área")
        self.assertIn("### Vídeo: 1 entrega, 11 linhas", area)
        self.assertIn("### Outros: 1 entrega, 2 linhas", area)
        self.assertNotIn("### Equipe", area)

    def test_ajuda_do_comando_usa_o_mesmo_nome_das_vistas(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), self.assertRaises(SystemExit):
            main(["--help"])
        self.assertIn("entregas do dia (Fortaleza) por projeto, área e tipo", saida.getvalue())

    def test_pr_sem_categoria_nao_ganha_tipo_de_bloco_de_codigo(self):
        tipo = secao(self.texto, "Por tipo")
        self.assertIn("### sem categoria: 1 entrega, 8 linhas (0 de teste)\n- home-repo#3 ", tipo)
        self.assertNotIn("### freio", tipo)

    def test_pedidos_sem_entrega_e_entregas_sem_pedido(self):
        pedidos = secao(self.texto, "Pedidos sem entrega")
        self.assertEqual(
            [linha.split()[1] for linha in pedidos.splitlines() if linha.startswith("- ")],
            ["PerpetualMiner#3", "home-repo#11"],
        )
        entregas = secao(self.texto, "Entregas sem pedido")
        self.assertIn("1 entrega, 8 linhas (0 de teste)\n\n- home-repo#3 ", entregas)
        self.assertNotIn("home-repo#2", entregas)

    def test_pedido_fechado_depois_do_dia_continua_na_lista_daquele_dia(self):
        class FechadosDepois(GitHubFalso):
            pedidos = {
                HOME: [
                    issue(20, "2026-12-27T08:00:00Z", fechada="2026-12-28T02:59:59Z"),
                    issue(21, "2026-12-27T03:00:00Z", fechada="2026-12-28T03:00:00Z"),
                    issue(22, "2026-12-27T08:00:00Z", fechada="2026-12-30T12:00:00Z"),
                ],
                MINER: [],
            }

        pedidos = secao(rodar(cliente=FechadosDepois)[1], "Pedidos sem entrega")
        self.assertIn(": 2 pedidos\n", pedidos)
        self.assertIn("home-repo#21 ", pedidos)
        self.assertIn("home-repo#22 ", pedidos)

    def test_parte_de_e_recorte_de_ligam_a_entrega_ao_pedido(self):
        corpos = (
            "## Summary\n\nRecorte de #810. Só orientação.\n\nSem issue",
            "**Parte de:** https://github.com/itsfromvinicius/home-repo/issues/811",
            "- parte de itsfromvinicius/PerpetualMiner#812",
        )

        class Recortes(GitHubFalso):
            prs = {HOME: [pr(n, "2026-12-27T12:00:00Z", corpo) for n, corpo in enumerate(corpos, 1)], MINER: []}
            pedidos = {
                HOME: [issue(810, "2026-12-27T08:00:00Z"), issue(811, "2026-12-27T08:00:00Z")],
                MINER: [issue(812, "2026-12-27T08:00:00Z")],
            }

        texto = rodar(cliente=Recortes)[1]
        self.assertIn(": 0 pedidos\n", secao(texto, "Pedidos sem entrega"))
        self.assertIn("0 entregas", secao(texto, "Entregas sem pedido"))

    def test_parte_de_no_meio_da_frase_nao_liga_pedido(self):
        class Prosa(GitHubFalso):
            prs = {HOME: [pr(1, "2026-12-27T12:00:00Z", "A maior parte de #810 ficou fora.")], MINER: []}
            pedidos = {HOME: [issue(810, "2026-12-27T08:00:00Z")], MINER: []}

        texto = rodar(cliente=Prosa)[1]
        self.assertIn("home-repo#810 ", secao(texto, "Pedidos sem entrega"))
        self.assertIn("home-repo#1 ", secao(texto, "Entregas sem pedido"))

    def test_estados_sem_prova_e_repo_ilegivel_nao_viram_zero(self):
        self.assertIn("Instalado: sem dado. Usado: sem dado. Efeito: sem dado.", self.texto)
        self.assertIn("Nova-AI: sem leitura (o GitHub respondeu 404", self.texto)
        self.assertNotIn("### Nova-AI", self.texto)

    def test_mesma_entrada_mesma_saida_em_qualquer_ordem(self):
        class Invertido(GitHubFalso):
            prs = {repo: list(reversed(itens)) for repo, itens in PRS.items()}
            pedidos = {repo: list(reversed(itens)) for repo, itens in PEDIDOS.items()}

        self.assertEqual(rodar(cliente=Invertido)[1], self.texto)

    def test_lista_de_arquivos_cortada_nao_vira_tamanho_menor(self):
        with mock.patch.object(changelog, "TETO_DE_ARQUIVOS", 3):
            _, texto, _ = rodar()
        self.assertIn("3 entregas, 12 linhas (0 de teste), 1 sem tamanho", texto)
        self.assertIn("home-repo#2 PR fictícia 2 (sem dado)", texto)

    def test_dia_sem_nada(self):
        _, texto, _ = rodar("2026-12-20")
        self.assertIn("0 entregas", texto)
        self.assertIn("### PerpetualMiner: 0 entregas, 0 linhas", secao(texto, "Por projeto"))
        self.assertNotIn("### Nova-AI", texto)
        self.assertIn("nenhum", secao(texto, "Pedidos sem entrega"))

    def test_dia_que_nao_terminou_sai_marcado_como_parcial(self):
        aviso = "Dia ainda não terminou em Fortaleza: a contagem é parcial."
        self.assertIn(aviso, rodar(agora="2026-12-28T02:59:59Z")[1])
        self.assertNotIn(aviso, rodar(agora="2026-12-28T03:00:00Z")[1])

    def test_nenhum_repo_legivel_falha_sem_inventar_changelog(self):
        class Fora(GitHubFalso):
            prs = {}

        codigo, texto, erros = rodar(cliente=Fora)
        self.assertEqual((codigo, texto), (1, ""))
        self.assertIn("nenhum repositório", erros)


if __name__ == "__main__":
    unittest.main()
