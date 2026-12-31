import io
import runpy
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from unittest import mock

from scripts.fabrica import destravar, entrada, estado, recibo, tentativas
from scripts.fabrica import diagnostico as d
from scripts.fabrica import test_destravar as base

BAIXO = "0" * 40
FIM = base.FIM
TEMPO = d.Diagnostico(d.TEMPO, "prazo-do-agente", "exit 124")


def anotada(achado, execucao, volta=FIM):
    corpo = tentativas.recibo(tentativas.Tentativa(7, base.HEAD, achado, execucao))
    return dict(body=f"{corpo}\n<!-- fabrica:volta {volta.isoformat()} -->", user={"login": recibo.BOT})


class Volta(unittest.TestCase):
    def test_hora_da_cota(self):
        sem_hora = FIM + timedelta(hours=5)
        amanha = FIM.replace(minute=0) + timedelta(days=1)
        casos = {
            "resets 6am (UTC)": FIM.replace(hour=6, minute=0),
            "resets 1:30pm (UTC)": FIM.replace(hour=13, minute=30),
            "resets 4am (UTC)": amanha,
            "resets 4:50am (UTC)": FIM + timedelta(days=1),
            "resets Jan 2, 6am (UTC)": FIM.replace(year=2027, month=1, day=2, hour=6, minute=0),
            "resets Jan 8 at 4:50am (UTC)": FIM + timedelta(days=8),
            "resets Jan 8 at 4:51am (UTC)": sem_hora,
            "resets Dec 30, 6am (UTC)": sem_hora,
            "resets Dec 31, 4:50am (UTC)": sem_hora,
            "resets Feb 30, 6am (UTC)": sem_hora,
            "sem hora": sem_hora,
        }
        for texto, esperado in casos.items():
            with self.subTest(texto):
                self.assertEqual(esperado, destravar.volta_da_cota(texto, FIM))

    def test_dia_que_nao_existe_no_ano_seguinte(self):
        fim = FIM.replace(year=2028, month=3, day=1)
        self.assertEqual(fim + timedelta(hours=5), destravar.volta_da_cota("resets Feb 29, 6am (UTC)", fim))

    def test_so_cota_e_limite_esperam(self):
        execucao = dict(updated_at=FIM.isoformat())
        esperas = {"cota": 5, "limite-do-github": 1, "a": 0, "f": 0, "rede": 0}
        for chave, horas in esperas.items():
            with self.subTest(chave):
                volta = destravar.quando_volta(d.Diagnostico(d.PASSAGEIRA, chave, ""), execucao)
                self.assertEqual(FIM + timedelta(hours=horas), volta)


class Bordas(base.Base):
    def test_evento_que_conta(self):
        marcado = base.GitHub.bloqueio
        depois = FIM + timedelta(minutes=5)
        self.api.eventos += [
            marcado(FIM + timedelta(seconds=1), numero=101),
            dict(marcado(depois), event="unlabeled"),
            marcado(depois, "agent:a"),
            dict(event="assigned"),
        ]
        self.assertEqual(101, destravar.ler_parada(self.api, 7).evento)

    def test_estado_desconhecido_execucao_de_outro_alvo(self):
        self.api.estado = "trancada"
        self.intocada()
        self.api = base.GitHub()
        self.api.execucao["head_sha"] = BAIXO
        self.intocada()
        self.api = base.GitHub(da_pr=False)
        self.api.execucao["display_title"] = "Implementar issue #1"
        self.intocada()

    def test_fila_so_vale_ligada(self):
        self.api, self.fila = base.GitHub(da_pr=False), "outra"
        self.varrer()
        self.parou("fila de implementações está desligada")

    def test_pr_de_issue_menor_nao_impede(self):
        self.api = base.GitHub(da_pr=False)
        self.prs = [dict(number=9, head=dict(ref="agent/issue-6-1"))]
        self.varrer()
        self.assertEqual([destravar.fila.ESPERA], self.api.marcas)

    def test_link_e_volta_imediata(self):
        self.agora = FIM
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)
        texto = self.api.comentarios[0]["body"]
        self.assertIn("/actions/runs/55)", texto)
        self.assertNotIn("depois de", texto)

    def test_impedimento_para_com_um_recibo_so(self):
        self.teto = "teto de rodadas"
        self.varrer()
        self.assertEqual(1, len(self.api.comentarios))

    def test_sem_repeticao_nao_procura_impedimento(self):
        self.achado, self.teto = d.Diagnostico(d.DEFEITO, "chave", ""), "teto de rodadas"
        self.varrer()
        self.assertEqual([], self.pedidos_do_teto)

    def test_tentativa_gasta_nao_procura_impedimento(self):
        self.api.comentarios, self.teto = [anotada(base.REDE, "54:1")], "teto de rodadas"
        with mock.patch.object(destravar, "bloqueou", lambda cliente, execucao, parada: str(execucao) == "55"):
            self.varrer()
        self.assertEqual([], self.pedidos_do_teto)
        self.assertTrue(self.recibos()[-1].achado.travada)

    def test_teto_diario_conta_pela_fila(self):
        self.usadas = 21
        for valor, ligada in (("ligada", True), ("desligada", False), ("outra", False)):
            with self.subTest(valor), mock.patch.object(entrada, "execucoes_de_hoje", return_value=21) as conta:
                self.api, self.fila = base.GitHub(), valor
                self.varrer()
                conta.assert_called_once_with(base.REPO, ligada, 20)
                self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_tempo_esgotado_repete_sem_atualizar_o_ramo(self):
        self.achado = TEMPO
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_commit_novo_menor_na_espera(self):
        self.achado = base.COTA
        self.varrer()
        self.api.head, self.agora = BAIXO, self.agora + timedelta(hours=2)
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_pais_do_ramo_atualizado(self):
        for pais, volta in (
            ([base.HEAD, "c" * 40], True),
            ([BAIXO, base.HEAD], False),
            ([base.HEAD, "c" * 40, "d" * 40], False),
        ):
            with self.subTest(pais):
                self.api, self.achado = base.GitHub(), base.ATRASADO
                self.varrer()
                self.api.head, self.api.pais = BAIXO, pais
                self.varrer()
                self.assertEqual("agent:review" in self.api.marcas, volta)

    def test_vale_a_espera_do_ultimo_recibo(self):
        self.api.comentarios = [
            anotada(TEMPO, "54:1"),
            anotada(base.COTA, "55:1", self.agora + timedelta(hours=1)),
        ]
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)


class Programa(unittest.TestCase):
    def test_so_age_quando_chamado(self):
        for nome, dito in (("__main__", "desligado\n"), ("A", ""), ("z", "")):
            with self.subTest(nome), mock.patch.dict("os.environ", FABRICA_DESTRAVA=""):
                with redirect_stdout(io.StringIO()) as saida:
                    runpy.run_path(destravar.__file__, run_name=nome)
                self.assertEqual(dito, saida.getvalue())


class Ensaio(unittest.TestCase):
    def test_so_o_mesmo_ensaio_cala(self):
        for corpo, novos in ((None, 1), ("a", 1), ("zz", 1), ("<!-- fabrica:destrava-ensaio 5 -->\nx", 0)):
            with self.subTest(corpo):
                cliente = mock.Mock(todas=lambda rota, corpo=corpo: [dict(body=corpo)])
                recibo.ensaiar(cliente, 7, "5", "texto")
                self.assertEqual(novos, cliente.pedir.call_count)


if __name__ == "__main__":
    unittest.main()
