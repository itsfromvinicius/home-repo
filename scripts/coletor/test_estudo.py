import hashlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from scripts.coletor import estudo, ideias


def exemplo(**campos):
    return {
        "estado": "concluido",
        "estudo": 12,
        "comparacao": 7,
        "revisao": 2,
        "pergunta": "processos",
        "antes": 8,
        "alternativa": 1,
        "carga": "sintetica_local",
        "metodo": "pares_alternados_mediana",
        "amostra": 3,
        "custo": "isolar_e_repetir",
        "limites": "sem_extrapolar_para_producao",
        "medidas": {
            "cpu_ms": [[10, 7], [13, 9], [9, 8]],
            "duracao_ms": [[15, 20], [18, 30], [20, 15]],
            "pss_kib": [[100, 103], [102, 102], [104, 100]],
        },
    } | campos


def entrada(**campos):
    dados = exemplo(**campos)
    prova = json.dumps(dados, sort_keys=True).encode()
    del dados["medidas"]
    dados["resultados"] = {
        "cpu_ms": [10, 8, "caiu"],
        "duracao_ms": [18, 20, "aumentou"],
        "pss_kib": [102, 102, "inconclusivo"],
    }
    return dados | {"sha256": hashlib.sha256(prova).hexdigest()}, prova


class Estudo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory())) / "destino"

    def enviar(self, **campos):
        return estudo.receber(self.pasta, *entrada(**campos))

    def test_somente_metadados_com_perda_empate_e_referencia(self):
        with (
            mock.patch.object(Path, "glob", side_effect=AssertionError),
            mock.patch("socket.socket.connect", side_effect=AssertionError),
        ):
            self.assertEqual(self.enviar(), "nova")
        (item,) = ideias.ler(self.pasta)
        self.assertEqual(set(item), ideias.CAMPOS)
        self.assertEqual((item["estado"], item["privacidade"]), ("nova", "perguntar"))
        self.assertIn("CPU (ms): 10 → 8 (caiu)", item["resumo"])
        self.assertIn("18 → 20 (aumentou)", item["resumo"])
        self.assertIn("102 → 102 (inconclusivo)", item["resumo"])
        self.assertEqual(item["fonte"], [f"estudo:12:7:r2:sha256:{entrada()[0]['sha256']}"])

    def test_sem_prova_integra_da_mesma_revisao_nem_abre_destino(self):
        ficha, prova = entrada()
        for invalida in (None, b"", prova[:-1], entrada(revisao=3)[1], b"\xff", b"{}", prova.decode()):
            self.assertEqual(estudo.receber(self.pasta, ficha, invalida), "retida")
        medidas = exemplo()["medidas"]
        medidas["cpu_ms"][0][1] -= 1
        self.assertEqual(estudo.receber(self.pasta, ficha, entrada(medidas=medidas)[1]), "retida")
        for k in ficha:
            self.assertEqual(estudo.receber(self.pasta, {c: v for c, v in ficha.items() if c != k}, prova), "retida")
        for mudanca in ({"revisao": 1}, {"alternativa": True}, {"extra": 1}, {"estudo": 99}):
            self.assertEqual(estudo.receber(self.pasta, ficha | mudanca, prova), "retida")
        self.assertFalse(self.pasta.exists())

    def test_mesmo_com_selo_valido_nao_aceita_texto_livre_nem_valores_ambiguos(self):
        for campo in exemplo().keys() - {"medidas"}:
            for valor in (
                "pessoa@exemplo.invalid",
                "file:///privado",
                "https://exemplo.invalid",
                "conta",
                None,
                [],
                True,
            ):
                self.assertEqual(self.enviar(**{campo: valor}), "retida")
        for campos in (
            {"publico": True},
            {"estado": "parcial"},
            {"antes": 1},
            {"alternativa": 2},
            {"amostra": 5},
            {"revisao": 0},
        ):
            self.assertEqual(self.enviar(**campos), "retida")
        self.assertFalse(self.pasta.exists())

    def test_nao_confia_na_mediana_declarada_nem_em_unidade_ou_par_errado(self):
        medidas = exemplo()["medidas"]
        for invalida in (medidas | {"cpu_s": []}, {"cpu_ms": []}, None, []):
            self.assertEqual(self.enviar(medidas=invalida), "retida")
        for par in ([10], [10, 8, 1], [True, 8], [-1, 8], [0, 0], [1.5, 5], ["segredo", 2], [12, 13]):
            self.assertEqual(self.enviar(medidas=medidas | {"cpu_ms": [par] * 3}), "retida")
        ficha, prova = entrada()
        ficha["resultados"]["duracao_ms"][2] = "caiu"
        self.assertEqual(estudo.receber(self.pasta, ficha, prova), "retida")
        self.assertFalse(self.pasta.exists())

    def test_prova_com_chave_repetida_ou_campo_extra_nao_serve_mesmo_com_selo(self):
        ficha, prova = entrada()
        for prefixo in (b'{"estado": "parcial", ', b'{"conta": "x", '):
            adulterada = prefixo + prova[1:]
            ficha["sha256"] = hashlib.sha256(adulterada).hexdigest()
            self.assertEqual(estudo.receber(self.pasta, ficha, adulterada), "retida")
        self.assertFalse(self.pasta.exists())

    def test_estudo_sem_ganho_tambem_entra(self):
        medidas = {k: [[5, 6]] * 3 for k in exemplo()["medidas"]}
        ficha, prova = entrada(medidas=medidas, pergunta="aberturas")
        ficha["resultados"] = {k: [5, 6, "aumentou"] for k in medidas}
        self.assertEqual(estudo.receber(self.pasta, ficha, prova), "nova")
        self.assertEqual(ideias.ler(self.pasta)[0]["resumo"].count("aumentou"), 3)

    def test_mesma_revisao_com_nova_prova_conflita_e_correcao_nao_substitui(self):
        self.assertEqual(self.enviar(), "nova")
        antes = ideias.ler(self.pasta)
        medidas = exemplo()["medidas"]
        medidas["cpu_ms"][1][0] += 1
        self.assertEqual(self.enviar(medidas=medidas), "conflito")
        self.assertEqual(self.enviar(revisao=3, medidas=medidas), "reconciliar")
        self.assertEqual(self.enviar(revisao=1), "anterior")
        self.assertEqual(self.enviar(), "repetida")
        self.assertEqual(ideias.ler(self.pasta), antes)

    def test_outra_comparacao_e_outro_estudo_nao_colidem(self):
        self.assertEqual(self.enviar(), "nova")
        self.assertEqual(self.enviar(comparacao=8), "nova")
        self.assertEqual(self.enviar(estudo=13), "nova")
        self.assertEqual(len(ideias.ler(self.pasta)), 3)

    def test_reenvio_nao_reabre_nem_reescreve_estados(self):
        for numero, estado in enumerate(["descartada", "rascunho", "usada"], 1):
            self.assertEqual(self.enviar(estudo=numero), "nova")
            ide = ideias.ler(self.pasta)[-1]["id"]
            if estado == "usada":
                ideias.mudar_estado(self.pasta, ide, "rascunho")
            ideias.mudar_estado(self.pasta, ide, estado)
            antes = ideias.ler(self.pasta)
            self.assertEqual(self.enviar(estudo=numero), "descartada" if estado == "descartada" else "repetida")
            self.assertEqual(
                self.enviar(estudo=numero, revisao=3), "descartada" if estado == "descartada" else "reconciliar"
            )
            self.assertEqual(ideias.ler(self.pasta), antes)

    def test_envios_concorrentes_nao_duplicam(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            resultados = list(executor.map(lambda _: self.enviar(), range(12)))
        self.assertCountEqual(resultados, ["nova"] + ["repetida"] * 11)
        self.assertEqual(len(ideias.ler(self.pasta)), 1)
