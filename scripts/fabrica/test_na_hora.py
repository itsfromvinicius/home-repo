import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from scripts.fabrica import destravar, estado, na_hora
from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_destravar import REDE, Base

LOG = """2027-01-01T00:00:01.0000000Z antes
2027-01-01T00:00:05.0000000Z fatal: RPC failed
sem hora, do mesmo passo
2027-01-01T00:00:09.0000000Z depois"""
PASSO = dict(conclusion="failure", started_at="2027-01-01T00:00:05Z", completed_at="2027-01-01T00:00:06Z")


class Registro(unittest.TestCase):
    def test_so_as_linhas_dos_passos_que_falharam(self):
        self.assertEqual(
            ["2027-01-01T00:00:05.0000000Z fatal: RPC failed", "sem hora, do mesmo passo"],
            list(na_hora.dos_passos("﻿" + LOG, [PASSO])),
        )

    def test_baixa_so_o_job_com_passo_vermelho(self):
        jobs = [
            dict(id=1, name="a", status="completed", steps=[PASSO | {"conclusion": "success"}]),
            dict(id=2, name="b", status="completed", steps=[PASSO]),
            dict(id=3, name="finish", status="in_progress", steps=[PASSO]),
        ]
        cliente = mock.Mock()
        cliente.pedir.return_value = {"jobs": jobs}
        with mock.patch.object(na_hora, "baixar", lambda c, job: self.assertEqual(2, job) or LOG):
            self.assertIn("RPC failed", na_hora.registro(cliente, 55, 1))

    def test_linha_com_tab_chega_inteira_ao_classificador(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {"jobs": [dict(id=2, name="b", status="completed", steps=[PASSO])]}
        log = "2027-01-01T00:00:05.0000000Z um\tdois\ttres"
        with mock.patch.object(na_hora, "baixar", return_value=log):
            linhas = list(d.linhas_sem_eco_do_script(na_hora.registro(cliente, 55, 1)))
        self.assertEqual(["um\tdois\ttres"], linhas)

    def test_log_recusado_segue_pelos_nomes_dos_passos(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {"jobs": [dict(id=2, name="b", status="completed", steps=[PASSO])]}
        with mock.patch.object(na_hora, "baixar", side_effect=OSError("404")), redirect_stdout(io.StringIO()):
            self.assertEqual("", na_hora.registro(cliente, 55, 1))

    def test_a_chave_nao_segue_o_redirecionamento(self):
        cliente = mock.Mock(base="https://api", repositorio="a/b", token="segredo")
        with mock.patch("urllib.request.urlopen") as abrir:
            abrir.return_value.__enter__.return_value.read.return_value = b"ok"
            self.assertEqual("ok", na_hora.baixar(cliente, 9))
        pedido = abrir.call_args.args[0]
        self.assertEqual({}, pedido.headers)
        self.assertEqual({"Authorization": "Bearer segredo"}, pedido.unredirected_hdrs)


class NaHora(Base):
    def rodar(self, modo="ligada"):
        ambiente = dict(FABRICA_DESTRAVA=modo, FABRICA_FILA="ligada", FABRICA_TETO="20")
        ambiente |= dict(BOT_TOKEN="robo", GH_TOKEN="escrita", GITHUB_RUN_ID="55", GITHUB_RUN_ATTEMPT="1")
        with (
            mock.patch.object(na_hora, "Cliente", lambda env: self.api),
            mock.patch.object(d, "ler", lambda *a, **k: "lida"),
            mock.patch.object(d, "diagnosticar", lambda lida: REDE),
            mock.patch.dict("os.environ"),
            redirect_stdout(io.StringIO()),
        ):
            na_hora.main(7, ambiente)

    def test_classifica_dentro_da_propria_execucao(self):
        self.api.execucao["conclusion"] = None
        self.rodar()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_sem_decisao_sai_com_erro_para_o_fluxo_bloquear(self):
        for modo in ("", "desligada", "comenta"):
            with self.subTest(modo), self.assertRaises(SystemExit):
                self.rodar(modo)
        self.api.marcas = [estado.BLOQUEIO]
        with self.assertRaises(SystemExit):
            self.rodar()

    def test_defeito_do_classificador_sobe(self):
        with mock.patch.object(destravar, "decidir", side_effect=KeyError("x")), self.assertRaises(KeyError):
            self.rodar()


if __name__ == "__main__":
    unittest.main()
