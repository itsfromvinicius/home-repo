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
FONTE = "https://github.com/dono/projeto/blob/etapa/12/ETAPA.md"


def exemplo(tipo="research"):
    material = {
        "research": {"texto": "Nota com fonte.", "learning": {"kind": "none"}},
        "benchmark": {
            "protocol": "Medir tamanho.",
            "commands": "wc -c exemplo",
            "data": "3 exemplo\n4 outro",
            "result": "3 bytes.",
            "limits": "Duas amostras.",
            "learning": {"kind": "none"},
        },
        "prototype": {"html": "<button>Ver</button>"},
    }
    return dict(number=12, tag="step", route="requested-step", comment="Mede três.", kind=tipo, material=material[tipo])


class GitHub:
    def __init__(self):
        self.tranca = Lock()
        self.refs = {"refs/heads/main": BASE}
        self.escritas = []

    def __call__(self, caminho, **dados):
        if not dados:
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
        self.assertEqual(exemplo()["material"]["texto"], arquivo["content"])
        self.assertEqual(
            self.github.em("issues/12/comments"),
            [{"body": f"Mede três.\n\n[Pesquisa completa]({FONTE})"}],
        )
        self.assertEqual(
            [rota for rota, _ in self.github.escritas], ["git/trees", "git/commits", "git/refs", "issues/12/comments"]
        )

    def test_prototipo_so_html_com_link_e_espera_a_pessoa(self):
        item = dict(exemplo("prototype"), material={"html": "<button>Ver</button>"})
        etapa.publicar(item, REPO, BASE)
        [arquivo] = self.github.em("git/trees")[0]["tree"]
        self.assertEqual((arquivo["path"], arquivo["content"]), ("prototipo.html", item["material"]["html"]))
        [comentario] = self.github.em("issues/12/comments")
        self.assertIn("https://github.com/dono/projeto/blob/etapa/12/prototipo.html", comentario["body"])
        self.assertIn("escolha", comentario["body"])
        self.assertTrue(comentario["body"].endswith("\n\nDecisão nova: este protótipo serve ou o que muda nele?"))
        self.mudar.assert_called_once_with("issue", "12", "needs-a-human")
        self.assertFalse(self.github.em("issues/12"))

    def test_escolha_do_prototipo_vai_em_bloco_lido_por_codigo(self):
        escolha = dict(pergunta="Qual tela?", opcoes=["A", "B"], recomendada="A", motivo="cabe", se_errar="volta")
        item = dict(exemplo("prototype"), material={"html": "<button>Ver</button>", "escolha": escolha})
        etapa.publicar(item, REPO, BASE)
        [resposta, bloco] = self.github.em("issues/12/comments")
        self.assertTrue(bloco["body"].startswith("Decisão nova: Qual tela?\n"))
        self.assertNotIn("Decisão nova", resposta["body"])
        self.assertEqual(escolha, etapa.pergunta_do_dono.ler(bloco["body"]))

    def test_pedido_de_mudanca_fora_do_contrato_nao_sobe(self):
        for tipo, aprendido in (
            ("benchmark", {"kind": "technical", "change": "Duas\nlinhas."}),
            ("research", {"kind": "technical"}),
            ("prototype", {"kind": "technical", "change": "Outro pedido."}),
            ("research", {"kind": "none", "change": "Sobra."}),
        ):
            item = exemplo(tipo)
            item["material"]["learning"] = aprendido
            with self.assertRaises(etapa.Recusa):
                etapa.publicar(item, REPO, BASE)
        self.assertFalse(self.github.escritas)

    @patch.dict(os.environ, VERSOES='{"mapa:12": "' + "b" * 64 + '"}')
    def test_pergunta_de_produto_deixa_o_ticket_aberto_com_o_dono(self):
        item = exemplo()
        item["material"]["learning"] = {"kind": "product", "question": "Guardar o rascunho?"}
        with patch.object(etapa.passo_do_mapa, "concluir") as concluir:
            etapa.publicar(item, REPO, BASE)
        concluir.assert_not_called()
        [comentario] = self.github.em("issues/12/comments")
        self.assertTrue(comentario["body"].endswith("\n\nDecisão nova: Guardar o rascunho?"))
        self.assertIsNone(etapa.passo_do_mapa.resultado(REPO, 12, [dict(comentario, id=1)]))
        self.mudar.assert_called_once_with("issue", "12", "needs-a-human")

    def test_aprendizado_tecnico_abre_um_pedido_sem_etiqueta(self):
        item = exemplo("benchmark")
        item["material"]["learning"] = {"kind": "technical", "change": "Guardar a medida."}
        etapa.publicar(item, REPO, BASE)
        [pedido] = self.github.em("issues")
        self.assertTrue(pedido["body"].startswith("Guardar a medida."))
        self.assertNotIn("labels", pedido)
        resultado, aviso = self.github.em("issues/12/comments")
        self.assertIsNotNone(etapa.passo_do_mapa.resultado(REPO, 12, [dict(resultado, id=1)], "wayfinder:benchmark"))
        self.assertIn("/issues/19", aviso["body"])
        self.mudar.assert_not_called()

    @patch.dict(os.environ, VERSOES='{"mapa:12": "' + "b" * 64 + '"}')
    def test_aprendizado_tecnico_nao_impede_fechar_o_ticket_do_mapa(self):
        item = exemplo()
        item["material"]["learning"] = {"kind": "technical", "change": "Guardar a medida."}
        with patch.object(etapa.passo_do_mapa, "concluir", return_value=None) as concluir:
            etapa.publicar(item, REPO, BASE)
        concluir.assert_called_once()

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
                etapa.publicar(exemplo("benchmark"), REPO, BASE)
            except FileExistsError:
                return False
            return True

        with ThreadPoolExecutor(2) as dupla:
            self.assertEqual(sorted(dupla.map(publicar, [1, 2])), [False, True])
        self.assertFalse(publicar(3))
        self.assertFalse(self.github.em("issues"))
        (comentario,) = self.github.em("issues/12/comments")
        self.assertIn(f"[Medição completa]({FONTE})", comentario["body"])
        self.assertFalse(self.github.em("issues/12/labels"))

    @patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_JOB="apply")
    def test_no_actions_sem_listas_confere_nomes_conteudos_e_mensagens(self):
        with patch.object(etapa, "exigir_sem_segredo", wraps=etapa.exigir_sem_segredo) as exigir:
            etapa.publicar(exemplo("prototype"), REPO, BASE)
        self.trava.assert_not_called()
        vistos = [chamada.args[1] for chamada in exigir.call_args_list]
        self.assertIn("prototipo.html", vistos)
        self.assertIn("<button>Ver</button>", vistos)
        self.assertIn("Etapa da issue #12", vistos)
        self.assertIn(self.github.em("issues/12/comments")[0]["body"], vistos)

    @patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_JOB="apply")
    def test_segredo_no_material_ou_na_resposta_impede_ate_o_primeiro_objeto(self):
        for tipo in ("research", "prototype", "benchmark"):
            for campo in [*exemplo(tipo)["material"], "comment"]:
                item = exemplo(tipo)
                destino = item if campo == "comment" else item["material"]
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
            for parte in ["Mede três.", "Etapa da issue #12", esperado]:
                self.assertIn(parte, bruto)
            raise subprocess.CalledProcessError(1, args)

        self.trava.side_effect = barrar
        for tipo, esperado in (
            ("prototype", "<button>Ver</button>"),
            ("benchmark", "## Registros da medição\n\n3 exemplo\n4 outro"),
        ):
            with self.subTest(esperado=esperado), self.assertRaises(subprocess.CalledProcessError):
                etapa.publicar(exemplo(tipo), REPO, BASE)
        self.assertFalse(self.github.escritas)

    def test_contrato_de_material_exato_por_tipo(self):
        for tipo in ("research", "prototype", "benchmark"):
            item = exemplo(tipo)
            for incorreto in (
                dict(item, kind="aaa"),
                dict(item, kind="zzz"),
                dict(item, material={}),
                dict(item, material=dict(item["material"], extra="x")),
            ):
                with self.subTest(tipo=tipo), self.assertRaises(etapa.Recusa):
                    etapa.arquivos(incorreto)

    def test_resumo_no_limite_e_acima(self):
        item = dict(exemplo(), comment="x" * 800)
        self.assertTrue(etapa.resposta(item, FONTE).startswith(item["comment"]))
        for tamanho in (801, 802):
            with self.assertRaises(etapa.Recusa):
                etapa.resposta(dict(item, comment="x" * tamanho), FONTE)

    def test_material_incompleto_ou_caminho_escolhido_pelo_agente_nao_sobe(self):
        for campo, valor in [
            ("protocol", ""),
            ("data", " "),
            ("path", "scripts/a.py"),
            ("html", "x"),
            ("learning", {}),
        ]:
            item = exemplo("benchmark")
            item["material"][campo] = valor
            with self.subTest(campo=campo), self.assertRaises(etapa.Recusa):
                etapa.publicar(item, REPO, BASE)
        self.assertFalse(self.github.escritas)
