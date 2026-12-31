import os
import subprocess
import unittest
from unittest.mock import patch

from scripts.fabrica import etapa
from scripts.fabrica.test_etapa import BASE, REPO, GitHub, exemplo

URL = f"https://github.com/{REPO}/issues"
MAPA = """## Destination

Algo.

## Decisions so far

<!-- o índice -->

## Not yet specified

Névoa.
"""


class Mapa(GitHub):
    def __init__(self, rotulos=("wayfinder:research",), corpo=MAPA, rotulos_do_pai=("wayfinder:map",), pai=REPO):
        super().__init__()
        self.ticket = {"title": "Quanto [mede]?", "labels": [{"name": n} for n in rotulos], "state": "open"}
        self.mapa = {
            "number": 7,
            "html_url": f"https://github.com/{pai}/issues/7",
            "body": corpo,
            "labels": [{"name": n} for n in rotulos_do_pai],
        }

    def __call__(self, caminho, metodo=None, **dados):
        if caminho == "issues/12" and not dados:
            return self.ticket
        if caminho == "issues/12/parent":
            return self.mapa
        if metodo:
            self.escritas.append((f"{metodo} {caminho}", dados))
            (self.mapa if caminho == "issues/7" else self.ticket).update(dados)
            return {}
        return super().__call__(caminho, **dados)


class PesquisaNoMapa(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, GITHUB_ACTIONS="false"))
        self.enterContext(patch.object(etapa.estado, "main"))
        self.enterContext(patch.object(etapa.subprocess, "run"))

    def publicar(self, github, item=None):
        with patch.object(etapa, "api", github):
            etapa.publicar(item or exemplo(), REPO, BASE)
        return [rota for rota, _ in github.escritas]

    def test_registra_a_resposta_no_mapa_e_so_depois_fecha_o_ticket(self):
        github = Mapa()
        rotas = self.publicar(github)
        linha = f"- [Quanto (mede)?]({URL}/12): Mede três."
        self.assertEqual(github.mapa["body"], MAPA.replace("-->\n", f"-->\n\n{linha}\n"))
        self.assertEqual((github.ticket["state"], github.ticket["state_reason"]), ("closed", "completed"))
        self.assertEqual(rotas[-3:], ["issues/12/comments", "PATCH issues/7", "PATCH issues/12"])

    def test_resumo_longo_vira_uma_linha_curta_e_pergunta_de_produto_segue_visivel(self):
        github = Mapa()
        item = exemplo(kind="product", question="Qual medida vale?")
        item["comment"] = "Primeira.\n\n" + "palavra " * 60
        self.publicar(github, item)
        (linha,) = [um for um in github.mapa["body"].splitlines() if um.startswith("- ")]
        self.assertIn("Primeira. palavra", linha)
        self.assertIn("… Pergunta em aberto: Qual medida vale?", linha)
        self.assertLess(len(linha), 360)

    def test_secao_no_fim_do_mapa_e_linha_que_ja_existe(self):
        github = Mapa(corpo=f"## Decisions so far\n\n- [a]({URL}/11): b")
        self.publicar(github)
        self.assertTrue(github.mapa["body"].endswith(f"/11): b\n- [Quanto (mede)?]({URL}/12): Mede três.\n"))
        repetido = Mapa(corpo=f"## Decisions so far\n\n- [a]({URL}/12): já")
        self.assertNotIn("PATCH issues/7", self.publicar(repetido))
        self.assertEqual(repetido.ticket["state"], "closed")

    def test_ticket_sem_pai_fica_aberto_e_outra_falha_aparece(self):
        class SemPai(Mapa):
            erro = "gh: Not Found (HTTP 404)"

            def __call__(self, caminho, metodo=None, **dados):
                if caminho == "issues/12/parent":
                    raise subprocess.CalledProcessError(1, "gh", stderr=self.erro)
                return super().__call__(caminho, metodo, **dados)

        github = SemPai()
        self.publicar(github)
        self.assertEqual(github.ticket["state"], "open")
        github = SemPai()
        github.erro = "gh: Server Error (HTTP 502)"
        with self.assertRaises(subprocess.CalledProcessError):
            self.publicar(github)

    def test_nao_fecha_o_que_nao_consegue_registrar(self):
        casos = {
            "sem tipo": Mapa(rotulos=()),
            "protótipo": Mapa(rotulos=("wayfinder:prototype",)),
            "pai não é mapa": Mapa(rotulos_do_pai=()),
            "mapa de outro repo": Mapa(pai="outro/repo"),
            "mapa sem a seção": Mapa(corpo="## Destination\n\nAlgo."),
        }
        for nome, github in casos.items():
            with self.subTest(nome=nome):
                self.assertFalse([rota for rota in self.publicar(github) if rota.startswith("PATCH")])
                self.assertEqual(github.ticket["state"], "open")
