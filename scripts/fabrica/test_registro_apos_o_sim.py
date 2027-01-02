import contextlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import estado, test_espera_fluxo, test_registro_do_revisor
from scripts.fabrica import registro_do_revisor as alvo

HEAD = test_registro_do_revisor.HEAD


class DepoisDoSim(test_espera_fluxo.Base):
    def sim_registrando(self, fluxo, falha=0, parecer=True):
        if parecer:
            (self.pacote / "review-findings.json").write_text('{"findings": []}', encoding="utf-8")
        api = self.esperando(fluxo=fluxo, da_pr=True)
        with mock.patch.object(test_espera_fluxo.espera_fluxo, "registrar_pacote", return_value=falha) as registro:
            self.sim(api)
        return api, registro

    def test_1598_o_sim_de_uma_revisao_registra_o_commit_publicado(self):
        api, registro = self.sim_registrando("agent-review.yml")
        (ambiente, _), _ = registro.call_args
        self.assertEqual(
            (self.base, self.sha, "55", "7", "sim"),
            tuple(ambiente[k] for k in ("HEAD_SHA", "LEFT_SHA", "GITHUB_RUN_ID", "PR_NUMBER", "SEM_RESERVA")),
        )
        self.assertEqual([], api.marcas)

    def test_registro_que_nao_roda_fica_dito_na_pr_e_ela_para(self):
        api, _ = self.sim_registrando("agent-review.yml", falha=1)
        self.assertEqual([estado.BLOQUEIO], api.marcas)
        self.assertTrue(any("falhou ao rodar" in um["body"] for um in api.comentarios))

    def test_registro_recusado_fica_dito_na_pr_e_ela_para(self):
        github = mock.Mock()
        github.pedir.return_value = {"head": {"sha": HEAD}}
        ambiente = {"PR_NUMBER": "12", "LEFT_SHA": HEAD}
        with mock.patch.object(alvo, "registrar", side_effect=alvo.Recusa("o registro não apareceu na PR")):
            alvo.registrar_guardada(github, ambiente, self.pacote)
        marca, dito = github.pedir.call_args_list[-2:]
        self.assertEqual({"labels": [estado.BLOQUEIO]}, marca.args[2])
        self.assertIn("o registro não apareceu na PR", dito.args[2]["body"])

    def test_comando_com_pacote_registra_o_guardado(self):
        with mock.patch.object(alvo, "registrar_guardada") as registro, mock.patch.object(alvo, "Cliente") as cliente:
            self.assertEqual(0, alvo.comando([str(self.pacote)], {}))
        registro.assert_called_once_with(cliente.return_value, {}, self.pacote)

    def test_o_registrador_roda_com_os_scripts_da_fabrica_e_nao_os_da_proposta(self):
        with mock.patch.object(test_espera_fluxo.espera_fluxo.subprocess, "run") as rodar:
            test_espera_fluxo.espera_fluxo.registrar_pacote({"RAIZ": "/fabrica"}, self.pacote)
        self.assertIn("-P", rodar.call_args.args[0])
        self.assertEqual("/fabrica", rodar.call_args.kwargs["env"]["PYTHONPATH"])
        self.assertFalse(rodar.call_args.kwargs["check"])
        self.assertTrue((test_espera_fluxo.espera_fluxo.RAIZ / "scripts/fabrica/registro_do_revisor.py").is_file())

    def test_entrega_de_conserto_nao_registra_revisao(self):
        _, registro = self.sim_registrando("agent-implement-pr.yml", parecer=False)
        registro.assert_not_called()


class Falha(unittest.TestCase):
    def setUp(self):
        self.github = mock.Mock(repositorio="dono/repo")
        pessoa = [{"name": estado.PESSOA}]
        self.github.pedir.return_value = {"number": 12, "draft": False, "labels": pessoa, "head": {"sha": HEAD}}
        self.enterContext(mock.patch.object(alvo, "Cliente", return_value=self.github))

    def escritas(self):
        return [um.args[1:] for um in self.github.pedir.call_args_list if um.args[0] == "POST"]

    def test_erro_do_github_no_registro_normal_fica_dito_na_pr_e_segue_no_log(self):
        with (
            mock.patch.object(alvo, "no_laco", return_value=True),
            mock.patch.object(alvo, "registrar", side_effect=alvo.ErroDoGitHub("fora")),
            contextlib.suppress(alvo.ErroDoGitHub),
        ):
            alvo.main({"PR_NUMBER": "12"})
        self.assertEqual(["issues/12/comments"], [rota for rota, _ in self.escritas()])
        self.assertIn("falhou: ErroDoGitHub", self.escritas()[0][1]["body"])

    def test_segunda_guardada_sem_teste_deixa_a_pr_bloqueada_depois_do_sim(self):
        ambiente = {"PR_NUMBER": "12", "RUN_URL": "u"}
        for sem_reserva, marcas in (("sim", [{"labels": [estado.BLOQUEIO]}]), ("", [])):
            with self.subTest(sem_reserva=sem_reserva), mock.patch.object(alvo.estado, "gh"):
                self.github.pedir.reset_mock()
                alvo.parar_sem_prova(dict(ambiente, SEM_RESERVA=sem_reserva), ["1" * 40])
                self.assertEqual(marcas, [corpo for rota, corpo in self.escritas() if rota.endswith("/labels")])


class Guardada(unittest.TestCase):
    def setUp(self):
        self.github = test_registro_do_revisor.Registro("rodar")
        self.github.setUp()
        self.addCleanup(self.github.doCleanups)

    def registrar(self):
        github = self.github
        pasta = Path(github.saida).parent
        (pasta / "review-comments.json").write_text(json.dumps({"commit_id": HEAD}), encoding="utf-8")
        (pasta / "review-findings.json").write_text(json.dumps(github.parecer), encoding="utf-8")
        (pasta / "review-verdict.md").write_text(github.texto, encoding="utf-8")
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": HEAD, "GITHUB_RUN_ID": "9"}
        ambiente |= {"GITHUB_OUTPUT": github.saida, "SEM_RESERVA": "sim", "RUN_URL": "u"}
        ambiente |= {"GITHUB_REPOSITORY": "dono/repo", "GITHUB_TOKEN": "x"}
        with (
            mock.patch.object(alvo.Cliente, "pedir", side_effect=github.pedir),
            mock.patch.object(
                alvo, "subprocess", mock.Mock(run=github.processo, CalledProcessError=subprocess.CalledProcessError)
            ),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            alvo.registrar_guardada(github, ambiente, pasta)
        return github

    def test_registra_o_pacote_guardado_sem_reserva(self):
        github = self.registrar()
        self.assertEqual(1, len(github.publicados), github.bloqueios)
        self.assertIn("agent-review (execução 9)", github.publicados[0])
        self.assertEqual([], github.bloqueios)

    def test_guardada_que_nao_funciona_para_a_pr_sem_reserva(self):
        github, ler = self.github, self.github.pedir
        github.parecer["works"] = {"answer": "não", "used": "ensaio", "result": "quebrou", "where": "log"}

        def esperando_o_dono(metodo, caminho, dados=None):
            resposta = ler(metodo, caminho, dados)
            if (metodo, caminho) == ("GET", "pulls/12"):
                resposta |= {"number": 12, "labels": [{"name": estado.PESSOA}]}
            return resposta

        github.pedir = esperando_o_dono
        with mock.patch.object(alvo.estado, "gh") as gh:
            self.registrar()
        github.reserva.assert_not_called()
        gh.assert_not_called()
        self.assertEqual([], github.publicados)
        marca, dito = github.bloqueios
        self.assertEqual(("issues/12/labels", {"labels": [estado.BLOQUEIO]}), marca)
        self.assertIn("A PR parou: ", dito[1]["body"])


if __name__ == "__main__":
    unittest.main()
