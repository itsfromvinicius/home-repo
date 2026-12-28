import contextlib
import copy
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import meta_entrada
from scripts.fabrica.meta import avaliar, main, texto
from scripts.fabrica.test_meta import entrada, hora, item, lenta, tentativa
from scripts.freios.instalar import Falha

DOC = Path(__file__).resolve().parents[2] / "docs" / "fabrica-meta.md"


def piso(*valores, **baseline):
    tentativas = [tentativa(n * 10, n * 10 + 5, numero=n + 1, valor=valor) for n, valor in enumerate(valores)]
    dados = entrada(item(1, "a1", *tentativas))
    dados["meta"].update(medida="valor", sentido="piso", limite=99, tolerancia=1)
    dados["baseline"].update({"p50": 99, "pior": 99, **baseline})
    return dados


def cancelada(**campos):
    return tentativa(**{"fim": 60, "resultado": "cancelada", **campos})


def trocada(velha=None, nova=None, alvo="a2"):
    velho = item(1, "a1", velha or cancelada(), substituido_por=alvo)
    return entrada(velho, item(1, "a2", nova or tentativa(50, 200)))


class Valor(unittest.TestCase):
    def test_piso_acima_do_limite_atinge_e_a_tolerancia_vale_para_baixo(self):
        self.assertEqual(avaliar(piso(100))["veredito"], "atingida")
        self.assertEqual(avaliar(piso(98))["veredito"], "fora da meta")
        self.assertEqual(avaliar(piso(97.9))["veredito"], "em regressão")

    def test_teto_usa_o_maior_valor(self):
        dados = piso(1, 9)
        dados["meta"].update(sentido="teto", limite=5)
        self.assertEqual(avaliar(dados)["numeros"]["maximo"], 9)

    def test_diz_o_que_falta(self):
        for dados, falta in ((piso(100, None), "sem valor"), (entrada(), "sem duração")):
            dados["serie"][0]["tentativas"][-1].update(fim=None)
            self.assertIn(f"PR 1 a1: {falta}", avaliar(dados)["lacunas"])
        dados = piso(100)
        dados["serie"][0]["tentativas"] = []
        self.assertIn("PR 1 a1: sem valor", avaliar(dados)["lacunas"])


class Horarios(unittest.TestCase):
    def test_instantes_iguais_e_bordas_da_janela_valem(self):
        dados = entrada(item(1, "a1", tentativa(100, 100), tentativa(100, 100, numero=2)))
        dados["janela"].update(inicio=hora(100), fim=hora(101))
        self.assertEqual(avaliar(dados)["veredito"], "atingida")
        dados["janela"].update(inicio=hora(0), fim=hora(100))
        dados["estado"]["agora"] = hora(100)
        self.assertEqual(avaliar(dados)["veredito"], "atingida")

    def test_cada_ordem_errada(self):
        casos = {
            "horários invertidos": [tentativa(100, 200), tentativa(50, 250, numero=2)],
            "fora da janela": [tentativa(0, 8000)],
        }
        for motivo, tentativas in casos.items():
            saida = avaliar(entrada(item(1, "a1", *tentativas)))
            self.assertTrue(any(motivo in falta for falta in saida["lacunas"]), saida["lacunas"])
        dados = entrada()
        dados["janela"]["inicio"] = hora(1)
        self.assertEqual(avaliar(dados)["veredito"], "inconclusiva")

    def test_duracao_negativa_nao_entra_nas_contas(self):
        saida = avaliar(entrada(item(1, "a1", tentativa(100, 99)), item(2, "b1")))
        self.assertEqual(saida["numeros"]["minimo"], 200)


class Repeticao(unittest.TestCase):
    def test_vale_o_resultado_da_ultima_tentativa(self):
        falhou = tentativa(0, 50, resultado="falha")
        passou = tentativa(60, 100, numero=2)
        self.assertEqual(avaliar(entrada(item(1, "a1", falhou, passou)))["veredito"], "atingida")

    def test_repeticao_ainda_rodando_fica_inconclusiva(self):
        rodando = {**tentativa(60, 100, numero=2), "fim": None, "resultado": None}
        saida = avaliar(entrada(item(1, "a1", tentativa(0, 50), rodando)))
        self.assertEqual(saida["veredito"], "inconclusiva")
        self.assertIn("PR 1 a1: sem duração", saida["lacunas"])

    def test_uma_acao_tentada_conta_uma_vez(self):
        dados = lenta()
        dados["limites"]["tentativas"] = 2
        dados["historico"] = [{**avaliar(lenta())["registro"], "dados": "outros"}]
        self.assertEqual(avaliar(dados)["proximo_passo"]["acao"], "divide")

    def test_novo_sha_nascido_antes_do_velho_nao_substitui(self):
        dados = trocada(velha=cancelada(inicio=20), nova=tentativa(10, 200))
        self.assertIn("PR 1 a1: substituição não comprovada", avaliar(dados)["lacunas"])


class Substituicao(unittest.TestCase):
    def test_bordas_do_instante_da_troca(self):
        self.assertEqual(avaliar(trocada(nova=tentativa(60, 200)))["veredito"], "atingida")
        self.assertEqual(avaliar(trocada(nova=tentativa(0, 200)))["veredito"], "inconclusiva")

    def test_compara_a_primeira_tentativa_de_cada_lado(self):
        velha = entrada(
            item(1, "a1", tentativa(0, 40), cancelada(inicio=55, fim=60, numero=2), substituido_por="a2"),
            item(1, "a2", tentativa(50, 90), tentativa(100, 200, numero=2)),
        )
        self.assertEqual(avaliar(velha)["veredito"], "atingida")

    def test_sem_prova(self):
        casos = [
            trocada(velha=tentativa(0, 60)),
            trocada(velha={**cancelada(), "fim": None}),
            trocada(alvo="nao-existe"),
            trocada(alvo="a1"),
        ]
        casos[0]["serie"][0]["tentativas"][0]["resultado"] = "falha"
        for lado in (0, 1):
            vazio = trocada()
            vazio["serie"][lado]["tentativas"] = []
            casos.append(vazio)
        outra = trocada(alvo="b1")
        outra["serie"].append(item(2, "b1", tentativa(50, 200)))
        outra["elegiveis"].append({"pr": 2, "shas": ["b1"]})
        casos.append(outra)
        for dados in casos:
            self.assertIn("PR 1 a1: substituição não comprovada", avaliar(dados)["lacunas"])

    def test_sha_substituido_nao_conta_como_recaida(self):
        dados = trocada()
        dados["historico"] = [{**avaliar(entrada())["registro"], "baseline": avaliar(dados)["registro"]["baseline"]}]
        saida = avaliar(dados)
        self.assertEqual(saida["veredito"], "atingida")
        self.assertEqual(saida["regressoes"], [])


class Elegiveis(unittest.TestCase):
    def test_sha_nao_elegivel_nao_interrompe_os_outros(self):
        dados = entrada(item(1, "a0"), item(2, "b1"))
        dados["elegiveis"][0]["shas"] = ["a9"]
        saida = avaliar(dados)
        self.assertEqual(saida["prs"], {"1": "inconclusiva", "2": "atingida"})

    def test_repetidos(self):
        pr_repetida = entrada()
        pr_repetida["elegiveis"].append({"pr": 1, "shas": []})
        sha_repetido = entrada()
        sha_repetido["elegiveis"][0]["shas"] *= 2
        for dados in (pr_repetida, sha_repetido):
            self.assertIn("elegíveis repetidos", avaliar(dados)["lacunas"])

    def test_registro_igual_repetido_nao_e_conflito(self):
        dados = entrada()
        dados["serie"] += copy.deepcopy(dados["serie"])
        self.assertEqual(avaliar(dados)["veredito"], "atingida")


class Numeros(unittest.TestCase):
    def test_percentis_cancelamentos_e_custo_completo(self):
        dados = entrada(*[item(n, f"s{n}", tentativa(0, n)) for n in range(1, 101)])
        numeros = avaliar(dados)["numeros"]
        self.assertEqual((numeros["p50"], numeros["p90"], numeros["cancelamentos"]), (50, 90, 0))
        self.assertFalse(numeros["custo_parcial"])

    def test_historico_guardado_continua_reconhecendo_os_dados(self):
        dados = entrada(item(1, "sha-ç"))
        registro = avaliar(dados)["registro"]
        dados["serie"][0] = dict(reversed(dados["serie"][0].items()))
        self.assertEqual(avaliar(dados)["registro"], registro)
        self.assertEqual((registro["dados"], len(registro["baseline"])), ("616a8f75fb51a359", 16))


class Parada(unittest.TestCase):
    def test_passar_do_teto_tambem_encerra(self):
        antes = {**avaliar(lenta())["registro"], "dados": "outros"}
        casos = [
            {"estado": {**lenta()["estado"], "gasto": 101}},
            {"limites": {**lenta()["limites"], "prazo": "2026-12-20T00:00:00Z"}},
            {"limites": {**lenta()["limites"], "tentativas": 1}, "historico": [antes, antes]},
        ]
        for mudanca in casos:
            self.assertEqual(avaliar({**lenta(), **mudanca})["proximo_passo"]["motivo"], "teto")

    def test_registro_sem_acao_nao_gasta_tentativa(self):
        dados = lenta()
        dados["limites"]["tentativas"] = 1
        dados["historico"] = [{**avaliar(lenta())["registro"], "dados": "outros", "acao": None}]
        self.assertEqual(avaliar(dados)["proximo_passo"]["tipo"], "propor")


class Entrada(unittest.TestCase):
    def test_tipos_recusados(self):
        casos = [
            ("meta", "nome", "  "),
            ("meta", "nome", 5),
            ("meta", "medida", ["tempo"]),
            ("meta", "tolerancia", -1),
            ("meta", "tolerancia", "1"),
            ("janela", "inicio", "ontem"),
            ("janela", "inicio", 3),
            ("limites", "tentativas", 0),
            ("limites", "tentativas", 1.5),
            ("baseline", "casos", []),
            ("baseline", "casos", [1]),
            ("baseline", "casos", "a1"),
        ]
        for bloco, campo, valor in casos:
            with self.subTest(campo=campo, valor=valor):
                dados = entrada()
                dados[bloco][campo] = valor
                self.assertEqual(meta_entrada.conferir(dados), [f"entrada.{bloco}.{campo}: valor inválido"])

    def test_aceita_os_minimos_e_aponta_o_lugar(self):
        dados = entrada()
        dados["meta"]["tolerancia"] = 0
        dados["limites"].update(tentativas=1, orcamento=0)
        self.assertEqual(meta_entrada.conferir(dados), [])
        dados["serie"][0]["pr"] = 0
        saida = avaliar(dados)
        self.assertEqual(saida["proximo_passo"]["detalhe"], "entrada.serie[0].pr: valor inválido")


class Regras(unittest.TestCase):
    def test_regras_entre_campos(self):
        casos = {
            "meta de tempo só aceita teto": lambda d: d["meta"].update(sentido="piso"),
            "depois do começo": lambda d: d["janela"].update(inicio=hora(10), fim=hora(5)),
            "id repetido": lambda d: d["candidatas"].append(d["candidatas"][0]),
        }
        for motivo, estragar in casos.items():
            dados = entrada()
            estragar(dados)
            achados = meta_entrada.conferir(dados)
            self.assertEqual(len(achados), 1)
            self.assertIn(motivo, achados[0])
        self.assertEqual(meta_entrada.conferir(piso(1)), [])

    def test_leitura_recusa_chave_repetida(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "serie.json"
            arquivo.write_text('{"a": 1, "b": 2}', encoding="utf-8")
            self.assertEqual(meta_entrada.ler_arquivo(arquivo), {"a": 1, "b": 2})
            arquivo.write_text('{"a": 1, "a": 2}', encoding="utf-8")
            with self.assertRaisesRegex(Falha, "chave repetida"):
                meta_entrada.ler_arquivo(arquivo)

    def test_cada_pr_tem_o_seu_resultado(self):
        for lenta_pr in (1, 2):
            serie = [item(pr, f"s{pr}", tentativa(fim=350 if pr == lenta_pr else 200)) for pr in (1, 2)]
            prs = avaliar(entrada(*serie))["prs"]
            self.assertEqual(prs[str(lenta_pr)], "fora da meta")
            self.assertEqual(prs[str(3 - lenta_pr)], "atingida")

    def test_sem_sucesso_anterior_nao_ha_recaida(self):
        dados = lenta()
        dados["historico"] = [avaliar(lenta())["registro"]]
        self.assertEqual(avaliar(dados)["regressoes"], [])


class Texto(unittest.TestCase):
    def test_comando_exige_entrada_e_escreve_acentos(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([])
        dados = lenta()
        dados["baseline"].update(p50=1, pior=1)
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "serie.json"
            arquivo.write_text(json.dumps(dados), encoding="utf-8")
            for extra in ([], ["--json"]):
                saida = io.StringIO()
                with contextlib.redirect_stdout(saida):
                    self.assertEqual(main(["--entrada", str(arquivo), *extra]), 0)
                self.assertIn('"veredito": "em regressão"', saida.getvalue())

    def test_mostra_tudo(self):
        dados = entrada(item(1, "a1", tentativa(fim=900, resultado="falha", custo=None)))
        saida = texto(avaliar(dados))
        for trecho in ("(parcial: falta dado)", "Falha conhecida: ", "Regressão: ", "Lacuna: "):
            self.assertIn(trecho, saida)
        self.assertNotIn("Hipótese", saida)
        completo = texto(avaliar(lenta()))
        self.assertNotIn("parcial", completo)
        self.assertIn("Hipótese: instalar domina", completo)
        self.assertIn('"veredito": "fora da meta"', completo)
        self.assertNotIn("Registro", texto(avaliar({})))

    def test_exemplo_da_documentacao_roda(self):
        bloco = re.search(r"```json\n(.*?)```", DOC.read_text(encoding="utf-8"), re.S).group(1)
        self.assertEqual(avaliar(json.loads(bloco))["veredito"], "fora da meta")


if __name__ == "__main__":
    unittest.main()
