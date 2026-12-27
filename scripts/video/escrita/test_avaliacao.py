import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts.video.escrita import avaliacao, conferencia, neon, uso

EXEMPLO = Path(__file__).with_name("avaliacao.exemplo.json")


def exemplo():
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def entrada():
    return exemplo() | {"avaliacoes": [], "notas": []}


def comando(caminho):
    saida, erro = io.StringIO(), io.StringIO()
    with redirect_stdout(saida), redirect_stderr(erro):
        codigo = uso.main(["--avaliacao", str(caminho)])
    return codigo, saida.getvalue(), erro.getvalue()


class Avaliacao(unittest.TestCase):
    def test_exemplo_cli_e_app_identicos_sem_modelo_ou_gravacao(self):
        with (
            patch.object(neon, "perguntar", side_effect=AssertionError),
            patch("subprocess.Popen", side_effect=AssertionError),
        ):
            codigo, saida, erro = comando(EXEMPLO)
        self.assertEqual((codigo, erro), (0, ""))
        rel = avaliacao.relatorio(exemplo())
        self.assertEqual(json.loads(saida), rel)
        a, b, c = rel["pecas"]
        self.assertEqual((a["avaliacoes"][0]["nota"], a["notas"][0]["nota"]), (4, 3))
        self.assertEqual(b["notas"], [])
        self.assertIsNone(c["avaliacoes"][0]["nota"])
        self.assertEqual(rel["vencidas"], exemplo()["notas"][1:])

    def test_zero_nao_e_ausencia_nota_do_dono_editavel_sem_mudar_opcoes(self):
        dados = exemplo()
        for nota in (*range(6), None):
            outro = avaliacao.anotar(dados, "a1", "gancho", nota)
            rel = avaliacao.relatorio(outro)
            self.assertEqual(len(rel["pecas"][0]["notas"]), 1)
            self.assertEqual(rel["pecas"][0]["notas"][0]["nota"], nota)
            self.assertEqual([p["texto"] for p in rel["pecas"]], [p["texto"] for p in dados["pecas"]])
            self.assertEqual(rel["pecas"][0]["avaliacoes"][0]["nota"], 4)
            self.assertNotIn("media", rel)
            self.assertNotIn("decisao", rel)
        self.assertEqual(dados, exemplo())

    def test_nota_fora_da_escala_ou_origem_trocada(self):
        for errado in (True, False, -1, 6, 1.5, "4"):
            with self.subTest(errado), self.assertRaises(ValueError):
                avaliacao.anotar(entrada(), "a2", "voz", errado)
        for campo, origem in (("notas", "modelo"), ("avaliacoes", "dono")):
            dados = exemplo()
            dados[campo][0]["origem"] = origem
            with self.assertRaises(ValueError):
                avaliacao.relatorio(dados)

    def test_sem_evidencia_nao_inventa_nota(self):
        for campo in ("justificativa", "alternativa", "trecho"):
            dados = exemplo()
            dados["avaliacoes"][0][campo] = " "
            with self.assertRaises(ValueError):
                avaliacao.relatorio(dados)
        dados = exemplo()
        dados["avaliacoes"][0]["trecho"] = dados["pecas"][1]["texto"]
        with self.assertRaises(ValueError):
            avaliacao.relatorio(dados)

    def test_versao_formato_regras_contexto_e_texto_exatos(self):
        for campo in ("versao", "formato", "regras", "contexto"):
            dados = exemplo()
            anterior = avaliacao.chave(dados)
            dados[campo] += "2"
            self.assertNotEqual(avaliacao.chave(dados), anterior)
            self.assertEqual(len(avaliacao.relatorio(dados)["vencidas"]), 5)
        dados = exemplo()
        dados["pecas"].append(dict(id="a4", tipo="legenda", texto="A massa descansou por meia hora."))
        antes = avaliacao.relatorio(dados)
        dados["pecas"][1]["texto"] += " "
        depois = avaliacao.relatorio(dados)
        self.assertNotEqual(antes["chave"], depois["chave"])
        self.assertEqual(len(depois["vencidas"]), 5)
        self.assertEqual(antes["pecas"][3], depois["pecas"][3])
        self.assertTrue(all(not p["avaliacoes"] and not p["notas"] for p in depois["pecas"]))

    def test_historico_parcial_nao_aplica_nota_sem_chave_ou_de_peca_removida(self):
        dados = entrada()
        dados["notas"] = [{"peca": "a1", "nota": 5}, {"peca": "apagada", "chave": "outra"}]
        self.assertEqual(avaliacao.relatorio(dados)["vencidas"], dados["notas"])
        self.assertEqual(avaliacao.relatorio(dados | {"pecas": []})["pecas"], [])
        dados["pecas"][1]["id"] = "a1"
        with self.assertRaises(ValueError):
            avaliacao.relatorio(dados)

    def test_papel_reaproveita_uma_resposta_sem_transformar_gosto_em_veto(self):
        dados = entrada()
        trecho = dados["pecas"][0]["texto"]
        motivo = dict(trecho=trecho, porque="Gancho longo", troca="O pão saiu cru.")
        resposta = dict(decisao="refaz", motivos=[motivo, motivo | {"trecho": "inexistente"}])
        dados["papel"] = resposta | {"chave": avaliacao.chave(dados)}
        with patch.object(neon, "perguntar", side_effect=AssertionError):
            rel = avaliacao.relatorio(dados)
        self.assertEqual(len(rel["pecas"]), 3)
        (item,) = rel["pecas"][0]["avaliacoes"]
        self.assertEqual((item["nota"], item["origem"], item["alternativa"]), (None, "modelo", motivo["troca"]))
        self.assertEqual(dados["papel"]["decisao"], "refaz")
        dados["contexto"] += " novo"
        self.assertFalse(avaliacao.relatorio(dados)["pecas"][0]["avaliacoes"])

    def test_nao_atribui_trecho_ambiguo_nem_pontua_so_por_passar(self):
        dados = entrada()
        dados["pecas"][1]["texto"] = dados["pecas"][0]["texto"]
        for motivos in ([], [{"trecho": "forno"}]):
            resposta = dict(decisao="passa", motivos=motivos)
            self.assertEqual(avaliacao.do_papel(dados, resposta, avaliacao.chave(dados)), [])

    def test_motivo_com_peca_explicita_so_vale_no_texto_dela(self):
        dados = entrada()
        dados["pecas"][1]["texto"] = dados["pecas"][0]["texto"]
        motivos = [dict(peca=k, trecho="pão") for k in ("a2", "a3", "desconhecida")]
        dados["papel"] = dict(decisao="refaz", motivos=motivos, chave=avaliacao.chave(dados))
        rel = avaliacao.relatorio(dados)
        self.assertEqual(rel["estado_papel"], "atual")
        self.assertEqual([len(p["avaliacoes"]) for p in rel["pecas"]], [0, 1, 0])
        del dados["papel"]["chave"]
        self.assertEqual(avaliacao.relatorio(dados)["estado_papel"], "vencido")

    def test_cache_do_check_nao_mascara_edicoes_nem_prende_notas(self):
        dados = entrada() | {"codigo": "post"}
        dados["pecas"][0]["texto"] = "The test was written by the agent."
        cache = {}
        with patch.object(conferencia, "conferir", wraps=conferencia.conferir) as conferir:
            primeiro = avaliacao.relatorio(dados, cache)
            copia = deepcopy(primeiro)
            primeiro["pecas"][0]["avaliacoes"].clear()
            self.assertEqual(avaliacao.relatorio(dados, cache), copia)
            atual = avaliacao.relatorio(avaliacao.anotar(dados, "a1", "voz", 0), cache)
            self.assertEqual(atual["pecas"][0]["notas"][0]["nota"], 0)
            self.assertTrue(any(x["origem"] == "regra" for x in atual["pecas"][0]["avaliacoes"]))
            self.assertEqual(conferir.call_count, 1)
            for k in ("regras", "contexto", "versao", "formato"):
                avaliacao.relatorio(dados | {k: "mudou"}, cache)
            dados["pecas"][0]["texto"] += "!"
            avaliacao.relatorio(dados, cache)
            self.assertEqual(conferir.call_count, 6)

    def test_erro_no_cli_nao_vaza_texto_nem_caminho(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "privado.json"
            caminho.write_text('{"pecas":"privado"}', encoding="utf-8")
            codigo, saida, erro = comando(caminho)
            self.assertEqual((codigo, saida), (2, ""))
            self.assertNotIn("privado", erro)
