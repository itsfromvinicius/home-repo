import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica.meta import avaliar, main


def hora(segundos):
    return f"2026-12-20T{10 + segundos // 3600:02}:{segundos // 60 % 60:02}:{segundos % 60:02}Z"


def tentativa(inicio=0, fim=200, **campos):
    return {"numero": 1, "criada": hora(inicio), "fim": hora(fim), "resultado": "sucesso", "custo": 1, **campos}


def item(pr, sha, *tentativas, substituido_por=None):
    return {
        "pr": pr,
        "sha": sha,
        "substituido_por": substituido_por,
        "erros_esperados": [],
        "erros_detectados": [],
        "tentativas": list(tentativas) or [tentativa()],
    }


def entrada(*serie):
    serie = list(serie) or [item(1, "a1"), item(2, "b1"), item(3, "c1")]
    prs = dict.fromkeys(um["pr"] for um in serie)
    return {
        "meta": {"nome": "ci", "medida": "tempo", "sentido": "teto", "limite": 300, "tolerancia": 10},
        "janela": {"inicio": hora(0), "fim": hora(7200)},
        "amostra_minima": 1,
        "baseline": {"casos": ["z1"], "p50": 400, "pior": 600},
        "limites": {"tentativas": 3, "prazo": "2026-12-31T00:00:00Z", "orcamento": 100},
        "estado": {"agora": "2026-12-21T00:00:00Z", "gasto": 0, "pendente": None, "bloqueio": None},
        "candidatas": [
            {"id": "cache", "hipotese": "instalar domina", "mudanca": "guardar dependências"},
            {"id": "divide", "hipotese": "teste domina", "mudanca": "dividir testes"},
        ],
        "historico": [],
        "elegiveis": [{"pr": pr, "shas": [um["sha"] for um in serie if um["pr"] == pr]} for pr in prs],
        "serie": serie,
    }


def lenta():
    return entrada(item(1, "a1", tentativa(fim=350)), item(2, "b1"))


class Veredito(unittest.TestCase):
    def test_serie_boa_atinge_e_encerra(self):
        saida = avaliar(entrada())
        self.assertEqual(saida["veredito"], "atingida")
        self.assertEqual(saida["proximo_passo"]["motivo"], "meta")
        self.assertEqual(saida["prs"], {"1": "atingida", "2": "atingida", "3": "atingida"})

    def test_teto_inclui_o_limite_e_um_sha_acima_derruba_a_pr(self):
        self.assertEqual(avaliar(entrada(item(1, "a1", tentativa(fim=300))))["veredito"], "atingida")
        saida = avaliar(entrada(item(1, "a1", tentativa(fim=301)), item(1, "a2")))
        self.assertEqual(saida["veredito"], "fora da meta")
        self.assertEqual(saida["prs"], {"1": "fora da meta"})

    def test_repeticao_soma_desde_a_primeira_tentativa_e_mostra_a_falha(self):
        saida = avaliar(entrada(item(1, "a1", tentativa(0, 100, resultado="falha"), tentativa(250, 340, numero=2))))
        self.assertEqual(saida["veredito"], "fora da meta")
        self.assertEqual(saida["numeros"]["maximo"], 340)
        self.assertEqual(saida["numeros"]["custo"], 2)
        self.assertIn("PR 1 a1: falha na tentativa 1", saida["falhas_conhecidas"])

    def test_falha_rapida_nao_e_sucesso(self):
        saida = avaliar(entrada(item(1, "a1", tentativa(fim=5, resultado="falha"))))
        self.assertEqual(saida["veredito"], "fora da meta")

    def test_tentativa_com_falha_escondida_da_serie(self):
        saida = avaliar(entrada(item(1, "a1", tentativa(100, 150, numero=2))))
        self.assertEqual(saida["veredito"], "inconclusiva")
        self.assertIn("PR 1 a1: tentativa ausente ou em conflito", saida["lacunas"])

    def test_sha_elegivel_omitido(self):
        dados = entrada()
        dados["elegiveis"][0]["shas"].append("a2")
        saida = avaliar(dados)
        self.assertEqual(saida["veredito"], "inconclusiva")
        self.assertEqual(saida["prs"]["1"], "inconclusiva")

    def test_erro_obrigatorio_nao_detectado_encerra_por_qualidade(self):
        dados = entrada()
        dados["serie"][0]["erros_esperados"] = ["E1"]
        saida = avaliar(dados)
        self.assertEqual(saida["veredito"], "em regressão")
        self.assertEqual(saida["proximo_passo"]["motivo"], "qualidade")
        self.assertIn("PR 1 a1: erro obrigatório não detectado: E1", saida["falhas_conhecidas"])

    def test_lacuna_vence_regressao_e_mantem_a_falha_visivel(self):
        saida = avaliar(entrada(item(1, "a1", tentativa(fim=900, resultado="falha", custo=None))))
        self.assertEqual(saida["veredito"], "inconclusiva")
        self.assertTrue(saida["regressoes"])
        self.assertTrue(saida["falhas_conhecidas"])
        self.assertTrue(saida["numeros"]["custo_parcial"])

    def test_pior_que_o_baseline_alem_da_tolerancia(self):
        dados = lenta()
        dados["baseline"].update(p50=200, pior=339)
        self.assertEqual(avaliar(dados)["veredito"], "em regressão")
        dados["baseline"]["pior"] = 340
        self.assertEqual(avaliar(dados)["veredito"], "fora da meta")

    def test_recaida_depois_do_sucesso(self):
        dados = entrada()
        dados["historico"] = [avaliar(dados)["registro"]]
        dados["serie"][0]["tentativas"] = [tentativa(fim=320)]
        saida = avaliar(dados)
        self.assertEqual(saida["veredito"], "em regressão")
        self.assertIn("recaída depois de atingir a meta", saida["regressoes"])
        self.assertEqual(saida["proximo_passo"]["acao"], "cache")

    def test_piso_usa_o_pior_valor_das_tentativas(self):
        dados = entrada(item(1, "a1", tentativa(), tentativa(210, 220, numero=2)))
        dados["meta"].update(medida="valor", sentido="piso", limite=99, tolerancia=0)
        dados["baseline"].update(p50=90, pior=90)
        primeira, segunda = dados["serie"][0]["tentativas"]
        primeira["valor"], segunda["valor"] = 95, 100
        self.assertEqual(avaliar(dados)["veredito"], "fora da meta")
        primeira["valor"] = 99
        self.assertEqual(avaliar(dados)["veredito"], "atingida")
        primeira["valor"] = 80
        self.assertEqual(avaliar(dados)["veredito"], "em regressão")


class Cancelamento(unittest.TestCase):
    def dados(self):
        velho = item(1, "a1", tentativa(fim=60, resultado="cancelada"), substituido_por="a2")
        return entrada(velho, item(1, "a2", tentativa(inicio=50, fim=200)))

    def test_substituicao_comprovada_sai_da_conta_e_aparece(self):
        saida = avaliar(self.dados())
        self.assertEqual(saida["veredito"], "atingida")
        self.assertEqual(saida["numeros"]["cancelamentos"], 1)
        self.assertEqual(saida["numeros"]["cancelamentos_excluidos"], 1)
        self.assertEqual(saida["numeros"]["maximo"], 150)

    def test_substituicao_sem_prova_fica_inconclusiva(self):
        depois = self.dados()
        depois["serie"][1]["tentativas"] = [tentativa(inicio=90, fim=200)]
        sem_nome = self.dados()
        sem_nome["serie"][0]["substituido_por"] = None
        ordem = self.dados()
        ordem["elegiveis"][0]["shas"] = ["a2", "a1"]
        for dados in (depois, sem_nome, ordem):
            self.assertEqual(avaliar(dados)["veredito"], "inconclusiva")


class Lacunas(unittest.TestCase):
    def test_dado_ruim_nunca_vira_atingida(self):
        casos = {
            "horários invertidos": lambda d: d["serie"][0]["tentativas"][0].update(criada=hora(500)),
            "fora da janela": lambda d: d["janela"].update(fim=hora(100)),
            "sem fim": lambda d: d["serie"][0]["tentativas"][0].update(fim=None),
            "amostra pequena": lambda d: d.update(amostra_minima=4),
            "ainda não fechou": lambda d: d["estado"].update(agora=hora(3600)),
            "caso do baseline": lambda d: d["baseline"].update(casos=["a1"]),
            "elegível ausente": lambda d: d["serie"].pop(),
            "sem ser elegível": lambda d: d["elegiveis"].pop(),
            "dois registros": lambda d: d["serie"].append(item(1, "a1", tentativa(fim=100))),
            "em conflito": lambda d: d["serie"][0]["tentativas"].append(tentativa(fim=100)),
            "sem tentativa": lambda d: d["serie"][0].update(tentativas=[]),
            "campo faltando": lambda d: d["meta"].pop("tolerancia"),
            "campo desconhecido": lambda d: d.update(padrao=1),
            "valor inválido": lambda d: d["meta"].update(limite=True),
            "só aceita teto": lambda d: d["meta"].update(sentido="piso"),
            "depois do começo": lambda d: d["janela"].update(fim=hora(0)),
            "id repetido": lambda d: d["candidatas"].append(d["candidatas"][0]),
        }
        for motivo, estragar in casos.items():
            with self.subTest(motivo):
                dados = copy.deepcopy(entrada())
                estragar(dados)
                saida = avaliar(dados)
                self.assertEqual(saida["veredito"], "inconclusiva")
                self.assertTrue(any(motivo in falta for falta in saida["lacunas"]), saida["lacunas"])

    def test_entrada_quebrada_ainda_mostra_a_falha(self):
        dados = entrada(item(1, "a1", tentativa(resultado="falha")))
        del dados["limites"]
        saida = avaliar(dados)
        self.assertIsNone(saida["registro"])
        self.assertEqual(saida["falhas_conhecidas"], ["PR 1 a1: falha na tentativa 1"])
        self.assertEqual(avaliar([])["veredito"], "inconclusiva")


class ProximoPasso(unittest.TestCase):
    def test_propoe_uma_mudanca_e_so_outra_com_dado_novo(self):
        dados = lenta()
        primeira = avaliar(dados)
        self.assertEqual(primeira["proximo_passo"]["acao"], "cache")
        self.assertEqual(primeira["proximo_passo"]["hipotese"], "instalar domina")
        dados["historico"] = [primeira["registro"]]
        dados["serie"].reverse()
        dados["serie"].append(copy.deepcopy(dados["serie"][0]))
        self.assertEqual(avaliar(dados)["proximo_passo"]["tipo"], "aguardar_dado_novo")
        dados["serie"].pop()
        dados["serie"][0]["tentativas"][0]["custo"] = 2
        self.assertEqual(avaliar(dados)["proximo_passo"]["acao"], "divide")

    def test_nao_repete_acao_pendente(self):
        dados = lenta()
        dados["estado"]["pendente"] = "cache"
        saida = avaliar(dados)
        self.assertEqual(saida["proximo_passo"]["tipo"], "aguardar_pendente")
        self.assertIsNone(saida["registro"]["acao"])

    def test_encerra_por_bloqueio_e_cada_teto(self):
        antes = {**avaliar(lenta())["registro"], "dados": "outros"}
        casos = {
            "bloqueio": lambda d: d["estado"].update(bloqueio="sem acesso"),
            "tempo": lambda d: d["limites"].update(prazo=d["estado"]["agora"]),
            "orçamento": lambda d: d["estado"].update(gasto=100),
            "tentativas": lambda d: d.update(limites={**d["limites"], "tentativas": 1}, historico=[antes]),
        }
        for nome, preparar in casos.items():
            with self.subTest(nome):
                dados = lenta()
                preparar(dados)
                passo = avaliar(dados)["proximo_passo"]
                self.assertEqual(passo["tipo"], "encerrar")
                self.assertEqual(passo["motivo"], "bloqueio" if nome == "bloqueio" else "teto")

    def test_encerrado_so_retoma_com_dado_novo(self):
        dados = lenta()
        dados["estado"]["bloqueio"] = "sem acesso"
        dados["historico"] = [avaliar(dados)["registro"]]
        dados["estado"]["bloqueio"] = None
        self.assertEqual(avaliar(dados)["proximo_passo"]["tipo"], "aguardar_dado_novo")
        dados["serie"][0]["tentativas"][0]["custo"] = 2
        self.assertEqual(avaliar(dados)["proximo_passo"]["tipo"], "propor")

    def test_sem_hipotese_nova_bloqueia(self):
        dados = lenta()
        dados["candidatas"] = []
        self.assertEqual(avaliar(dados)["proximo_passo"]["motivo"], "bloqueio")

    def test_baseline_e_fixo(self):
        dados = lenta()
        dados["historico"] = [avaliar(dados)["registro"]]
        dados["baseline"]["pior"] = 900
        saida = avaliar(dados)
        self.assertEqual(saida["veredito"], "inconclusiva")
        self.assertEqual(saida["proximo_passo"]["tipo"], "completar_dados")


class Comando(unittest.TestCase):
    def rodar(self, conteudo, *extra):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "serie.json"
            arquivo.write_text(conteudo, encoding="utf-8")
            saida, erro = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
                codigo = main(["--entrada", str(arquivo), *extra])
            self.assertEqual([um.name for um in Path(pasta).iterdir()], ["serie.json"])
            return codigo, saida.getvalue(), erro.getvalue()

    def test_imprime_texto_e_json_sem_gravar(self):
        codigo, saida, _ = self.rodar(json.dumps(lenta()))
        self.assertEqual(codigo, 0)
        for trecho in ("Veredito: fora da meta", "p90 350 (indicador)", "Próximo passo: propor cache"):
            self.assertIn(trecho, saida)
        _, saida, _ = self.rodar(json.dumps(lenta()), "--json")
        self.assertEqual(json.loads(saida)["veredito"], "fora da meta")

    def test_recusa_json_que_esconderia_dado(self):
        for conteudo in ('{"serie": [], "serie": []}', '{"meta": NaN}', "{"):
            codigo, saida, erro = self.rodar(conteudo)
            self.assertEqual((codigo, saida), (1, ""))
            self.assertIn("não li a entrada", erro)


if __name__ == "__main__":
    unittest.main()
