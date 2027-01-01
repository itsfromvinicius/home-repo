import json
import unittest
from unittest import mock

from scripts.freios import achados as modulo
from scripts.freios.achados import ErroDeAchado, ler_dados, linhas_dos_achados, veredito
from scripts.freios.github_api import registro_datado
from scripts.freios.registrar_na_pr import DESCRICAO
from scripts.freios.registro_da_pr import falta_da_revisao
from scripts.freios.test_registrar_na_pr import REVISAO_ARGS, ClienteFalso, rodar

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


class ClienteQueAnota(ClienteFalso):
    def pedir(self, metodo, caminho, corpo=None):
        if caminho.startswith("issues?"):
            return []
        resposta = super().pedir(metodo, caminho, corpo)
        return {"html_url": "https://github.com/dono/repo/issues/1"} if metodo == "POST" else resposta


class Corte(unittest.TestCase):
    def publicar(self, **trocas):
        cliente = ClienteQueAnota()
        codigo, saida = rodar(cliente, *REVISAO_ARGS, "--publicar", achados=json.dumps([dados(**trocas)]))
        self.assertEqual([(m, c) for m, c, _ in cliente.escritas], [("POST", "pulls/7/reviews")], saida)
        self.assertNotIn("issues", saida.lower())
        return codigo, cliente.escritas[0][2]["body"]

    def test_abaixo_do_corte_fica_so_no_parecer_com_arquivo_linha_e_prova(self):
        codigo, parecer = self.publicar(repeticao=1, perigo=4)
        self.assertEqual(codigo, 0, parecer)
        self.assertIn("Veredito: CLEAN", parecer)
        self.assertIn("a.py:3 | quebra sem capa", parecer)
        self.assertIn("Prova: rodei x", parecer)

    def test_seguranca_abaixo_do_corte_fica_no_parecer_sem_detalhe(self):
        codigo, parecer = self.publicar(oque="o token aparece no log", repeticao=1, perigo=4)
        self.assertEqual(codigo, 0, parecer)
        self.assertIn("- Achado 1: segurança | Repetição: 1 | Perigo: 4 | Nota: 4", parecer)
        for detalhe in ("aparece no log", "a.py", "rodei x"):
            self.assertNotIn(detalhe, parecer)

    def test_parecer_antigo_que_citava_a_issue_continua_aceito(self):
        notas = "Achado abaixo do corte, registrado em https://github.com/dono/repo/issues/1"
        self.assertIsNone(falta(registro({}, notas=notas)))

    def test_a_ajuda_nao_promete_issue(self):
        self.assertIn("fica só no parecer da PR, sem issue", DESCRICAO)
        self.assertNotIn("bug P3", DESCRICAO)

    def test_no_corte_segura_a_mescla(self):
        for trocas in ({"repeticao": 5, "perigo": 1}, {"repeticao": 0, "perigo": 5}):
            with self.subTest(trocas=trocas):
                codigo, parecer = self.publicar(**trocas)
                self.assertEqual(codigo, 1, parecer)
                self.assertIn("Veredito: FINDINGS", parecer)


if __name__ == "__main__":
    unittest.main()
