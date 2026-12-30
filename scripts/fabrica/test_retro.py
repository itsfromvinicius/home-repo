import contextlib
import io
import json
import os
import random
import tempfile
import unittest

from scripts.fabrica.__main__ import main
from scripts.fabrica.medicao import instante
from scripts.fabrica.retro import consolidar, texto
from scripts.freios.instalar import Falha

DESDE, ATE = instante("2026-12-28T00:00:00Z"), instante("2026-12-29T00:00:00Z")


def as_(marca):
    return f"2026-12-28T{marca}:00Z"


def alerta(inicio, fim=None, **outros):
    padrao = {
        "episodio": "ep-1",
        "entrega": "pr-1",
        "motivo": "check vermelho",
        "saida": "chief",
        "responsavel": "chief",
    }
    return {**padrao, "inicio": inicio, "fim": fim, **outros}


def entrega(nome, mesclada=None, provado=None):
    return {"entrega": nome, "mesclada": mesclada, "criterio_provado": provado}


def feita(numero, quem, quando):
    return {"intervencao": f"int-{numero}", "quem": quem, "hora": quando}


def rodada(numero, rotina="rot-1", sucesso=True, quando=None):
    return {"execucao": f"ex-{numero}", "rotina": rotina, "hora": quando or as_("10:00"), "sucesso": sucesso}


def medir(**secoes):
    return consolidar(secoes, DESDE, ATE)


class Episodios(unittest.TestCase):
    def test_varios_alertas_do_mesmo_episodio_viram_uma_excecao_sem_somar_sobreposicao(self):
        medida = medir(
            alertas=[
                alerta(as_("01:00"), as_("03:00")),
                alerta(as_("02:00"), as_("04:00")),
                alerta(as_("02:30"), as_("02:45")),
                alerta(as_("05:00"), None),
            ]
        )
        [um] = medida["episodios"]
        self.assertEqual((um["alertas"], um["aberto"], um["parado_min"]), (4, True, 180 + 19 * 60))
        self.assertEqual(medida["parado_por_entrega"], [("pr-1", 180 + 19 * 60)])

    def test_ordem_e_repeticao_nao_mudam_o_resultado(self):
        alertas = [
            alerta(as_("01:00"), saida="esperar", responsavel=None),
            alerta(as_("02:00"), saida="dono", responsavel="dono"),
            alerta(as_("03:00"), episodio="ep-2", entrega="issue-7"),
        ]
        esperado = medir(alertas=alertas)
        misturados = alertas * 3
        random.Random(1).shuffle(misturados)
        self.assertEqual(medir(alertas=misturados), esperado)

    def test_a_saida_mais_urgente_entre_os_alertas_abertos_vence(self):
        medida = medir(
            alertas=[
                alerta(as_("01:00"), as_("02:00"), saida="dono"),
                alerta(as_("02:00"), saida="recuperar"),
                alerta(as_("03:00"), saida="esperar"),
            ]
        )
        self.assertEqual(medida["episodios"][0]["saida"], "recuperar")

    def test_as_bordas_do_dia_recortam_o_tempo_e_guardam_a_idade(self):
        medida = medir(
            alertas=[
                alerta("2026-12-27T23:00:00Z", as_("01:00")),
                alerta("2026-12-27T20:00:00Z", as_("00:00"), episodio="ep-2"),
                alerta("2026-12-29T00:00:00Z", episodio="ep-3"),
                alerta(as_("23:00"), "2026-12-29T00:00:00Z", episodio="ep-4"),
                alerta(as_("23:00"), "2026-12-29T02:00:00Z", episodio="ep-5"),
            ]
        )
        por_nome = {um["episodio"]: um for um in medida["episodios"]}
        self.assertEqual(sorted(por_nome), ["ep-1", "ep-4", "ep-5"])
        self.assertEqual((por_nome["ep-1"]["parado_min"], por_nome["ep-1"]["desde_o_comeco_min"]), (60, 120))
        self.assertFalse(por_nome["ep-4"]["aberto"])
        self.assertTrue(por_nome["ep-5"]["aberto"])
        self.assertEqual(por_nome["ep-5"]["parado_min"], 60)

    def test_espera_sem_responsavel_desconta_o_trecho_coberto(self):
        medida = medir(
            alertas=[
                alerta(as_("01:00"), as_("04:00"), responsavel=None),
                alerta(as_("02:00"), as_("03:00"), responsavel="worker"),
            ]
        )
        self.assertEqual(medida["episodios"][0]["sem_responsavel_min"], 120)
        self.assertIn("Espera sem responsável: 120 min somados; episódios afetados: 1", texto(medida))

    def test_as_excecoes_saem_da_mais_parada_para_a_menos(self):
        medida = medir(alertas=[alerta(as_("20:00")), alerta(as_("01:00"), episodio="ep-2", entrega="pr-2")])
        self.assertEqual([um["episodio"] for um in medida["episodios"]], ["ep-2", "ep-1"])
        saida = texto(medida)
        self.assertLess(saida.index("ep-2 (pr-2)"), saida.index("ep-1 (pr-1)"))
        self.assertIn("Próxima ação: o chief trata", saida)

    def test_no_empate_do_dia_a_mais_antiga_vem_primeiro(self):
        medida = medir(
            alertas=[
                alerta(as_("00:00")),
                alerta("2026-12-17T00:00:00Z", episodio="ep-2"),
                alerta("2026-12-27T00:00:00Z", episodio="ep-3"),
            ]
        )
        self.assertEqual(
            [(um["episodio"], um["desde_o_comeco_min"]) for um in medida["episodios"]],
            [("ep-2", 12 * 1440), ("ep-3", 2 * 1440), ("ep-1", 1440)],
        )

    def test_o_tempo_do_dia_vem_antes_da_idade(self):
        medida = medir(
            alertas=[
                alerta("2026-12-01T00:00:00Z", as_("01:00")),
                alerta(as_("20:00"), episodio="ep-2"),
            ]
        )
        self.assertEqual([um["episodio"] for um in medida["episodios"]], ["ep-2", "ep-1"])

    def test_a_idade_conta_o_alerta_encerrado_antes_do_dia(self):
        troca = "2026-12-27T00:00:00Z"
        medida = medir(
            alertas=[
                alerta("2026-12-26T00:00:00Z", troca, responsavel=None, saida="dono"),
                alerta(troca),
                alerta("2026-12-29T00:00:00Z"),
                alerta("2026-12-25T00:00:00Z", "2026-12-26T00:00:00Z", episodio="ep-2"),
            ]
        )
        [um] = medida["episodios"]
        self.assertEqual((um["desde_o_comeco_min"], um["parado_min"], um["alertas"]), (3 * 1440, 1440, 1))
        self.assertEqual((um["saida"], um["sem_responsavel_min"]), ("chief", 0))
        self.assertIn("parado 1440 min (4320 min desde o começo)", texto(medida))

    def test_fracao_de_segundo_nao_vira_menos_zero_sem_responsavel(self):
        medida = medir(
            alertas=[
                alerta("2026-12-28T00:00:00.0Z", "2026-12-28T00:00:00.1Z", responsavel=None),
                alerta("2026-12-28T00:00:00.0Z", "2026-12-28T00:00:04.4Z"),
            ]
        )
        self.assertEqual(str(medida["episodios"][0]["sem_responsavel_min"]), "0.0")
        self.assertNotIn("min sem responsável.", texto(medida))


class Contagens(unittest.TestCase):
    def test_mescla_aceite_e_nao_verificado_saem_separados(self):
        medida = medir(
            entregas=[
                entrega("pr-1", mesclada=as_("01:00"), provado=as_("02:00")),
                entrega("pr-2", mesclada=as_("01:00")),
                entrega("pr-3", mesclada=as_("01:00"), provado="2026-12-29T00:00:00Z"),
                entrega("issue-4", provado=as_("02:00")),
                entrega("pr-5", mesclada="2026-12-27T12:00:00Z"),
                entrega("pr-1", mesclada=as_("01:00"), provado=as_("02:00")),
            ]
        )
        self.assertEqual(medida["entregas"], {"mescladas": 3, "aceitas": 2, "nao_verificadas": 2})

    def test_dono_e_chief_separados_sem_contar_duas_vezes(self):
        medida = medir(
            intervencoes=[
                feita(1, "dono", as_("00:00")),
                feita(1, "dono", as_("00:00")),
                feita(2, "chief", as_("01:00")),
                feita(3, "chief", as_("02:00")),
                feita(4, "dono", "2026-12-29T00:00:00Z"),
            ]
        )
        self.assertEqual(medida["intervencoes"], {"dono": 1, "chief": 2})

    def test_repeticao_conta_so_execucoes_com_sucesso_distintas(self):
        medida = medir(
            rotinas=[
                rodada(1),
                rodada(1),
                rodada(2),
                rodada(3, sucesso=False),
                rodada(4, rotina="rot-2"),
                rodada(5, quando="2026-12-27T10:00:00Z"),
            ]
        )
        self.assertEqual(medida["rotinas"], {"com_sucesso": 3, "repetidas": [("rot-1", 2)]})
        self.assertIn("rot-1 repetiu: 2 vezes", texto(medida))

    def test_ausente_e_sem_dado_e_vazio_e_zero(self):
        ausente = texto(medir())
        for trecho in (
            "Exceções em que agir: sem dado",
            "Tempo parado por entrega: sem dado",
            "Entregas mescladas: sem dado",
            "Intervenções do dono: sem dado; do chief: sem dado",
            "Rotinas com sucesso: sem dado",
        ):
            self.assertIn(trecho, ausente)
        vazio = texto(medir(alertas=[], entregas=[], intervencoes=[], rotinas=[]))
        self.assertNotIn("sem dado", vazio)
        self.assertIn("Entregas mescladas: 0", vazio)
        self.assertIn("Intervenções do dono: 0; do chief: 0", vazio)


class Ordens(unittest.TestCase):
    def test_entrega_mais_parada_e_rotina_mais_repetida_vem_primeiro(self):
        medida = medir(
            alertas=[alerta(as_("20:00")), alerta(as_("01:00"), episodio="ep-2", entrega="pr-2")],
            rotinas=[rodada(n, rotina=r) for n, r in enumerate(["rot-1"] * 2 + ["rot-2"] * 3)],
        )
        self.assertEqual([nome for nome, _ in medida["parado_por_entrega"]], ["pr-2", "pr-1"])
        self.assertEqual(medida["rotinas"]["repetidas"], [("rot-2", 3), ("rot-1", 2)])

    def test_provada_na_vespera_e_mesclada_hoje_nao_conta_como_nao_verificada(self):
        medida = medir(entregas=[entrega("pr-1", mesclada=as_("01:00"), provado="2026-12-27T12:00:00Z")])
        self.assertEqual(medida["entregas"], {"mescladas": 1, "aceitas": 0, "nao_verificadas": 0})


class Bordas(unittest.TestCase):
    def test_o_comeco_do_recorte_entra_e_o_fim_fica_de_fora(self):
        meia_noite, seguinte = as_("00:00"), "2026-12-29T00:00:00Z"
        medida = medir(
            entregas=[entrega("pr-1", mesclada=meia_noite, provado=meia_noite), entrega("pr-2", mesclada=seguinte)],
            rotinas=[rodada(1, quando=meia_noite), rodada(2, quando=seguinte)],
        )
        self.assertEqual(medida["entregas"], {"mescladas": 1, "aceitas": 1, "nao_verificadas": 0})
        self.assertEqual(medida["rotinas"]["com_sucesso"], 1)

    def test_empates_saem_em_ordem_de_codigo(self):
        medida = medir(
            alertas=[
                alerta(as_("01:00"), episodio="ep-2", entrega="pr-2"),
                alerta(as_("01:00"), entrega="pr-1"),
            ],
            rotinas=[rodada(n, rotina=rotina) for n, rotina in enumerate(["rot-2", "rot-2", "rot-1", "rot-1"])],
        )
        self.assertEqual([nome for nome, _ in medida["parado_por_entrega"]], ["pr-1", "pr-2"])
        self.assertEqual(medida["rotinas"]["repetidas"], [("rot-1", 2), ("rot-2", 2)])

    def test_conta_encerradas_e_so_quem_ficou_sem_responsavel(self):
        saida = texto(
            medir(
                alertas=[
                    alerta(as_("01:00"), as_("02:00")),
                    alerta(as_("03:00"), as_("03:01"), episodio="ep-2", responsavel=None),
                    alerta(as_("04:00"), episodio="ep-3"),
                ]
            )
        )
        self.assertIn("Exceções em que agir: 1 (mais 2 já encerradas no recorte)", saida)
        self.assertIn("Espera sem responsável: 1 min somados; episódios afetados: 1", saida)

    def test_alerta_instantaneo_vale_e_o_erro_aponta_o_item(self):
        self.assertEqual(medir(alertas=[alerta(as_("01:00"), as_("01:00"))])["episodios"][0]["parado_min"], 0)
        with self.assertRaisesRegex(Falha, "alertas, item 2:"):
            medir(alertas=[alerta(as_("01:00")), {}])


class EntradaFechada(unittest.TestCase):
    def test_recusa_sem_repetir_o_que_recebeu(self):
        privado = "Fulana de Tal 85999990000"
        casos = [
            {"alertas": [alerta(as_("01:00"), mensagem=privado)]},
            {"alertas": [alerta(as_("01:00"), episodio=privado)]},
            {"alertas": [alerta(as_("01:00"), entrega=privado)]},
            {"alertas": [alerta(privado)]},
            {"alertas": [alerta(as_("01:00"), responsavel=privado)]},
            {"alertas": [alerta(as_("02:00"), as_("01:00"))]},
            {"alertas": [privado]},
            {"alertas": privado},
            {"rotinas": [rodada(1, sucesso=privado)]},
            {"rotinas": [rodada(1, rotina=privado)]},
            {"intervencoes": [feita(1, "dono", as_("01:00")), feita(1, "chief", as_("01:00"))]},
            {privado: []},
            [privado],
        ]
        for caso in casos:
            with self.subTest(caso=caso), self.assertRaises(Falha) as erro:
                consolidar(caso, DESDE, ATE)
            self.assertNotIn("Fulana", str(erro.exception))

    def test_recusa_periodo_invertido(self):
        for fim in (ATE, DESDE):
            with self.subTest(fim=fim), self.assertRaises(Falha):
                consolidar({}, ATE if fim == ATE else DESDE, DESDE)


class Comando(unittest.TestCase):
    def rodar(self, conteudo):
        with tempfile.TemporaryDirectory() as pasta:
            entrada = os.path.join(pasta, "dia.json")
            with open(entrada, "w", encoding="utf-8") as arquivo:
                arquivo.write(conteudo)
            saida, erro = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
                codigo = main(["retro", "--entrada", entrada, "--desde", "2026-12-28", "--ate", "2026-12-29"])
            self.assertEqual(os.listdir(pasta), ["dia.json"])
        return codigo, saida.getvalue(), erro.getvalue()

    def test_imprime_sem_gravar_e_igual_a_cada_rodada(self):
        conteudo = json.dumps({"alertas": [alerta(as_("22:00"), responsavel=None)]})
        codigo, saida, erro = self.rodar(conteudo)
        self.assertEqual((codigo, erro), (0, ""))
        self.assertIn("ep-1 (pr-1): parado 120 min, 120 min sem responsável. Responsável: ninguém.", saida)
        self.assertEqual(self.rodar(conteudo), (codigo, saida, erro))

    def test_entrada_e_periodo_sao_obrigatorios(self):
        completos = {"--entrada": "dia.json", "--desde": "2026-12-28", "--ate": "2026-12-29"}
        for falta in completos:
            pares = [parte for nome, valor in completos.items() if nome != falta for parte in (nome, valor)]
            erro = io.StringIO()
            with self.subTest(falta=falta), contextlib.redirect_stderr(erro), self.assertRaises(SystemExit):
                main(["retro", *pares])
            self.assertIn(f"required: {falta}", erro.getvalue())

    def test_json_quebrado_falha_sem_repetir_o_texto(self):
        codigo, saida, erro = self.rodar('{"Fulana": ')
        self.assertEqual((codigo, saida), (1, ""))
        self.assertIn("JSON", erro)
        self.assertNotIn("Fulana", erro)


if __name__ == "__main__":
    unittest.main()
