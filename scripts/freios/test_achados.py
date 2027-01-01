import json
import unittest
from unittest import mock

from scripts.freios import achados as modulo
from scripts.freios.achados import ErroDeAchado, ler_dados, linhas_dos_achados, veredito
from scripts.freios.achados_issues import abrir_issues
from scripts.freios.github_api import registro_datado
from scripts.freios.registro_da_pr import falta_da_revisao

HEAD = "a" * 40
OUTRO = "b" * 40


def dados(**trocas):
    base = {"arquivo": "a.py", "linha": 3, "oque": "quebra sem capa", "repeticao": 2, "perigo": 2, "prova": "rodei x"}
    return {**base, **trocas}


def lido(**trocas):
    return ler_dados(json.dumps([dados(**trocas)]))[0]


def registro(*itens, head=HEAD, dito=None, notas="", linhas=None):
    achados = [lido(**item) for item in itens]
    corpo = [
        "Registro de revisão independente",
        "",
        f"Veredito: {dito or veredito(achados)}",
        f"Head: {head}",
        "Autor: ana",
        "Revisor: bia",
        "Risco: BAIXA",
        *(linhas if linhas is not None else linhas_dos_achados(achados)),
        notas,
    ]
    return "\n".join(corpo)


def falta(*registros):
    return falta_da_revisao(list(registros), HEAD, "dono")


class Conta(unittest.TestCase):
    def test_nota_4_passa_e_nota_5_reprova(self):
        self.assertEqual(veredito([lido(repeticao=2, perigo=2)]), "CLEAN")
        self.assertEqual(veredito([lido(repeticao=5, perigo=1)]), "FINDINGS")

    def test_perigo_5_conserta_mesmo_sem_repeticao(self):
        self.assertEqual(veredito([lido(repeticao=0, perigo=5)]), "FINDINGS")
        self.assertEqual(veredito([lido(repeticao=0, perigo=4)]), "CLEAN")

    def test_campo_faltando_fora_da_faixa_ou_sem_prova_e_recusado(self):
        sem_prova = dados()
        del sem_prova["prova"]
        for ruim in (
            sem_prova,
            dados(prova=" "),
            dados(repeticao=6),
            dados(perigo=0),
            dados(nota=1),
            dados(perigo="2"),
        ):
            with self.subTest(ruim=ruim), self.assertRaises(ErroDeAchado):
                ler_dados(json.dumps([ruim]))


class Registro(unittest.TestCase):
    def test_registro_certo_passa(self):
        self.assertIsNone(falta(registro()))
        self.assertIsNone(falta(registro({})))

    def test_conta_errada(self):
        errado = registro({}).replace("Nota: 4", "Nota: 3")
        self.assertIn("conta errada", falta(errado))

    def test_clean_escrito_por_cima_de_achado_de_5_para_cima(self):
        self.assertIn("a conta dos achados dá FINDINGS", falta(registro({"repeticao": 3}, dito="CLEAN")))

    def test_contagem_errada_ou_ausente(self):
        self.assertIn("lista 1", falta(registro({}).replace("Achados: 1", "Achados: 0")))
        self.assertIn("lista 0", falta(registro(linhas=["Achados: 1"])))

    def test_campo_apagado_na_linha(self):
        self.assertIn("fora do formato", falta(registro({}).replace(" | Prova: rodei x", "")))

    def test_achado_so_no_texto(self):
        for notas in (
            "**Baixo:** corta no meio",
            "Médio, não segura: falta",
            "- Um ponto segura: some",
            "Isto bloqueia o merge",
        ):
            with self.subTest(notas=notas):
                self.assertIn("fora da lista", falta(registro(notas=notas)))

    def test_resultado_de_prova_e_frase_negada_nao_sao_achado(self):
        for notas in (
            "- Comando: python3 -m unittest | a falha não bloqueia a PR",
            "- Comando: x | isto bloqueia o merge: nada",
            "- Só depois do merge: ver se isto segura o merge",
            "A falha não bloqueia a PR.",
            "Isto não segura o merge.",
        ):
            with self.subTest(notas=notas):
                self.assertIsNone(falta(registro(notas=notas)))

    def test_frase_comum_nas_notas_nao_reprova(self):
        notas = "Quem espera a cota não segura a fila.\nO ponto baixo da revisão anterior foi resolvido."
        self.assertIsNone(falta(registro(notas=notas)))

    def test_um_segundo_registro_limpo_nao_esconde_o_errado(self):
        self.assertIsNotNone(falta(registro({"repeticao": 3}, dito="CLEAN"), registro()))

    def test_baixar_a_nota_com_a_mesma_prova_reprova_e_com_prova_nova_passa(self):
        antigo = registro({"repeticao": 3}, head=OUTRO)
        self.assertIn("rebaixar", falta(antigo, registro({"repeticao": 1})))
        self.assertIsNone(falta(antigo, registro({"repeticao": 1, "prova": "só com duas threads"})))


class Seguranca(unittest.TestCase):
    def test_o_registro_publico_so_leva_repeticao_perigo_e_nota(self):
        marcado = {"seguranca": True, "arquivo": "cofre.py", "linha": 91, "oque": "entra sem login", "prova": "curl x"}
        por_palavra = {"arquivo": "cofre.py", "linha": 91, "oque": "o token vai no log", "prova": "curl x"}
        for trocas in (marcado, por_palavra):
            with self.subTest(trocas=trocas):
                corpo = registro({**trocas, "repeticao": 2, "perigo": 4})
                for detalhe in ("cofre.py", "91", trocas["oque"], "curl x"):
                    self.assertNotIn(detalhe, "\n".join(corpo.split("Achados:")[1:]))
                self.assertIn("- Achado 1: segurança | Repetição: 2 | Perigo: 4 | Nota: 8", corpo)
                self.assertIsNone(modulo.falta_do_formato(corpo))

    def test_a_conta_vale_tambem_na_linha_escondida(self):
        item = {"seguranca": True, "repeticao": 3, "perigo": 4}
        errado = registro(item).replace("Nota: 12", "Nota: 2")
        self.assertIn("conta errada", modulo.falta_do_formato(errado))
        self.assertIn("a conta dos achados dá FINDINGS", falta(registro(item, dito="CLEAN")))
        self.assertIsNone(falta(registro({"seguranca": True})))

    def test_dois_achados_escondidos_nao_contam_como_o_mesmo(self):
        antigo = registro({"seguranca": True, "repeticao": 3}, head=OUTRO)
        self.assertIsNone(falta(antigo, registro({"seguranca": True, "repeticao": 1, "oque": "outro"})))


class Antigos(unittest.TestCase):
    MAO = f"Veredito: CLEAN\nHead: {HEAD}\nAutor: ana\nRevisor: bia\nRisco: BAIXA"

    def falta_datada(self, quando):
        datado = registro_datado({"body": self.MAO, "created_at": quando})
        with mock.patch.object(modulo, "regra_desde", return_value="2026-12-27T00:00:00+00:00"):
            return falta(datado)

    def test_registro_antigo_continua_valendo(self):
        self.assertIsNone(self.falta_datada("2026-12-26T10:00:00Z"))

    def test_registro_escrito_a_mao_depois_da_regra_reprova(self):
        self.assertIn("Achados: N", self.falta_datada("2026-12-28T10:00:00Z"))


class ClienteDeIssues:
    repositorio = "dono/repo"

    def __init__(self):
        self.issues, self.comentarios = [], {}

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "GET":
            return list(self.issues)
        if caminho == "issues":
            numero = len(self.issues) + 1
            self.issues.append({**corpo, "number": numero, "html_url": f"https://github.com/dono/repo/issues/{numero}"})
            return self.issues[-1]
        self.comentarios.setdefault(caminho, []).append(corpo)
        return corpo

    def todas(self, caminho):
        return self.comentarios.get(caminho, [])


class Issues(unittest.TestCase):
    def test_abaixo_do_corte_vira_issue_uma_vez(self):
        cliente = ClienteDeIssues()
        for _ in range(2):
            abrir_issues(cliente, [lido()], 7)
        self.assertEqual(len(cliente.issues), 1)
        self.assertEqual(cliente.issues[0]["labels"], ["bug P3"])
        self.assertIn("2 × perigo 2 = 4", cliente.issues[0]["body"])
        self.assertIn("a.py:3", cliente.issues[0]["body"])
        self.assertEqual(cliente.comentarios, {})

    def test_o_que_conserta_nao_vira_issue(self):
        cliente = ClienteDeIssues()
        self.assertEqual(abrir_issues(cliente, [lido(repeticao=5)], 7), [])
        self.assertEqual(cliente.issues, [])

    def test_seguranca_sai_sem_detalhe(self):
        cliente = ClienteDeIssues()
        abrir_issues(cliente, [lido(oque="o token aparece no log", perigo=4, repeticao=1)], 7)
        texto = cliente.issues[0]["title"] + cliente.issues[0]["body"]
        for detalhe in ("aparece no log", "a.py", "rodei x"):
            self.assertNotIn(detalhe, texto)

    def test_mesmo_erro_em_3_prs_pede_trava_uma_vez(self):
        cliente = ClienteDeIssues()
        for numero in (7, 8, 9, 10):
            abrir_issues(cliente, [lido(classe="capa-ausente")], numero)
        titulos = [issue["title"] for issue in cliente.issues]
        self.assertEqual(len(titulos), 2)
        self.assertTrue(titulos[1].startswith("Virar trava:"))


if __name__ == "__main__":
    unittest.main()
