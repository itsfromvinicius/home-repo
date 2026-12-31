import os
import unittest
from datetime import datetime
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_passo import HEAD, VELHO, RAMO, FUSAO, registro, simulado
from scripts.fabrica.simulador import Interrompido
from scripts.freios.github_api import ErroDoGitHub

REVIEW = "agent:review"
PR = "pulls/12"
EVENTOS = "issues/12/events"
COMENTARIOS = "issues/12/comments"
ROTA = f"actions/workflows/agent-review.yml/runs?branch={RAMO}&event=pull_request&per_page=100&page=1"
FIX = ROTA.replace("review", "implement-pr")


def pagina(*runs):
    return dict(total_count=len(runs), workflow_runs=list(runs))


def rodada(status, sha=VELHO):
    return dict(status=status, id=1, head_sha=sha, conclusion="skipped" if status == "completed" else None)


class Cenario(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, MUTACAO_PAT="pat-sintetico", GITHUB_TOKEN="workflow-sintetico"))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"))
        self.hoje = self.enterContext(patch.object(passo.entrada, "execucoes_de_hoje", return_value=0))
        self.exigir = passo.exigir
        self.enterContext(patch.object(passo, "exigir", side_effect=self.escrever))
        self.preparar()

    def preparar(self):
        self.api = simulado(revisoes=[])
        self.r = self.api.recursos
        self.r[PR]["labels"] = [dict(name=REVIEW)]
        self.r[EVENTOS] = [
            dict(
                id=11,
                event="labeled",
                actor=dict(login="dono", id=1),
                label=dict(name=REVIEW),
                created_at="2000-01-01T00:00:00Z",
            )
        ]
        self.r[ROTA] = pagina(rodada("completed"))
        self.r[FIX] = pagina()
        self.depois = None

    def escrever(self, *args):
        if args[3] == "--remove-label":
            self.r[PR]["labels"].remove(dict(name=args[-1]))
            self.r[EVENTOS].append(dict(self.r[EVENTOS][0], id=12, event="unlabeled"))
            self.api.efeitos.append(args)
            if self.depois:
                self.depois(self.r)
        else:
            self.api.gh(*args)
            self.r[EVENTOS].append(dict(self.r[EVENTOS][0], id=13))

    def agenda(self):
        passo.automatico(self.api, 12, "agenda", HEAD)

    def edicoes(self):
        return [e[3:] for e in self.api.efeitos if e[0] == "pr"]

    def interromper(self, corte):
        def cortar(*args):
            self.escrever(*args)
            if args[3] == ("--remove-label" if corte == "retirada" else "--add-label"):
                raise Interrompido

        if corte == "recibo":
            self.api.interromper_apos_gravar()
        with patch.object(passo, "exigir", side_effect=cortar), self.assertRaises(Interrompido):
            self.agenda()


class Repor(Cenario):
    def test_uma_reposicao_por_head_mesmo_se_a_etiqueta_ficar(self):
        for _ in range(3):
            self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])
        self.assertEqual(self.r[PR]["labels"], [dict(name=REVIEW)])
        self.assertIn(HEAD, self.r[COMENTARIOS][0]["body"])
        self.assertIn("chief", self.r[COMENTARIOS][-1]["body"])
        self.r[ROTA] = pagina()
        self.r[PR]["head"]["sha"] = VELHO
        passo.automatico(self.api, 12, "agenda", VELHO)
        self.assertEqual(len(self.edicoes()), 4)

    def test_corte_apos_cada_escrita_nao_retoma(self):
        for corte in ("recibo", "retirada", "pedido"):
            with self.subTest(corte=corte):
                self.preparar()
                self.interromper(corte)
                feitas = self.edicoes()
                passo.automatico(self.api, 12, "retomar", HEAD)
                self.agenda()
                self.assertEqual(self.edicoes(), feitas)
                self.assertIn("chief", self.r[COMENTARIOS][-1]["body"])

    def test_recibo_basta_mesmo_com_atraso_edicao_ou_so_marca(self):
        for caso in ("atraso", "editado", "marca"):
            with self.subTest(caso=caso):
                self.preparar()
                self.agenda()
                m = self.r[COMENTARIOS][0]
                if caso == "atraso":
                    self.r[EVENTOS] = self.r[EVENTOS][:1]
                else:
                    corpo = m["body"].splitlines()[0] + "\nPedido: 13"
                    m.update(
                        body=corpo if caso == "editado" else corpo.splitlines()[0],
                        created_at="2026-01-01T00:00:00Z",
                        updated_at="2026-01-02T00:00:00Z",
                    )
                self.agenda()
                self.assertEqual(len(self.edicoes()), 2)
                self.assertIn("chief", self.r[COMENTARIOS][-1]["body"])

    def test_nao_desfaz_retirada_humana_apos_recibo(self):
        self.interromper("recibo")
        self.r[PR]["labels"] = []
        self.r[EVENTOS].append(dict(self.r[EVENTOS][0], id=15, event="unlabeled", actor=dict(login="outro", id=2)))
        self.agenda()
        self.assertFalse(self.edicoes())

    def revisao_concluida(self, recursos):
        recursos[ROTA] = pagina(dict(rodada("completed", HEAD), conclusion="success"))
        recursos["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="success")]
        )

    def test_revisao_concluida_na_ultima_lista_impede_adicao(self):
        self.depois = lambda r: self.api.trocar_depois(FIX, self.revisao_concluida)
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW)])

    def test_sem_cota_nao_gasta_tentativa(self):
        for teto, usadas in (("0", 0), ("2", 2)):
            with patch.dict(os.environ, FABRICA_TETO=teto):
                self.hoje.return_value = usadas
                self.agenda()
                self.assertFalse(self.edicoes())
                self.assertNotIn("fabrica:reposicao", str(self.r[COMENTARIOS]))
        with patch.dict(os.environ, FABRICA_TETO="3"):
            self.agenda()
        self.assertEqual(len(self.edicoes()), 2)

    def test_bloqueada_com_execucao_sem_parecer(self):
        self.revisao_concluida(self.r)
        self.r[PR]["labels"].append(dict(name="agent:blocked"))
        self.agenda()
        self.assertIn(passo.entrada.REPETIDA, self.r[COMENTARIOS][0]["body"])

    def test_parada_humana_nao_manda_aguardar_revisao_ausente(self):
        self.r[PR]["labels"].append(dict(name="needs-a-human"))
        self.agenda()
        self.assertIn("sem execução", self.r[COMENTARIOS][0]["body"])
        passo.automatico(self.api, 12, "labeled", HEAD)
        self.assertIn("sem execução", self.r[COMENTARIOS][0]["body"])

    def test_retirada_posterior_ao_pedido_nao_dispara_outra_reposicao(self):
        self.agenda()
        self.escrever("pr", "edit", "12", "--remove-label", REVIEW)
        self.agenda()
        self.assertEqual(self.edicoes().count(("--add-label", REVIEW)), 1)
        self.assertFalse(self.r[PR]["labels"])

    def test_recibo_sem_reposicao_possivel_conserva_o_aviso_de_noventa_minutos(self):
        self.interromper("recibo")
        self.r[ROTA] = pagina(rodada("queued"))
        with patch.object(passo, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime.fromisoformat("2000-01-01T01:29:59Z")
            self.agenda()
            self.assertEqual(len(self.r[COMENTARIOS]), 1)
            relogio.now.return_value = datetime.fromisoformat("2000-01-01T01:30:00Z")
            self.agenda()
        self.assertIn("reserva longa", self.r[COMENTARIOS][-1]["body"])
        self.assertFalse(self.edicoes())

    def test_recibo_nao_confirmado_nao_retira_e_avisa(self):
        with patch.object(passo, "reposta", return_value=None):
            self.agenda()
        self.assertIn("fabrica:reposicao", self.r[COMENTARIOS][0]["body"])
        self.assertIn("reserva longa", self.r[COMENTARIOS][-1]["body"])
        self.assertFalse(self.edicoes())

    def test_revisao_reposta_que_rodou_sem_parecer_mostra_o_motivo_real(self):
        self.agenda()
        self.escrever("pr", "edit", "12", "--remove-label", REVIEW)
        self.r[ROTA] = pagina(dict(rodada("completed", HEAD), conclusion="success"))
        self.r["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="success")]
        )
        self.agenda()
        self.assertIn(passo.entrada.REPETIDA, self.r[COMENTARIOS][-1]["body"])
        self.assertEqual(self.edicoes().count(("--add-label", REVIEW)), 1)

    def test_so_a_agenda_e_a_partir_de_vinte_minutos(self):
        passo.automatico(self.api, 12, "labeled", HEAD)
        with patch.object(passo, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime.fromisoformat("2000-01-01T00:19:59Z")
            self.agenda()
            self.assertFalse(self.api.efeitos)
            relogio.now.return_value = datetime.fromisoformat("2000-01-01T00:20:00Z")
            self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])

    def test_sem_pat_nao_tira_nem_dispara_com_token_do_workflow(self):
        with patch.dict(os.environ, MUTACAO_PAT=""):
            self.agenda()
        self.assertFalse(self.edicoes())

    def test_edicoes_usam_pat_da_agenda_nao_token_do_workflow(self):
        yaml = Path(".github/workflows/agent-promote-queued.yml").read_text()
        job = yaml.split("  retomar:", 1)[1].split("  etapas:", 1)[0]
        self.assertIn("MUTACAO_PAT: " + "$" + "{{ secrets.FACTORY_PAT }}", job)

        self.assertIn("FABRICA_TETO: ${{ vars.FABRICA_TETO }}", job)

        def executar(*args):
            self.exigir(*args)
            self.escrever(*args)

        with (
            patch.object(passo, "exigir", side_effect=executar),
            patch.object(passo.subprocess, "run", return_value=CompletedProcess([], 0, "", "")) as rodar,
        ):
            self.agenda()
        self.assertEqual(len(rodar.call_args_list), 2)
        for chamada in rodar.call_args_list:
            self.assertEqual(chamada.kwargs["env"]["GH_TOKEN"], "pat-sintetico")
        self.assertEqual(rodar.call_args.args[0], ["gh", "pr", "edit", "12", "--add-label", REVIEW])

    def test_sem_prova_nao_retira(self):
        for dados in [
            pagina(rodada(s)) for s in ("queued", "in_progress", "waiting", "pending", "requested", "novo")
        ] + [dict(pagina(), total_count=1)]:
            with self.subTest(dados=dados):
                self.r[ROTA] = dados
                self.agenda()
                self.assertFalse(self.edicoes())

    def test_conserto_em_curso_impede_a_reposicao(self):
        self.r[FIX] = pagina(rodada("in_progress"))
        self.agenda()
        self.assertFalse(self.edicoes())
        self.r[FIX] = pagina(rodada("completed"))
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])

    def test_falha_da_api_nao_repoe(self):
        self.api.trocar_depois(ROTA, ErroDoGitHub("indisponível"))
        with self.assertRaisesRegex(ErroDoGitHub, "indisponível"):
            self.agenda()
        self.assertFalse(self.edicoes())

    def test_falha_ao_ler_jobs_e_lista_truncada_nao_autorizam(self):
        self.r[ROTA] = pagina(dict(rodada("completed"), conclusion="success"))
        self.api.trocar_depois(ROTA, ErroDoGitHub("sem jobs"))
        with self.assertRaisesRegex(ErroDoGitHub, "sem jobs"):
            self.agenda()
        self.r["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=2, jobs=[dict(name="review", conclusion="skipped")]
        )
        with self.assertRaisesRegex(ErroDoGitHub, "incompleta"):
            self.agenda()
        self.assertFalse(self.api.efeitos)

    def test_outra_etiqueta_junto_do_pedido_nunca_retira_nem_cria_recibo(self):
        for nomes in (
            (REVIEW, "precisa-atualizar"),
            ("precisa-atualizar", REVIEW),
            (REVIEW, "acompanhamento"),
            ("acompanhamento", REVIEW),
        ):
            with self.subTest(nomes=nomes):
                self.preparar()
                self.r[PR]["labels"] = [dict(name=nome) for nome in nomes]
                for _ in range(3):
                    self.agenda()
                self.assertEqual(self.r[PR]["labels"], [dict(name=nome) for nome in nomes])
                self.assertFalse(self.edicoes())
                self.assertEqual(len(self.r[COMENTARIOS]), 1)
                self.assertNotIn("fabrica:reposicao", self.r[COMENTARIOS][0]["body"])

    def test_sem_id_nao_gasta_tentativa(self):
        self.r[EVENTOS][0]["id"] = None
        self.agenda()
        self.assertNotIn("fabrica:reposicao", str(self.r[COMENTARIOS]))
        self.assertFalse(self.edicoes())

    def test_sem_autorizacao_ou_com_outro_trabalho_nao_retira(self):
        with patch.object(passo.entrada, "permissao_por_id", return_value="read"):
            self.agenda()
        for marca in ("agent:implement", "agent:in-progress", "outra"):
            self.r[PR]["labels"] = [dict(name=REVIEW), dict(name=marca)]
            self.agenda()
        self.assertFalse(self.edicoes())

    def test_corte_com_run_novo_espera_sem_repetir(self):
        self.interromper("retirada")
        for status in ("queued", "in_progress"):
            self.r[ROTA] = pagina(rodada(status))
            self.agenda()
        self.r[ROTA] = pagina(dict(rodada("completed", HEAD), conclusion="success"))
        self.r["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="success")]
        )
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW)])

    def test_falha_depois_de_retirar_conserva_recibo_e_nao_tenta_na_agenda_seguinte(self):
        self.depois = lambda r: self.api.trocar_depois(ROTA, ErroDoGitHub("sem rede"))
        with self.assertRaisesRegex(ErroDoGitHub, "sem rede"):
            self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW)])
        self.assertIn("chief", self.r[COMENTARIOS][0]["body"])
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW)])

    def test_job_pulado_no_head_impede_reposicao(self):
        self.r[ROTA] = pagina(dict(rodada("completed", HEAD), conclusion="success"))
        self.r["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="skipped")]
        )
        self.agenda()
        self.assertFalse(self.edicoes())

    def test_revisao_iniciada_ou_limite_nao_repete(self):
        run = dict(rodada("completed", HEAD), conclusion="success")
        self.r[ROTA] = pagina(run)
        self.r["actions/runs/1/jobs?per_page=100"] = dict(
            total_count=1, jobs=[dict(name="review", conclusion="success")]
        )
        self.agenda()
        self.assertFalse(self.edicoes())
        self.r[ROTA] = pagina(dict(run, head_sha=VELHO), dict(run, id=2, head_sha=VELHO))
        self.r["actions/runs/2/jobs?per_page=100"] = self.r["actions/runs/1/jobs?per_page=100"]
        self.agenda()
        self.assertFalse(self.edicoes())

    def test_mudancas_durante_a_decisao_e_entre_as_duas_escritas(self):
        for alterar in (
            lambda r: r[PR]["head"].update(sha=VELHO),
            lambda r: r[PR].update(draft=True),
            lambda r: r[PR]["base"].update(ref="outra"),
            lambda r: r[PR].update(body="mudou"),
            lambda r: r[PR].update(auto_merge=True),
            lambda r: r[PR]["labels"].append(dict(name="agent:in-progress")),
            lambda r: r[PR].update(state="closed"),
            lambda r: r[PR]["labels"].append(dict(name="needs-a-human")),
            lambda r: r[PR]["labels"].append(dict(name="agent:blocked")),
            lambda r: r[EVENTOS].append(dict(r[EVENTOS][0], id=22)),
            lambda r: r.update({ROTA: pagina(rodada("queued"))}),
            lambda r: r[PR + "/reviews"].append(dict(registro(HEAD), commit_id=HEAD)),
        ):
            for depois in (False, True):
                with self.subTest(alterar=alterar, depois=depois):
                    self.conferir_corrida(alterar, depois)

    def conferir_corrida(self, alterar, depois):
        self.preparar()
        if depois:
            self.depois = alterar
        else:
            self.api.trocar_depois(ROTA, alterar)
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW)] if depois else [])

    def test_bloqueada_com_pedido_sem_execucao_nao_manda_aguardar(self):
        self.r[PR]["labels"].append(dict(name="agent:blocked"))
        self.agenda()
        texto = self.r[COMENTARIOS][0]["body"]
        self.assertIn("sem execução", texto)
        self.assertIn("Quem resolve: chief", texto)
        self.assertNotIn("revisão em curso", texto)
        self.r[ROTA] = pagina(rodada("in_progress", HEAD))
        self.agenda()
        self.assertIn("bloqueio com reserva", self.r[COMENTARIOS][0]["body"])
        self.assertFalse(self.edicoes())

    def test_parada_humana_com_trabalho_rodando_diz_o_que_esta_em_curso(self):
        for marca, fluxo, motivo in (
            (REVIEW, ROTA, "revisão em curso"),
            ("agent:implement", FIX, "conserto em curso"),
            ("agent:in-progress", FIX, "conserto em curso"),
        ):
            with self.subTest(marca=marca):
                self.preparar()
                self.r[PR]["labels"] = [dict(name="needs-a-human"), dict(name=marca)]
                self.r[fluxo] = pagina(rodada("in_progress", HEAD))
                self.agenda()
                texto = self.r[COMENTARIOS][0]["body"]
                self.assertIn(motivo, texto)
                self.assertIn("Quem resolve: Fábrica", texto)

    def test_bloqueada_com_conserto_reservado_nao_diz_que_falta_execucao(self):
        for marca in ("agent:implement", "agent:in-progress"):
            with self.subTest(marca=marca):
                self.preparar()
                self.r[PR]["labels"] += [dict(name="agent:blocked"), dict(name=marca)]
                self.agenda()
                self.assertIn("bloqueio com reserva", self.r[COMENTARIOS][0]["body"])

    def test_fechamento_invalido_e_recusa_de_desarmar_aparecem_juntos(self):
        self.r[PR]["labels"] = []
        self.r[PR + "/reviews"] = [dict(registro(HEAD), commit_id=HEAD)]

        def recusar(*args):
            if args == FUSAO:
                self.r[PR].update(state="closed", merged=False)
            else:
                self.assertEqual(args[-1], "--disable-auto")
                raise SystemExit("desarme recusado")

        with patch.object(passo, "exigir", side_effect=recusar), self.assertRaises(SystemExit) as erro:
            self.agenda()
        self.assertIn("fechada sem mescla confirmada", str(erro.exception))
        self.assertIn("desarme recusado", str(erro.exception))
