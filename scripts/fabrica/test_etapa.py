import os
import re
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from unittest.mock import patch

from scripts.fabrica import etapa
from scripts.fabrica.test_entrega import FALSO
from scripts.fabrica.test_fluxos_dos_agentes import jobs

REPO = "dono/projeto"
BASE = "a" * 40
FONTE = "https://github.com/dono/projeto/tree/etapa/12"


def exemplo(tipo="research", **aprendizado):
    material = {
        "question": "Quanto mede?",
        "method": "Medir tamanho.",
        "commands": "wc -c exemplo",
        "data": "3 exemplo\n4 outro",
        "result": "Três bytes.",
        "limits": "Duas amostras.",
        "learning": aprendizado or {"kind": "none"},
    }
    if tipo == "prototype":
        material["html"] = "<button>Ver</button>"
    return dict(number=12, tag="step", route="requested-step", comment="Mede três.", kind=tipo, material=material)


class GitHub:
    def __init__(self):
        self.tranca = Lock()
        self.refs = {"refs/heads/main": BASE}
        self.escritas = []

    def __call__(self, caminho, **dados):
        if not dados:
            if caminho == "issues/12":
                return {"title": "Pedido", "labels": []}
            if caminho != "git/commits/" + BASE:
                raise AssertionError(caminho)
            return {"tree": {"sha": "inicial"}}
        with self.tranca:
            if caminho == "git/refs":
                if dados["ref"] in self.refs:
                    raise FileExistsError
                self.refs[dados["ref"]] = dados["sha"]
            self.escritas.append((caminho, dados))
        return {"git/trees": {"sha": "arvore"}, "git/commits": {"sha": "novo"}, "issues": {"number": 19}}.get(caminho)

    def em(self, caminho):
        return [dados for rota, dados in self.escritas if rota == caminho]


class Isolamento(unittest.TestCase):
    def setUp(self):
        self.fluxo, self.partes = jobs("explore")
        self.agente = self.partes["explore"]

    def test_so_repositorio_publico_e_texto_publico_do_lote(self):
        porta = self.partes["liberar"]
        self.assertIn("VISIBILIDADE: ${{ github.event.repository.visibility }}", porta)
        self.assertLess(porta.index('test "$VISIBILIDADE" = public'), porta.index("test_etapa.Isolamento"))
        self.assertLess(porta.index("test_etapa.Isolamento"), porta.index("scripts.fabrica.entrada lote"))
        self.assertIn('GH_TOKEN="$READ_TOKEN" python3 -m scripts.fabrica.entrada lote', porta)
        self.assertIn("name: batch\n          path: /tmp/explore/issues.json", porta)
        self.assertIn("    needs: liberar\n", self.agente)
        self.assertIn("    runs-on: ubuntu-latest\n", self.agente)
        self.assertIn("    permissions:\n      contents: read\n\n", self.agente)
        self.assertEqual(self.agente.count("actions/checkout@"), 1)
        self.assertIn("fetch-depth: 0\n          persist-credentials: false", self.agente)
        self.assertEqual(self.agente.count("actions/download-artifact@"), 1)
        self.assertIn("name: batch\n          path: /tmp/explore\n", self.agente)
        self.assertNotRegex(self.agente, r"repository:|\bref:|video-dados|persona|FREIOS_NOMES|vazamento|self-hosted")

    def test_unico_segredo_do_agente_e_o_login_do_modelo(self):
        cabecalho = self.fluxo.split("\njobs:\n")[0]
        self.assertNotIn("${{ secrets.", cabecalho)
        trecho = cabecalho.split("\nconcurrency:\n")[1] + self.agente
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}", trecho)
        self.assertEqual(len(re.findall(r"\bsecrets\b", trecho, re.I)), 1)
        self.assertNotRegex(trecho.lower(), r"github\.token|gh_token|factory_pat|github_token")
        self.assertIn("run: bash scripts/fabrica/blindar.sh", self.agente)

    def test_so_apply_publica_a_etapa(self):
        aplicar = self.partes["apply"]
        self.assertIn("needs: [liberar, explore]", aplicar)
        self.assertIn("GH_TOKEN: ${{ secrets.FACTORY_PAT }}", aplicar)
        self.assertNotIn("PLAN:", aplicar)
        self.assertIn("name: explore-plan\n          path: ${{ runner.temp }}/plan.json", self.agente)
        self.assertIn("name: explore-plan\n          path: ${{ runner.temp }}/incoming", aplicar)
        self.assertIn('python3 -m scripts.fabrica.etapa "$n"', aplicar)
        self.assertEqual(self.fluxo.count("scripts.fabrica.etapa "), 1)
        self.assertNotRegex(self.agente, r"git push|gh (issue|api|pr)")
        self.assertNotIn("explore.ts", aplicar)


class Etapa(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, GITHUB_ACTIONS="false"))
        self.github = GitHub()
        self.mudar = self.enterContext(patch.object(etapa.estado, "main"))
        self.enterContext(patch.object(etapa, "api", self.github))
        self.trava = self.enterContext(patch.object(etapa.subprocess, "run"))

    def test_pesquisa_sem_mudanca_preserva_material_e_so_cria_o_ramo(self):
        etapa.publicar(exemplo(), REPO, BASE)
        self.assertEqual(self.github.refs, {"refs/heads/main": BASE, "refs/heads/etapa/12": "novo"})
        self.assertEqual(
            self.github.em("git/commits"), [{"message": "Etapa da issue #12", "tree": "arvore", "parents": [BASE]}]
        )
        (arvore,) = self.github.em("git/trees")
        self.assertEqual(arvore["base_tree"], "inicial")
        (arquivo,) = arvore["tree"]
        self.assertEqual(arquivo["path"], "ETAPA.md")
        for chave in etapa.CAMPOS:
            self.assertIn(exemplo()["material"][chave], arquivo["content"])
        self.assertEqual(
            self.github.em("issues/12/comments"),
            [{"body": f"Mede três.\n\n{FONTE} (ETAPA.md).\n\nAprendizado: nenhuma"}],
        )
        self.assertEqual(
            [rota for rota, _ in self.github.escritas], ["git/trees", "git/commits", "git/refs", "issues/12/comments"]
        )

    def test_prototipo_com_decisao_pergunta_sem_abrir_pedido(self):
        etapa.publicar(exemplo("prototype", kind="product", question="Qual cor?"), REPO, BASE)
        arquivos = self.github.em("git/trees")[0]["tree"]
        self.assertEqual(arquivos[1]["path"], "prototipo.html")
        self.assertEqual(arquivos[1]["content"], "<button>Ver</button>")
        resposta = self.github.em("issues/12/comments")[0]["body"]
        self.assertIn("Baixe prototipo.html", resposta)
        self.assertIn("Aprendizado: Qual cor?", resposta)
        self.mudar.assert_called_once_with("issue", "12", "needs-a-human")
        self.assertFalse(self.github.em("issues"))

    def test_recusa_da_api_sem_o_ramo_exato_nao_e_repeticao(self):
        def responder(rota, **dados):
            if rota == "git/refs":
                raise subprocess.CalledProcessError(1, ["gh"])
            if rota == "git/ref/heads/etapa/12":
                return {"ref": "refs/heads/etapa/120"}
            return self.github(rota, **dados)

        with patch.object(etapa, "api", responder), self.assertRaises(subprocess.CalledProcessError):
            etapa.publicar(exemplo(), REPO, BASE)
        self.assertEqual([rota for rota, _ in self.github.escritas], ["git/trees", "git/commits"])

    def test_concorrencia_e_repeticao_nao_duplicam_o_pedido(self):
        def publicar(_):
            try:
                etapa.publicar(exemplo("benchmark", kind="technical", change="Medir bytes no guia."), REPO, BASE)
            except FileExistsError:
                return False
            return True

        with ThreadPoolExecutor(2) as dupla:
            self.assertEqual(sorted(dupla.map(publicar, [1, 2])), [False, True])
        self.assertFalse(publicar(3))
        (pedido,) = self.github.em("issues")
        self.assertEqual(
            pedido["body"], f"Medir bytes no guia.\n\nOrigem: https://github.com/dono/projeto/issues/12\nFonte: {FONTE}"
        )
        (comentario,) = self.github.em("issues/12/comments")
        self.assertIn("Aprendizado: Medir bytes no guia.", comentario["body"])
        self.assertIn("https://github.com/dono/projeto/issues/19", comentario["body"])
        self.assertFalse(self.github.em("issues/12/labels"))

    @patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_JOB="apply")
    def test_no_actions_sem_listas_confere_nomes_conteudos_e_mensagens(self):
        with patch.object(etapa, "exigir_sem_segredo", wraps=etapa.exigir_sem_segredo) as exigir:
            etapa.publicar(exemplo("prototype", kind="technical", change="Melhorar guia"), REPO, BASE)
        self.trava.assert_not_called()
        vistos = [chamada.args[1] for chamada in exigir.call_args_list]
        self.assertIn("prototipo.html", vistos)
        self.assertIn("ETAPA.md", vistos)
        self.assertIn("<button>Ver</button>", vistos)
        self.assertIn("Etapa da issue #12", vistos)
        self.assertIn(self.github.em("issues/12/comments")[0]["body"], vistos)
        self.assertIn(self.github.em("issues")[0]["body"], vistos)
        self.assertIn(self.github.em("issues")[0]["title"], vistos)

    @patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_JOB="apply")
    def test_segredo_no_material_ou_na_resposta_impede_ate_o_primeiro_objeto(self):
        for campo in [*etapa.CAMPOS, "html", "comment", "change"]:
            item = exemplo("prototype", kind="technical", change="Melhorar guia")
            destino = item if campo == "comment" else item["material"]
            if campo == "change":
                destino = destino["learning"]
            destino[campo] = FALSO
            with self.subTest(campo=campo), self.assertRaises(etapa.Recusa):
                etapa.publicar(item, REPO, BASE)
        self.assertFalse(self.github.escritas)
        self.trava.assert_not_called()

    def test_a_trava_ve_o_bruto_o_html_e_as_mensagens_antes_da_primeira_escrita(self):
        def barrar(args, **opcoes):
            self.assertTrue(opcoes["check"])
            self.assertEqual(args[1:-1], ["-m", "scripts.aprender.vazamento", "--tudo-que-sobe"])
            self.assertEqual(opcoes["env"]["GIT_EDITOR"], ":")
            bruto = Path(args[-1]).read_text()
            for parte in [
                "3 exemplo\n4 outro",
                "<button>Ver</button>",
                "Mede três.",
                "Ajustar guia",
                FONTE,
                "Etapa da issue #12",
            ]:
                self.assertIn(parte, bruto)
            raise subprocess.CalledProcessError(1, args)

        self.trava.side_effect = barrar
        with self.assertRaises(subprocess.CalledProcessError):
            etapa.publicar(exemplo("prototype", kind="technical", change="Ajustar guia"), REPO, BASE)
        self.assertFalse(self.github.escritas)

    def test_material_incompleto_ou_caminho_escolhido_pelo_agente_nao_sobe(self):
        for campo, valor in [("method", ""), ("data", " "), ("path", "scripts/a.py"), ("html", "x"), ("learning", {})]:
            item = exemplo("comparison")
            item["material"][campo] = valor
            with self.subTest(campo=campo), self.assertRaises(etapa.Recusa):
                etapa.publicar(item, REPO, BASE)
        self.assertFalse(self.github.escritas)
