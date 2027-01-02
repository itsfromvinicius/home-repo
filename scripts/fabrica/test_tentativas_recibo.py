import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts.fabrica import diagnostico as d
from scripts.fabrica import tentativas as t

HEAD, OUTRO = "a" * 40, "b" * 40
LIDA = d.Execucao("pull_request", "pi/x", "failure", frozenset(), "", head=HEAD)
ROBO = {"login": "github-actions[bot]"}


def tentativa(causa=d.PASSAGEIRA, chave="rede", head=HEAD, execucao="55:1"):
    return t.Tentativa("7", head, d.Diagnostico(causa, chave, ""), execucao)


def comentario(corpo, user=ROBO):
    return {"body": corpo, "user": user}


class Recibo(unittest.TestCase):
    def test_ida_e_volta_guarda_o_que_o_limite_usa(self):
        travada = tentativa(d.REPROVADO, "teste: scripts.x.test_y.Z")
        travada = travada._replace(achado=travada.achado._replace(travada=True))
        for nova in (
            tentativa(),
            travada,
            tentativa(d.NAO_GRAVADO, "a --> b\n% <x>", head=""),
        ):
            with self.subTest(nova):
                marca = t.recibo(nova)
                self.assertEqual(1, marca.count("-->"))
                self.assertNotIn("\n", marca)
                self.assertEqual([nova], t.recibos("7", [comentario(f"{marca}\nTexto")]))

    def test_evidencia_do_log_nao_vai_para_o_comentario(self):
        nova = tentativa()
        nova = nova._replace(achado=nova.achado._replace(evidencia="linha do log"))
        self.assertNotIn("linha", t.recibo(nova))

    def test_so_vale_recibo_do_robo_na_primeira_linha(self):
        marca = t.recibo(tentativa())
        for ruim in (
            comentario(marca, {"login": "alguem"}),
            comentario(marca, None),
            comentario(f"Parecer\n{marca}"),
            comentario(f"> {marca}"),
            comentario(f"{marca} x"),
            comentario(None),
        ):
            with self.subTest(ruim):
                self.assertEqual([], t.recibos("7", [ruim]))

    def test_o_limite_vale_depois_de_reiniciar(self):
        guardado = [comentario(t.recibo(tentativa()))]
        nova = tentativa(chave="cota", execucao="56:1")
        self.assertTrue(t.com_limite(nova, t.recibos("7", guardado)).achado.travada)

    def test_a_mesma_execucao_lida_duas_vezes_conta_uma(self):
        guardado = t.recibos("7", [comentario(t.recibo(tentativa()))])
        self.assertFalse(t.com_limite(tentativa(), guardado).achado.travada)
        self.assertTrue(t.com_limite(tentativa(execucao="55:2"), guardado).achado.travada)

    def test_execucao_posterior_tambem_conta(self):
        self.assertTrue(t.com_limite(tentativa(), [tentativa(execucao="57:1")]).achado.travada)

    def test_sem_numero_de_execucao_nada_e_descontado(self):
        self.assertTrue(t.com_limite(tentativa(execucao=""), [tentativa(execucao="")]).achado.travada)

    def test_tempo_e_trabalho_nao_gravado_repetem_uma_vez_por_pr(self):
        for causa in (d.TEMPO, d.NAO_GRAVADO):
            with self.subTest(causa):
                nova = tentativa(causa, "outra", head=OUTRO, execucao="56:1")
                self.assertFalse(t.com_limite(nova, []).achado.travada)
                self.assertTrue(t.com_limite(nova, [tentativa(causa)]).achado.travada)

    def test_issue_repete_uma_vez_por_causa(self):
        antes = [tentativa(chave="rede", head="")]
        mesma = tentativa(chave="cota", head="", execucao="56:1")
        outra = tentativa(d.TEMPO, "prazo", head="", execucao="56:1")
        self.assertTrue(t.com_limite(mesma, antes).achado.travada)
        self.assertFalse(t.com_limite(outra, antes).achado.travada)


class Cliente:
    def __init__(self, item, comentarios=()):
        self.item, self.comentarios = item, list(comentarios)

    def pedir(self, metodo, caminho):
        assert (metodo, caminho) in (("GET", "issues/7"), ("GET", "pulls/7"))
        return self.item

    def todas(self, caminho):
        assert caminho == "issues/7/comments"
        return self.comentarios


class Terminal(unittest.TestCase):
    def rodar(self, item, comentarios=(), pergunta=None, achado=None):
        achado = achado or d.Diagnostico(d.PASSAGEIRA, "rede", "queda")
        self.enterContext(patch.object(t, "Cliente", return_value=Cliente(item, comentarios)))
        self.enterContext(patch.object(t, "ler_julgada", return_value={"head": OUTRO}))
        self.enterContext(patch.object(d, "espera_pessoa", return_value=pergunta))
        self.enterContext(patch.object(d, "diagnosticar", return_value=achado))
        lida = self.enterContext(patch.object(d, "ler", return_value=LIDA))
        with redirect_stdout(io.StringIO()) as saida:
            t.main(["7", "56:2"])
        self.assertEqual((56, 2), lida.call_args.args)
        return saida.getvalue()

    def test_pr_mostra_destino_e_recibo_do_commit_da_execucao(self):
        saida = self.rodar({"labels": [], "pull_request": {}})
        self.assertIn(d.DESTINOS[d.PASSAGEIRA], saida)
        self.assertIn(t.recibo(tentativa(execucao="56:2")), saida)

    def test_historico_da_pr_esgota_a_tentativa(self):
        saida = self.rodar({"labels": [], "pull_request": {}}, [comentario(t.recibo(tentativa()))])
        self.assertIn(d.DESTINOS[d.DESCONHECIDA], saida)
        self.assertIn("travada=sim", saida)

    def test_quem_espera_pessoa_nao_ganha_repeticao(self):
        casos = (
            ({"labels": [], "pull_request": {}}, "Responda"),
            ({"labels": [{"name": "needs-a-human"}]}, None),
        )
        for item, pergunta in casos:
            with self.subTest(item):
                self.assertIn(d.DESTINOS[d.DECISAO], self.rodar(item, pergunta=pergunta))

    def test_issue_nao_tem_commit(self):
        saida = self.rodar({"labels": [{"name": "agent:blocked"}]})
        self.assertIn("head= ", saida)
        self.assertIn(d.DESTINOS[d.PASSAGEIRA], saida)

    def test_causa_sem_acao_automatica_segue_igual_mesmo_esperando_pessoa(self):
        defeito = d.Diagnostico(d.DEFEITO, "x", "y")
        saida = self.rodar({"labels": [], "pull_request": {}}, pergunta="Responda", achado=defeito)
        self.assertIn(d.DESTINOS[d.DEFEITO], saida)

    def test_comando_repassa_os_argumentos_e_importar_nao_roda(self):
        parou = ConnectionAbortedError("chegou ao cliente")
        with (
            patch("scripts.freios.github_api.Cliente", side_effect=parou),
            patch("scripts.freios.saida_utf8.configurar") as configurar,
            patch.object(sys, "argv", ["x", "7", "56:1"]),
        ):
            runpy.run_module("scripts.fabrica.tentativas", run_name="A")
            configurar.assert_not_called()
            with self.assertRaises(ConnectionAbortedError):
                runpy.run_module("scripts.fabrica.tentativas", run_name="__main__")
            configurar.assert_called_once_with()

    def test_pede_a_tentativa_da_execucao(self):
        for ruim in (["7", "56"], ["7"], ["x", "56:1"]):
            with self.subTest(ruim), self.assertRaises(SystemExit):
                t.main(ruim)


if __name__ == "__main__":
    unittest.main()
