import json
import os
import re
import subprocess
import unittest
from unittest import mock

from scripts.fabrica import diagnostico as d
from scripts.fabrica import entrada, paradas, passo, recibo, tentativas, travas, vermelho
from scripts.fabrica.test_passo import HEAD, RAMO, GitHub, check, registro

COMUM = [{"filename": "docs/x.md"}]


class PR(GitHub):
    def __init__(self):
        super().__init__()
        self.arquivos = COMUM
        self.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.checks = [check("Freios", "failure", execucao=77), *self.checks[1:]]
        self.comentarios = []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST":
            return self.comentarios.append(dict(corpo, user={"login": recibo.BOT}))
        return super().pedir(metodo, caminho, corpo)

    def todas(self, caminho):
        return self.comentarios if caminho == "issues/12/comments" else super().todas(caminho)


class CheckVermelho(unittest.TestCase):
    def setUp(self):
        self.api = PR()
        self.gh = self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.ler = self.enterContext(mock.patch.object(d, "ler"))
        self.causa = d.REPROVADO
        prova = lambda _: d.Diagnostico(self.causa, "teste", "FAILED (failures=1)")  # noqa: E731
        self.enterContext(mock.patch.object(d, "diagnosticar", prova))

    def rodar(self, modo="ligada"):
        self.gh.reset_mock()
        with mock.patch.dict(os.environ, FABRICA_DESTRAVA=modo):
            passo.continuar(self.api, RAMO, "freios.yml")
        return self.gh.call_args_list[0].args[-1] if self.gh.called else None

    def test_vai_direto_ao_conserto(self):
        self.assertEqual("agent:implement", self.rodar())
        self.ler.assert_called_once_with(77)
        self.api.revisoes = []
        self.assertEqual("agent:implement", self.rodar())

    def test_check_vermelho_sem_log_segue_a_decisao_anterior(self):
        self.api.revisoes = []
        self.ler.side_effect = subprocess.CalledProcessError(1, "gh")
        for modo in ("comenta", "ligada"):
            with self.subTest(modo), self.assertLogs(level="WARNING") as avisos:
                self.assertEqual("agent:review", self.rodar(modo))
                self.assertIn("não consegui ler", avisos.output[0])
        self.assertEqual([], [c for c in self.api.comentarios if "Eu pediria" in c["body"]])

    def test_log_com_byte_invalido_ou_sem_json_nao_derruba_o_laco(self):
        self.api.revisoes = []
        erros = (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "exemplo"), json.JSONDecodeError("exemplo", "x", 0))
        for erro in erros:
            with self.subTest(type(erro).__name__), self.assertLogs(level="WARNING") as avisos:
                self.ler.side_effect = erro
                self.assertEqual("agent:review", self.rodar())
                self.assertIn(type(erro).__name__, avisos.output[0])

    def test_desligado_nada_muda(self):
        for modo in ("", "desligada"):
            self.assertIsNone(self.rodar(modo))
        self.ler.assert_not_called()

    def test_comenta_diz_uma_vez_e_segue_como_antes(self):
        self.assertIsNone(self.rodar("comenta"))
        self.assertIsNone(self.rodar("comenta"))
        self.assertEqual(1, len(self.api.comentarios))
        self.assertIn("Eu pediria agent:implement", self.api.comentarios[0]["body"])
        self.assertNotIn("FAILED", self.api.comentarios[0]["body"])

    def test_so_reprovacao_do_codigo(self):
        for causa in sorted(set(d.DESTINOS) - {d.REPROVADO}):
            with self.subTest(causa):
                self.causa = causa
                self.assertIsNone(self.rodar())

    def test_verde_rodando_ou_sem_execucao(self):
        self.api.checks[0] = check("Freios")
        self.assertEqual(HEAD, self.rodar())
        for freios in (
            dict(check("Freios", None), status="in_progress"),
            dict(check("Freios", "failure"), details_url=None),
        ):
            with self.subTest(freios):
                self.api.checks[0] = freios
                self.assertIsNone(self.rodar())
        self.api.checks[0] = check("Freios", "failure")
        self.api.checks[1] = dict(self.api.checks[1], status="in_progress")
        self.assertIsNone(self.rodar())

    def test_vale_a_ultima_execucao_do_check(self):
        self.api.checks += [check("Freios", "failure", "3", 88), check("Freios", "failure", "1", 66)]
        self.rodar()
        self.ler.assert_called_once_with(88)
        self.api.checks.append(check("Freios", "success", "4", 99))
        self.assertEqual(HEAD, self.rodar())

    def test_check_mais_novo_de_outro_nome_nao_engana(self):
        self.api.checks.append(check("Auditoria de dependências", "success", "9", 99))
        self.rodar()
        self.ler.assert_called_once_with(77)

    def test_auditoria_vermelha_tambem_conta(self):
        self.api.checks = [check("Freios"), check("Auditoria de dependências", "failure", execucao=78)]
        self.assertEqual("agent:implement", self.rodar())
        self.ler.assert_called_once_with(78)

    def test_so_dois_consertos(self):
        self.api.execucoes["agent-implement-pr.yml"] = ["success"] * 2
        self.assertIsNone(self.rodar())

    def test_pessoa_e_arquivo_da_fabrica_ficam_como_antes(self):
        dados = dict(head=HEAD, arquivos=[], registros=[], etiquetas=set(), corpo="")
        casos = ((d, "espera_pessoa"), (travas, "sem_robo"))
        for alvo, nome in casos:
            with self.subTest(nome), mock.patch.object(alvo, nome, return_value="x"):
                with mock.patch.dict(os.environ, FABRICA_DESTRAVA="ligada"):
                    self.assertEqual("mesclar", vermelho.pedido(self.api, self.api.pr, dados, "mesclar"))

    def test_outra_decisao_nao_e_trocada(self):
        with mock.patch.dict(os.environ, FABRICA_DESTRAVA="ligada"):
            for decidido in ("agent:blocked", "agent:implement"):
                self.assertEqual(decidido, vermelho.pedido(self.api, self.api.pr, {}, decidido))


class RepoDoCheck(unittest.TestCase):
    def test_check_de_codigo_se_le_no_repo_de_trabalho_e_a_fabrica_volta_depois(self):
        vistos = []

        def gh(*args):
            vistos.append(args)
            raise subprocess.CalledProcessError(1, "gh")

        with (
            mock.patch.dict(os.environ, FABRICA_REPO="dono/fabrica"),
            mock.patch.object(d.ler, "__defaults__", (None, gh, None)),
            self.assertLogs(level="WARNING"),
        ):
            self.assertIsNone(vermelho.achado_da_execucao(77))
            self.assertEqual("dono/fabrica", os.environ["FABRICA_REPO"])
            self.assertEqual(("run", "view", "77", "--json"), vistos[0][:4])


class Rodadas(unittest.TestCase):
    def setUp(self):
        self.api = PR()

    def teto(self, *recibos, autor=recibo.BOT):
        consertos = [dict(id=numero, conclusion="failure", head_sha=HEAD) for numero in (55, 50, 45)]
        runs = {"agent-review.yml": [], "agent-implement-pr.yml": consertos}
        pedir = self.api.pedir

        def com_id(metodo, caminho, corpo=None):
            if caminho.startswith("actions/workflows/"):
                return {"workflow_runs": runs[caminho.split("/")[2]]}
            if re.match(r"actions/runs/(55|50|45)/jobs", caminho):
                return {"total_count": 1, "jobs": [dict(name="implement-pr", conclusion="failure", steps=[])]}
            return pedir(metodo, caminho, corpo)

        self.api.comentarios = [dict(body=tentativas.recibo(r), user={"login": autor}) for r in recibos]
        with mock.patch.object(self.api, "pedir", com_id):
            return entrada.teto_da_pr(self.api, self.api.pr, "agent:implement", "56")

    @staticmethod
    def recibo(travada=False, execucao="55:1"):
        return tentativas.Tentativa(12, HEAD, d.Diagnostico(d.PASSAGEIRA, "cota", "", travada), execucao)

    def test_execucao_que_a_fabrica_repete_nao_gasta_rodada(self):
        self.assertTrue(self.teto())
        self.assertIsNone(self.teto(self.recibo()))

    def test_recibo_travado_de_outra_execucao_ou_de_outra_pessoa_nao_perdoa(self):
        self.assertTrue(self.teto(self.recibo(travada=True)))
        self.assertTrue(self.teto(self.recibo(), self.recibo(travada=True)))
        self.assertTrue(self.teto(self.recibo(execucao="54:1")))
        self.assertTrue(self.teto(self.recibo(), autor="alguem"))


class TetoDaRetro(unittest.TestCase):
    def teto(self, *rodadas):
        api, postou = PR(), "Post the verdict on the pull request"
        recursos = {"agent-review.yml": [], "agent-implement-pr.yml": []}
        jobs = {}
        for numero, (fim, publicou) in enumerate(rodadas, 1):
            recursos["agent-review.yml"].append(dict(id=numero, conclusion=fim, head_sha=str(numero)))
            steps = [dict(name=postou, conclusion="success")] if publicou else []
            lidos = [dict(name="review", conclusion=fim), dict(name="publish", conclusion=fim, steps=steps)]
            jobs[f"actions/runs/{numero}/jobs?per_page=100"] = dict(total_count=2, jobs=lidos)
        pedir = api.pedir

        def ler(metodo, caminho, corpo=None):
            if caminho.startswith("actions/workflows/"):
                return {"workflow_runs": recursos[caminho.split("/")[2]]}
            return jobs.get(caminho) or pedir(metodo, caminho, corpo)

        with mock.patch.object(api, "pedir", ler):
            return entrada.teto_da_pr(api, api.pr, "agent:review", None)

    def test_rodadas_reais_das_prs_recusadas(self):
        casos = {
            "1460": ([("failure", False), ("cancelled", False)], False),
            "1289": ([("failure", False), ("failure", True)], False),
            "1267": ([("failure", False), ("success", True)], False),
            "1227": ([("success", True), ("success", True)], True),
            "960": ([("success", True), ("success", True)], True),
            "tres sem parecer": ([("failure", False)] * 3, True),
        }
        for pr, (rodadas, recusada) in casos.items():
            with self.subTest(pr):
                self.assertEqual(recusada, bool(self.teto(*rodadas)))


class AchadoNaFabrica(unittest.TestCase):
    def achado(self, vedado):
        dados = dict(head=HEAD, arquivos=["scripts/fabrica/x.py"], registros=[])
        with (
            mock.patch.object(d, "veredito_que_reprova", return_value="FINDINGS"),
            mock.patch.object(travas, "sem_robo", return_value=vedado) as conferir,
        ):
            achado = d.achado_de_revisao("cliente", "pr", dados)
        conferir.assert_called_once_with("cliente", "pr", dados)
        return achado

    def test_achado_que_o_robo_nao_conserta_nao_vira_conserto(self):
        aviso = paradas.Aviso("mexe na Fábrica", "chief", "Corrija.")
        self.assertEqual((d.DECISAO, "robo-nao-conserta", "mexe na Fábrica"), self.achado(aviso)[:3])
        self.assertEqual(d.REPROVADO, self.achado(None).causa)


if __name__ == "__main__":
    unittest.main()
