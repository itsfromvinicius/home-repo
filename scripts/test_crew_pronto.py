import json
import os
import types
import unittest
from unittest import mock

from scripts import crew

HEAD = "4bd4d838aa"
OUTRO = "2518650411"


def check(nome, conclusao="SUCCESS", em="2026-12-25T10:00:00Z"):
    return dict(
        __typename="CheckRun",
        name=nome,
        status="COMPLETED" if conclusao else "IN_PROGRESS",
        conclusion=conclusao,
        startedAt=em,
    )


class Pronto(unittest.TestCase):
    def setUp(self):
        self.pronto = crew.module("crew_pronto")
        self.pr = dict(
            number=582,
            title="Entrega simulada",
            state="OPEN",
            headRefOid=HEAD,
            statusCheckRollup=[check("Freios"), check(self.pronto.REGISTRO, "FAILURE")],
        )
        self.soltos, self.aqui, self.leituras, self.avisos, self.sonos = "", HEAD, [], [], []
        self.protecao = json.dumps(dict(contexts=["Freios", "Registro da PR"]))
        self.agora, self.sem_protecao, self.do_ruleset = 0.0, "", None
        relogio = types.SimpleNamespace(monotonic=lambda: self.agora, sleep=self.dormir)
        for alvo, nome, valor in (
            (self.pronto, "rodar", self.rodar),
            (self.pronto, "time", relogio),
            (crew, "read_meta", lambda _nome: dict(repo="home-repo")),
            (crew.module("crew_conversa"), "notice", lambda quem, texto: self.avisos.append((quem, texto))),
        ):
            troca = mock.patch.object(alvo, nome, valor)
            troca.start()
            self.addCleanup(troca.stop)
        ambiente = mock.patch.dict(os.environ, CREW_AGENT_NAME="home-x-hora")
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def dormir(self, segundos):
        self.agora += segundos
        self.sonos.append(segundos)
        if self.leituras:
            self.leituras.pop(0)()

    def rodar(self, *comando):
        if comando[:2] == ("git", "status"):
            return self.soltos
        if comando[:2] == ("git", "rev-parse"):
            return self.aqui + "\n"
        if comando[:3] == ("gh", "repo", "view"):
            return "main\n"
        if comando[:2] == ("gh", "api") and "/check-runs/" in comando[2]:
            rota = "repos/{owner}/{repo}/check-runs/163141821644"
            self.assertIn(comando[2], (rota, rota + "/annotations"))
            return json.dumps(self.job if comando[2] == rota else self.notas)
        if comando[:2] == ("gh", "api") and "/rules/branches/main" in comando[2] and self.do_ruleset is not None:
            return json.dumps(self.do_ruleset)
        if comando[:2] == ("gh", "api"):
            if self.sem_protecao:
                raise crew.Fail("pronto", "gh api: " + self.sem_protecao)
            return self.protecao
        self.assertEqual(comando[:4], ("gh", "pr", "view", "582"))
        return json.dumps(self.pr)

    def pedir(self):
        return self.pronto.comando(types.SimpleNamespace(pr=582))

    def recusa(self, trecho):
        with self.assertRaises(crew.Fail) as erro:
            self.pedir()
        self.assertIn(trecho, erro.exception.error)
        self.assertEqual(self.avisos, [])

    def test_tudo_enviado_e_verde_pede_a_revisao_com_o_head(self):
        self.assertEqual(self.pedir()["head"], HEAD)
        quem, texto = self.avisos[0]
        self.assertEqual(quem, "home-x-hora")
        self.assertIn("home-repo#582 no head %s" % HEAD, texto)
        self.assertEqual(self.sonos, [])

    def test_arquivo_fora_do_commit_recusa_e_diz_qual(self):
        self.soltos = " M scripts/robo.py\n?? scripts/novo.py\n"
        self.recusa("2 arquivo(s) fora do commit: scripts/robo.py, scripts/novo.py")

    def test_commit_sem_push_recusa(self):
        self.aqui = OUTRO
        self.recusa("faça push")

    def test_pr_fechada_recusa(self):
        self.pr["state"] = "MERGED"
        self.recusa("não está aberta")

    def test_ci_vermelho_recusa_na_hora_mesmo_com_outro_rodando(self):
        self.pr["statusCheckRollup"] = [check("Freios", "FAILURE"), check("Auditoria", "")]
        self.recusa("falhou em Freios")
        self.assertEqual(self.sonos, [])

    def test_a_execucao_mais_nova_de_um_check_e_a_que_vale(self):
        self.pr["statusCheckRollup"] = [check("Freios", "SUCCESS", "2026-12-25T11:00:00Z"), check("Freios", "FAILURE")]
        self.assertTrue(self.pedir()["ok"])

    def test_espera_o_ci_e_so_entao_avisa(self):
        self.pr["statusCheckRollup"] = [check("Freios", "")]
        self.leituras = [lambda: None, lambda: self.pr.update(statusCheckRollup=[check("Freios")])]
        self.assertTrue(self.pedir()["ok"])
        self.assertEqual(len(self.sonos), 2)

    def test_check_exigido_que_ainda_nao_apareceu_conta_como_rodando(self):
        self.pr["statusCheckRollup"] = [check("Testes (1 de 4)")]
        self.leituras = [lambda: self.pr["statusCheckRollup"].append(check("Freios"))]
        self.assertTrue(self.pedir()["ok"])
        self.assertEqual(len(self.sonos), 1)

    def test_arquivo_mexido_durante_a_espera_recusa(self):
        self.pr["statusCheckRollup"] = [check("Freios", "")]
        self.leituras = [lambda: setattr(self, "soltos", " M a.py\n")]
        self.recusa("a.py")

    def test_ci_que_nao_acaba_tem_limite(self):
        self.pr["statusCheckRollup"] = [check("Freios", "")]
        self.recusa("não terminou em 60 min: Freios")

    def test_repo_sem_protecao_vale_o_que_rodou_mas_nunca_zero_checks(self):
        for resposta in (
            "HTTP 404",
            "Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403)",
        ):
            with self.subTest(resposta):
                self.sem_protecao = resposta
                self.assertTrue(self.pedir()["ok"])
        self.avisos.clear()
        self.pr["statusCheckRollup"] = []
        self.recusa("nenhum check começou")

    def test_main_protegida_por_ruleset_continua_exigindo_os_checks_dela(self):
        checks = [dict(context="Testes"), dict(context=self.pronto.REGISTRO)]
        self.sem_protecao = "Branch not protected (HTTP 404)"
        self.do_ruleset = [
            dict(type="deletion"),
            dict(type="required_status_checks", parameters=dict(required_status_checks=checks)),
        ]
        self.recusa("não terminou em 60 min: Testes")
        self.pr["statusCheckRollup"].append(check("Testes"))
        self.assertTrue(self.pedir()["ok"])

    def test_outro_403_ao_ler_a_protecao_recusa(self):
        self.sem_protecao = "Resource not accessible by personal access token (HTTP 403)"
        self.recusa("Resource not accessible")

    def fila(self):
        self.pr["headRefName"] = "pi/metricas-idade-1214"
        self.link = "https://github.com/itsfromvinicius/home-repo/actions/runs/52713662063/job/163141821644"
        self.cancelado = dict(check("next-step", "CANCELLED"), detailsUrl=self.link)
        self.pr["statusCheckRollup"].append(self.cancelado)
        self.job = dict(head_sha=HEAD, details_url=self.link, name="next-step", conclusion="cancelled")
        mensagem = "Canceling since a higher priority waiting request for agent-loop-pi/metricas-idade-1214 exists"
        self.notas = [dict(message=mensagem)]

    def test_substituicao_52713662063_pede_espera_sem_revisao_nem_conserto(self):
        self.fila()
        for estado in ("", "SUCCESS"):
            self.pr["statusCheckRollup"][0] = check("Freios", estado)
            with self.assertRaises(crew.Fail) as erro:
                self.pedir()
            self.assertIn("esperar e reconsultar", erro.exception.error)
            self.assertIn("crew.py pronto --pr 582", erro.exception.error)
            self.assertNotIn("consert", erro.exception.error)
        self.assertEqual(self.avisos, [])
        self.assertEqual(self.sonos, [])

    def test_sem_confirmacao_do_mesmo_job_e_ramo_nao_e_substituicao(self):
        for mudanca in (
            dict(head_sha=OUTRO),
            dict(details_url="outro"),
            dict(name="outro"),
            dict(conclusion="failure"),
        ):
            self.fila()
            self.job.update(mudanca)
            self.recusa("falhou em next-step")
            self.pr["statusCheckRollup"].pop()
        self.fila()
        outra = "Canceling since a higher priority waiting request for agent-loop-outro exists"
        for notas in ([], [dict(message="The operation was canceled.")], [dict(message=outra)]):
            self.notas = notas
            self.recusa("falhou em next-step")
        self.cancelado.pop("detailsUrl")
        self.recusa("falhou em next-step")

    def test_so_avisa_o_chief_depois_de_meia_hora_sem_sucessor(self):
        self.fila()
        self.pr["statusCheckRollup"][1] = check(self.pronto.REGISTRO)
        self.pronto.time.time = lambda: 1798621951
        self.recusa("esperar e reconsultar")
        for horario in (None, "inválido", "2026-12-30T08:42:30", "2026-12-30T08:42:32Z", "2026-12-30T08:42:31Z"):
            self.cancelado["completedAt"] = horario
            self.recusa("esperar e reconsultar")
        self.cancelado["completedAt"] = "2026-12-30T08:42:30Z"
        self.recusa("ninguém assumiu a etapa: avise o chief")
        sucessor = check("next-step", "", "2026-12-30T09:00:00Z")
        sucessor["detailsUrl"] = (
            "https://github.com/itsfromvinicius/home-repo/actions/runs/52715162879/job/163146843993"
        )
        self.pr["statusCheckRollup"].append(sucessor)
        self.recusa("não terminou em 60 min: next-step")

    def test_cancelamento_antigo_sem_todos_os_obrigatorios_verdes_ainda_espera(self):
        self.fila()
        self.pronto.time.time = lambda: 1798621952
        self.cancelado["completedAt"] = "2026-12-30T08:42:31Z"
        self.recusa("ninguém assumiu a etapa: avise o chief")
        self.pr["statusCheckRollup"][0] = check("Freios", "FAILURE")
        self.recusa("falhou em Freios:")
        for estado in ("", "SKIPPED", "NEUTRAL"):
            self.pr["statusCheckRollup"][0] = check("Freios", estado)
            self.recusa("esperar e reconsultar")
        self.pr["statusCheckRollup"].pop(0)
        self.recusa("esperar e reconsultar")

    def test_substituicao_nao_encobre_freios_nem_check_obrigatorio(self):
        self.fila()
        self.pr["statusCheckRollup"][0] = check("Freios", "FAILURE")
        self.recusa("falhou em Freios:")
        self.pr["statusCheckRollup"][0] = check("Freios")
        self.protecao = json.dumps(dict(contexts=["next-step"]))
        self.recusa("falhou em next-step")

    def test_falha_real_empatada_com_cancelamento_nao_vira_espera(self):
        self.fila()
        self.pr["statusCheckRollup"].append(dict(self.cancelado, conclusion="FAILURE"))
        self.recusa("falhou em next-step")

    def test_next_step_falho_mais_antigo_nao_conta_depois_da_substituicao(self):
        self.fila()
        antigo = check("next-step", "FAILURE", "2026-12-25T09:00:00Z")
        antigo["detailsUrl"] = "https://github.com/itsfromvinicius/home-repo/actions/runs/1/job/2"
        self.pr["statusCheckRollup"].append(antigo)
        self.recusa("esperar e reconsultar")

    def test_so_o_worker_pede(self):
        with mock.patch.dict(os.environ, CREW_AGENT_NAME=""):
            self.recusa("é o worker que pede")


if __name__ == "__main__":
    unittest.main()
