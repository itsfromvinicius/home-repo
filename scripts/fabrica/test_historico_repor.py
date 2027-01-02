import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, laco, passo
from scripts.fabrica.test_passo import HEAD, VELHO, simulado
from scripts.fabrica.test_repor import Cenario, FIX, ROTA, EVENTOS, PR, REVIEW, pagina, rodada, COMENTARIOS
from scripts.freios.github_api import ErroDoGitHub


class Guardas(Cenario):
    def test_cancelamentos_vazios_seguidos_nao_reabrem_a_tentativa(self):
        self.agenda()
        runs = []
        for n in range(1, 5):
            runs.append(dict(rodada("completed", HEAD), id=n, conclusion="cancelled", run_attempt=1))
            self.r[ROTA] = pagina(*runs)
            self.r[f"actions/runs/{n}/jobs?per_page=100"] = dict(total_count=0, jobs=[])
            self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])
        self.assertEqual(len(self.r[COMENTARIOS]), 2)
        self.assertIn("reserva longa", self.r[COMENTARIOS][-1]["body"])
        self.assertIn("chief", self.r[COMENTARIOS][-1]["body"])
        self.escrever("pr", "edit", "12", "--remove-label", REVIEW)
        self.agenda()
        self.assertIn("já houve tentativa de repor", self.r[COMENTARIOS][-1]["body"])
        self.assertEqual(self.edicoes().count(("--add-label", REVIEW)), 1)

    def test_sem_reposicao_com_mescla_armada(self):
        self.r[PR]["auto_merge"] = True
        self.assertFalse(passo.repor(self.api, self.r[PR], 11))
        self.assertFalse(self.api.efeitos)

    def test_reposicao_bem_sucedida_nao_avisa_reserva_longa(self):
        self.agenda()
        self.assertEqual(len(self.r[COMENTARIOS]), 1)
        self.assertIn("fabrica:reposicao", self.r[COMENTARIOS][0]["body"])

    def test_se_nao_elegivel_conserva_o_aviso_de_reserva_longa(self):
        self.r[ROTA] = pagina(rodada("queued"))
        self.agenda()
        self.assertIn("reserva longa", self.r[COMENTARIOS][0]["body"])

    def test_origem_evento_e_etiqueta_exatos(self):
        evento = self.r[EVENTOS][0]
        for outro in ("a", "z"):
            self.r[EVENTOS].append(dict(evento, id=22, label=dict(name=outro)))
        self.r[EVENTOS].insert(0, dict(evento, id=10, event="unlabeled"))
        self.assertTrue(passo.mesma_reserva(self.api, self.r[PR], 11, False))
        for identidade in (10, 12):
            self.assertFalse(passo.mesma_reserva(self.api, self.r[PR], identidade, False))
        self.r[EVENTOS] = [dict(evento, id=10), dict(evento, event="unlabeled")]
        self.assertTrue(passo.autorizada(self.api, self.r[PR]))
        self.assertFalse(passo.mesma_reserva(self.api, self.r[PR], 11, False))
        self.r[EVENTOS] = [evento, dict(evento, id=12)]
        self.assertFalse(passo.mesma_reserva(self.api, self.r[PR], 11, True))
        self.r[EVENTOS] = []
        self.assertFalse(passo.mesma_reserva(self.api, self.r[PR], 11, False))

    def test_autorizacao_e_execucao_reconferidas_ao_final(self):
        pr = self.r[PR]
        with patch.object(passo, "autorizada", return_value=False):
            self.assertFalse(passo.mesma_reserva(self.api, pr, 11, False))
        self.r[ROTA] = pagina(rodada("queued"))
        self.assertFalse(passo.mesma_reserva(self.api, pr, 11, False))

    def test_nao_retira_se_o_recibo_nao_aparecer_ou_for_trocado(self):
        for valor in (None, 10, 12):
            self.preparar()
            outro = dict(body=f"marca\nPedido: {valor}") if valor else None
            with patch.object(passo, "reposta", side_effect=[None, outro]):
                self.assertFalse(passo.repor(self.api, self.r[PR], 11))
            self.assertFalse(self.edicoes())
            if outro:
                with patch.object(passo, "reposta", return_value=outro) as ler:
                    self.assertFalse(passo.repor(self.api, self.r[PR], 11))
                    ler.assert_called_once()

    def test_sem_pedido_de_revisao_nao_renova(self):
        pr = self.r[PR]
        for sha in (VELHO, "c" * 40):
            dados = passo.ler_pr(self.api, 12) | dict(head=sha)
            with patch.object(passo.sim_no_pedido, "ler_julgada", return_value=dados):
                self.assertFalse(passo.ainda_pendente(self.api, pr, 11, False))
        with patch.object(passo.laco, "pergunta", return_value="Decida"):
            self.assertFalse(passo.ainda_pendente(self.api, pr, 11, False))
        with patch.object(passo, "espera_merge_puro", return_value=True):
            self.assertFalse(passo.ainda_pendente(self.api, pr, 11, False))
        for pedido in ("agent:implement", "mesclar"):
            with patch.object(passo, "decidir", return_value=pedido):
                self.assertFalse(passo.ainda_pendente(self.api, pr, 11, False))

    def test_recibo_nao_bloqueia_conserto_ou_mescla(self):
        self.interromper("retirada")
        for pedido in ("agent:implement", "mesclar"):
            with patch.object(passo, "decidir", return_value=pedido), patch.object(passo, "publicar") as publicar:
                self.agenda()
                publicar.assert_called_once()

    def test_marca_de_terceiro_nao_e_recibo(self):
        self.r[COMENTARIOS].append(dict(id=22, body=passo.marca_reposicao(self.r[PR]), user=dict(login="outro")))
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])

    def test_duas_revisoes_esgotam_rodadas_e_dois_consertos_nao(self):
        run = dict(rodada("completed"), conclusion="success")
        self.r[FIX] = pagina(dict(run, id=2), dict(run, id=3))
        for n, nome in enumerate(("review", "implement-pr", "implement-pr", "review"), 1):
            self.r[f"actions/runs/{n}/jobs?per_page=100"] = dict(
                total_count=1, jobs=[dict(name=nome, conclusion="success")]
            )
        self.r[ROTA] = pagina(run, dict(run, id=4))
        self.agenda()
        self.assertFalse(self.edicoes())
        self.assertNotIn("fabrica:reposicao", str(self.r[COMENTARIOS]))
        self.r[ROTA] = pagina(run)
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])


class HistoricoRepor(unittest.TestCase):
    def setUp(self):
        self.api = simulado()
        self.pr = self.api.recursos["pulls/12"]
        self.api.recursos[FIX] = pagina()
        self.run = dict(rodada("completed"), conclusion="success", run_attempt=1)

    def pode(self, *runs):
        self.api.recursos[ROTA] = pagina(*runs)
        return passo.pode_repor(self.api, self.pr)

    def test_contagem_usa_argumentos_nomeados(self):
        self.api.recursos["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="skipped")]
        )
        self.assertFalse(
            entrada.contou(execucao=self.run, fluxo="agent-review.yml", ler=lambda rota: self.api.pedir("GET", rota))
        )

    def test_sem_head_id_ou_conclusao_nao_ha_prova(self):
        self.api.recursos["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="success")]
        )
        for campo in ("head_sha", "id", "conclusion"):
            with self.subTest(campo=campo):
                self.assertFalse(self.pode(self.run | {campo: None}))
        self.assertFalse(self.pode(rodada("cancelled")))
        self.assertFalse(self.pode(dict(rodada("completed"), status="")))
        self.api.recursos[ROTA] = dict(pagina(rodada("completed")), total_count=0)
        self.assertFalse(passo.pode_repor(self.api, self.pr))

    def test_para_de_buscar_detalhes_ao_esgotar_as_rodadas(self):
        for n in range(1, 5):
            self.api.recursos[f"actions/runs/{n}/jobs?per_page=100"] = dict(
                total_count=1, jobs=[dict(name="review", conclusion="success")]
            )
        with patch.object(self.api, "pedir", wraps=self.api.pedir) as ler:
            self.assertFalse(self.pode(*(dict(self.run, id=n) for n in range(1, 5))))
        self.assertEqual(len([c for c in ler.call_args_list if "/jobs?" in c.args[1]]), 2)

    def test_sem_jobs_so_cancelamento_confirmado_na_primeira_tentativa(self):
        caminho = "actions/runs/1/jobs?per_page=100"
        self.api.recursos[caminho] = dict(total_count=0, jobs=[])
        for conclusao in ("cancelled", "failure", "success", "timed_out"):
            for tentativa in (None, 0, 1, 2):
                run = dict(self.run, head_sha=HEAD, conclusion=conclusao, run_attempt=tentativa)
                self.assertEqual(self.pode(run), conclusao == "cancelled" and tentativa == 1)
        self.api.recursos[caminho]["jobs"] = [dict(name="review", conclusion="skipped")]
        with self.assertRaisesRegex(ErroDoGitHub, "incompleta"):
            self.pode(self.run)

    def test_action_required_sem_jobs_conta_no_teto_e_impede_reposicao(self):
        self.api.recursos["actions/runs/1/jobs?per_page=100"] = dict(total_count=0, jobs=[])
        run = dict(self.run, head_sha=HEAD, conclusion="action_required")
        self.api.recursos[ROTA] = pagina(run)
        self.assertEqual(entrada.teto_da_pr(self.api, self.pr, "agent:review", None), entrada.REPETIDA)
        self.assertFalse(passo.pode_repor(self.api, self.pr))

    def test_cancelamento_com_job_sem_passos_nao_prova_ausencia(self):
        self.api.recursos["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="cancelled", steps=[])]
        )
        self.assertFalse(self.pode(dict(self.run, head_sha=HEAD, conclusion="cancelled")))

    def test_cancelamento_inconclusivo_conta_no_teto(self):
        rota = "actions/runs/1/jobs?per_page=100"
        for tentativa, dados in (
            (2, dict(total_count=0, jobs=[])),
            (1, dict(total_count=1, jobs=[dict(name="review", conclusion="cancelled", steps=[])])),
            (1, dict(total_count=0, jobs=[dict(name="review", conclusion="cancelled", steps=[])])),
            (1, dict(total_count=1, jobs=[])),
            (1, dict(jobs=[])),
            (1, ErroDoGitHub("sem resposta")),
        ):
            with self.subTest(tentativa=tentativa, dados=dados):
                run = dict(self.run, head_sha=HEAD, conclusion="cancelled", run_attempt=tentativa)
                self.api.recursos[ROTA] = pagina(run)
                if isinstance(dados, Exception):
                    self.api.trocar_depois(ROTA, dados)
                else:
                    self.api.recursos[rota] = dados
                self.assertEqual(entrada.teto_da_pr(self.api, self.pr, "agent:review", None), entrada.REPETIDA)

    def test_cancelada_vazia_nao_gasta_rodada_de_revisao_mas_preserva_a_cota_diaria(self):
        run = dict(self.run, head_sha=HEAD, conclusion="cancelled")
        self.api.recursos[ROTA] = pagina(run)
        self.api.recursos["actions/runs/1/jobs?per_page=100"] = dict(total_count=0, jobs=[])
        self.assertIsNone(entrada.teto_da_pr(self.api, self.pr, "agent:review", None))
        anterior = dict(self.run, id=2, head_sha=VELHO)
        self.api.recursos[ROTA] = pagina(dict(self.run, id=3, conclusion=None), run, anterior)
        with patch.object(entrada, "gh", return_value=dict(total_count=0, jobs=[])):
            self.assertTrue(entrada.gastou("repo", dict(run, path="agent-review.yml")))
        self.assertIsNone(entrada.teto_da_pr(self.api, self.pr, "agent:review", "3"))
        self.api.recursos[FIX] = pagina(run)
        usadas = entrada.execucoes(self.api, "agent-implement-pr.yml", self.pr)
        self.assertEqual(usadas, [laco.Rodada(HEAD, False)])
