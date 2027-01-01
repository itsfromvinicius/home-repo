import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import entrada, estado, laco, passo, reserva_pr
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.fabrica.test_passo import FUSAO, HEAD, RAMO, REPO, VELHO, simulado
from scripts.freios.github_api import ErroDoGitHub

REVIEW = "agent:review"
FIX = "agent:implement"
ANTES = "2026-12-30T08:29:51Z"
DEPOIS = "2026-12-30T08:36:34Z"


class Reserva(unittest.TestCase):
    def setUp(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.saida = pasta / "saida"
        self.env = dict(
            GITHUB_REPOSITORY=REPO,
            GITHUB_OUTPUT=str(self.saida),
            GITHUB_EVENT_PATH=str(pasta / "evento"),
            GITHUB_RUN_ID="42",
            GITHUB_RUN_ATTEMPT="1",
            LIBERADO="sim",
            MOTIVO="",
            LIMPO="",
        )
        self.api = simulado()
        self.pr = self.api.recursos["pulls/12"]
        self.api.recursos["actions/runs/42"] = dict(created_at=ANTES)
        self.eventos = self.api.recursos["issues/12/events"] = []
        self.api.recursos["labels"] = [dict(name=n) for n in (estado.ATIVA, estado.BLOQUEIO)]
        self.enterContext(patch.object(reserva_pr, "Cliente", return_value=self.api))
        self.enterContext(patch.object(estado, "gh", side_effect=self.gh))
        self.pedir(REVIEW)

    def gh(self, *args):
        if args[1] == "comment":
            self.api.pedir("POST", f"issues/{args[2]}/comments", {"body": args[-1]})
        elif args[3] == "--disable-auto":
            self.pr["auto_merge"] = None
            self.api.efeitos.append(args)
        elif args[3] == "--remove-label":
            self.pr["labels"].remove(dict(name=args[-1]))
            self.api.efeitos.append(args)
        else:
            self.api.gh(*args)
            self.eventos.append(dict(id=77, event="labeled", label=dict(name=args[-1]), created_at=DEPOIS))

    def pedir(self, nome, quando=ANTES):
        self.pr["labels"] = [dict(name=nome)]
        self.pr["updated_at"] = quando
        pedido = dict(event="labeled", actor=dict(id=1), created_at=quando, label=dict(name=nome))
        self.eventos.append(pedido)
        self.evento = dict(
            action="labeled",
            repository=dict(default_branch="main"),
            pull_request=deepcopy(self.pr),
            sender=dict(id=1),
            label=pedido["label"],
        )

    def executar(self):
        Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(self.evento))
        self.saida.write_text("")
        reserva_pr.main(self.env)
        return self.saida.read_text().removeprefix("identidade=77\n")

    def obsoleto(self):
        with patch("builtins.print") as log:
            self.assertEqual(self.executar(), "")
            self.assertIn("obsoleto", str(log.call_args))
        self.assertEqual(self.api.efeitos, [])


class AvisoAtrasado(Reserva):
    def test_1235_recusa_antiga_nao_bloqueia_e_evento_novo_assume(self):
        self.evento["pull_request"]["head"]["sha"] = VELHO
        self.pr["labels"] = []
        self.env.update(LIBERADO="", MOTIVO="a PR mudou depois da etiqueta; ponha a etiqueta de novo")
        self.obsoleto()
        self.eventos.append(dict(event="unlabeled", label=dict(name=REVIEW), created_at=DEPOIS))
        self.api.recursos[f"pulls?state=open&head=itsfromvinicius:{RAMO}&per_page=2"] = [self.pr]
        with (
            patch.object(entrada, "permissao_por_id", return_value="write"),
            patch.object(passo, "exigir", self.api.gh),
            patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"),
        ):
            passo.continuar(self.api, RAMO, "agent-review.yml", dict(HEAD_SHA=HEAD, CONCLUSAO="success"))
        self.assertEqual(self.api.efeitos, [FUSAO])

    def test_filtro_da_agenda_inclui_bloqueada_mas_nao_fork_ou_rascunho(self):
        filtro = jobs("promote-queued")[1]["listar"].split("jq -c '")[1].split("'")[0]
        pr = dict(self.pr, labels=[dict(name=estado.BLOQUEIO)])
        fork = dict(pr, head=dict(pr["head"], repo=dict(full_name="outro/fork")))
        paginas = [[fork, dict(pr, draft=True)], [pr]]
        saida = subprocess.check_output(
            ["jq", "-c", filtro], input=json.dumps(paginas), text=True, env=dict(GITHUB_REPOSITORY=REPO)
        )
        self.assertEqual(json.loads(saida), [dict(number=12, ramo=RAMO, sha=HEAD)])

    def test_1227_teto_vigente_bloqueia_e_diz_quem_resolve_uma_vez(self):
        self.api.recursos["pulls/12/reviews"] = []
        self.api.recursos[f"commits/{HEAD}/check-runs?per_page=100"] = dict(check_runs=[])
        self.pr["auto_merge"] = True
        self.api.recursos["labels"] = []
        original = self.api.pedir

        def pedir(metodo, rota, corpo=None):
            if (metodo, rota) == ("POST", "labels"):
                self.api.recursos["labels"].append(corpo)
                return None
            return original(metodo, rota, corpo)

        with (
            patch.object(entrada, "execucoes", side_effect=[[laco.Rodada(VELHO, True)] * 2, []] * 4),
            patch.object(entrada, "permissao_por_id", return_value="write"),
            patch.object(self.api, "pedir", side_effect=pedir),
        ):
            motivo = entrada.teto_da_pr(self.api, self.pr, REVIEW, "42")
            self.assertIn("teto de rodadas", motivo)
            self.env.update(LIBERADO="", MOTIVO=motivo)
            self.assertEqual(self.executar(), "")
            self.assertEqual(
                self.api.recursos["labels"],
                [dict(name=estado.BLOQUEIO, color="B60205")],
            )
            self.assertFalse(self.pr["auto_merge"])
            self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])
            (registro,) = self.api.recursos["issues/12/comments"]
            self.assertIn(motivo, registro["body"])
            for acao in ("agenda", "labeled", "agenda"):
                passo.automatico(self.api, 12, acao, HEAD)
                anterior, aviso = self.api.recursos["issues/12/comments"]
                self.assertEqual(anterior, registro)
                self.assertIn("Parada ·", anterior["body"])
                for trecho in ("Estado da PR", motivo, "Quem resolve: chief", HEAD):
                    self.assertIn(trecho, aviso["body"])

    def test_reserva_trocada_entre_leituras_nao_e_consumida(self):
        def repor(recursos):
            recursos["issues/12/events"][-1]["created_at"] = DEPOIS

        self.api.trocar_depois("issues/12/events", repor)
        self.obsoleto()

    def test_conserto_desarma_antes_de_reservar(self):
        self.pedir(FIX)
        self.pr["auto_merge"] = True
        self.assertEqual(self.executar(), "liberado=sim\n")
        desarme, adicionar, retirar = self.api.efeitos
        self.assertEqual(desarme, ("pr", "merge", "12", "--disable-auto"))
        self.assertEqual(adicionar[3:], ("--add-label", estado.ATIVA))
        self.assertEqual(retirar[3:], ("--remove-label", FIX))

    def test_obsoleto_nem_consumir_nem_despachar(self):
        for nome in (FIX, REVIEW):
            self.pedir(nome)
            original = deepcopy(self.pr)
            for troca in (
                dict(state="closed"),
                dict(draft=True),
                dict(base={"ref": "outra"}),
                dict(labels=[]),
                dict(labels=[dict(name=estado.ATIVA)]),
                dict(head=dict(original["head"], sha=VELHO)),
                dict(head=dict(original["head"], repo=dict(full_name="fork/repo"))),
            ):
                with self.subTest(nome=nome, troca=troca):
                    self.pr.update(troca)
                    self.obsoleto()
                    self.pr.update(original)

    def test_reposta_no_mesmo_sha_nao_pertence_ao_aviso_antigo(self):
        antigo = self.evento
        self.pedir(REVIEW, DEPOIS)
        self.evento = antigo
        self.env.update(LIBERADO="", LIMPO="sim")
        self.obsoleto()

    def test_reservas_indistinguiveis_ou_historico_ausente_param_com_erro(self):
        self.pedir(REVIEW)
        with self.assertRaisesRegex(RuntimeError, "mesmo segundo"):
            self.executar()
        self.eventos.clear()
        with self.assertRaisesRegex(RuntimeError, "origem"):
            self.executar()

    def test_resultado_ausente_ambiguo_ou_invalido_nao_libera(self):
        for dados in (dict(LIBERADO=""), dict(LIBERADO="não"), dict(LIBERADO="sim", MOTIVO="teto")):
            self.env.update(dados)
            with self.assertRaises(ValueError):
                self.executar()
        self.assertEqual(self.api.efeitos, [])

    def test_inicio_da_execucao_posterior_a_etiqueta_e_outras_marcas(self):
        self.api.recursos["actions/runs/42"]["created_at"] = DEPOIS
        self.eventos.append(dict(event="labeled", actor=dict(id=2), created_at=DEPOIS, label=dict(name=FIX)))
        self.assertEqual(self.executar(), "liberado=sim\n")

    def test_retirada_e_reposicao_no_mesmo_segundo_da_retirada(self):
        self.eventos.append(dict(event="unlabeled", created_at=DEPOIS, label=dict(name=REVIEW)))
        self.pedir(REVIEW, DEPOIS)
        self.api.recursos["actions/runs/42"]["created_at"] = DEPOIS
        self.assertEqual(self.executar(), "liberado=sim\n")

    def test_retirada_no_historico_mesmo_se_a_pr_ainda_mostra_a_reserva(self):
        self.eventos[0]["event"] = "unlabeled"
        self.obsoleto()

    def test_id_menor_e_rascunho_que_ficou_pronto(self):
        for outro in (0, 2):
            self.evento["sender"]["id"] = outro
            self.obsoleto()
        self.evento["sender"]["id"] = 1
        self.evento["pull_request"]["draft"] = True
        self.obsoleto()

    def test_descartada_nao_gasta_a_proxima_rodada(self):
        for fluxo in ("review", "implement-pr"):
            arquivo = f"agent-{fluxo}.yml"
            rota = f"actions/workflows/{arquivo}/runs?branch={RAMO}&event=pull_request&per_page=100&page=1"
            antiga = dict(id=42, head_sha=HEAD, conclusion="success", path=f".github/workflows/{arquivo}")
            self.api.recursos[rota] = dict(
                workflow_runs=[antiga, dict(antiga, id=41, head_sha=VELHO)] if fluxo == "review" else []
            )
            dados = dict(jobs=[dict(name=fluxo, conclusion="skipped")])
            if fluxo == "review":
                self.api.recursos["actions/runs/42/jobs?per_page=100"] = dados
                self.api.recursos["actions/runs/41/jobs?per_page=100"] = dict(
                    jobs=[dict(name=fluxo, conclusion="success")]
                )
            with patch.object(entrada, "gh", return_value=dados) as gh:
                self.assertFalse(entrada.gastou(REPO, antiga))
                gh.return_value = dict(dados, total_count=2)
                self.assertTrue(entrada.gastou(REPO, antiga))
                gh.side_effect = subprocess.CalledProcessError(1, "gh")
                self.assertTrue(entrada.gastou(REPO, antiga))
            if fluxo == "review":
                self.assertEqual([um.head for um in entrada.execucoes(self.api, arquivo, self.pr)], [VELHO])
        self.assertIsNone(entrada.teto_da_pr(self.api, self.pr, REVIEW, "43"))

    def test_trava_apos_reservar_e_antes_de_publicar(self):
        for troca in (
            dict(state="closed"),
            dict(draft=True),
            dict(head=dict(self.pr["head"], sha=VELHO)),
            estado.PESSOA,
            estado.BLOQUEIO,
        ):
            with self.subTest(troca=troca):
                self.conferir_corrida(troca)

    def conferir_corrida(self, troca):
        self.pr.update(deepcopy(self.evento["pull_request"]))
        self.eventos[1:] = []

        def mudar(*args):
            self.gh(*args)
            if args[3] == "--add-label":
                if not isinstance(troca, str):
                    self.pr.update(troca)
                    return
                self.pr["labels"].append(dict(name=troca))

        with patch.object(estado, "gh", side_effect=mudar):
            self.assertEqual(self.executar(), "")
        self.assertNotIn(dict(name=estado.ATIVA), self.pr["labels"])
        if isinstance(troca, str):
            self.assertIn(dict(name=troca), self.pr["labels"])
        self.pr["labels"] = [m for m in self.pr["labels"] if m["name"] != REVIEW] + [dict(name=estado.ATIVA)]
        with self.assertRaises(SystemExit):
            reserva_pr.vigiar(self.api, self.evento, "77", HEAD)
        antes = self.api.efeitos.copy()
        with self.assertRaises(SystemExit):
            reserva_pr.main(dict(self.env, IDENTIDADE="77", PONTA=HEAD, FAILED="true"), ["vigiar", "fim"])
        self.assertEqual(self.api.efeitos, antes)

    def test_publicar_e_finalizar_exigem_a_mesma_ocorrencia(self):
        self.executar()
        self.assertEqual(self.saida.read_text(), "identidade=77\nliberado=sim\n")
        env = dict(self.env, IDENTIDADE="77", PONTA=HEAD)
        reserva_pr.main(env, ["vigiar"])
        self.eventos[-1]["id"] = 78
        with self.assertRaisesRegex(SystemExit, "reserva mudou"):
            reserva_pr.main(env, ["vigiar"])
        for fluxo in ("review", "implement-pr"):
            for nome in ("publish", "finish"):
                job = jobs(fluxo)[1][nome]
                self.assertIn("IDENTIDADE: ${{ needs.liberar.outputs.identidade }}", job)
                mutacoes = [p for p in job.split("      - name: ")[1:] if "secrets.FACTORY_PAT" in p]
                self.assertTrue(mutacoes)
                for passo_yaml in mutacoes:
                    self.assertIn("run: |\n          python3 -m scripts.fabrica.reserva_pr vigiar", passo_yaml)

    def test_finish_solte_so_a_propria_reserva(self):
        self.executar()
        env = dict(self.env, IDENTIDADE="77", PONTA=HEAD, FAILED="false")
        reserva_pr.main(env, ["vigiar", "fim"])
        self.assertEqual(self.pr["labels"], [])

    def test_apos_desarmar_a_trava_vence(self):
        self.pr["auto_merge"] = True

        def travar(*args):
            self.gh(*args)
            self.pr["labels"].append(dict(name=estado.PESSOA))

        with patch.object(estado, "gh", side_effect=travar):
            self.assertEqual(self.executar(), "")
        self.assertEqual(self.api.efeitos, [("pr", "merge", "12", "--disable-auto")])

    def test_push_conserva_pedido_mas_agenda_avisa(self):
        self.evento["pull_request"]["head"]["sha"] = VELHO
        self.eventos[0]["created_at"] = "2000-01-01T00:00:00Z"
        self.obsoleto()
        for _ in range(2):
            passo.automatico(self.api, 12, "agenda", HEAD)
        (aviso,) = self.api.recursos["issues/12/comments"]
        self.assertIn("Quem resolve: chief", aviso["body"])
        self.assertEqual(self.pr["labels"], [dict(name=REVIEW)])

    def test_campos_ausentes_sao_erro(self):
        for obj, chave in ((self.pr, "auto_merge"), (self.pr["head"], "repo")):
            valor = obj.pop(chave)
            with self.assertRaises(KeyError):
                self.executar()
            obj[chave] = valor
        with patch.object(entrada, "gh", return_value=dict(permission="write")) as gh:
            with self.assertRaises(KeyError):
                entrada.permissao_confirmada(REPO, dict(login="x", id=1))
            gh.return_value["user"] = {}
            with self.assertRaises(KeyError):
                entrada.permissao_confirmada(REPO, dict(login="x", id=1))
            gh.return_value["user"] = None
            self.assertFalse(entrada.permissao_confirmada(REPO, dict(login="x", id=1)))

    def test_modulo_sem_decisao_falha_antes_da_api(self):
        Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(self.evento))
        resultado = subprocess.run(
            ["python3", "-m", "scripts.fabrica.reserva_pr"],
            env=dict(self.env, LIBERADO=""),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(resultado.returncode, 0)
        self.assertIn("admissão ausente", resultado.stderr)

    def test_limpo_vigente_so_retira_a_revisao(self):
        self.env.update(LIBERADO="", LIMPO="sim")
        self.assertEqual(self.executar(), "")
        self.assertEqual(self.api.efeitos, [("pr", "edit", "12", "--remove-label", REVIEW)])

    def test_troca_durante_a_decisao(self):
        self.pedir(FIX)
        self.api.trocar_depois("pulls/12", lambda r: r["pulls/12"]["head"].update(sha=VELHO))
        self.obsoleto()

    def test_falha_de_leitura_nao_e_obsolescencia(self):
        self.api.trocar_depois("pulls/12", ErroDoGitHub("indisponível"))
        with self.assertRaisesRegex(ErroDoGitHub, "indisponível"):
            self.executar()
        self.assertFalse(self.api.efeitos)
        self.assertFalse(self.saida.read_text())

    def test_erro_na_admissao_nao_vira_recusa(self):
        self.evento["pull_request"]["user"] = dict(login="autor", id=1)
        self.evento["sender"]["login"] = "autor"
        Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(self.evento))
        with (
            patch.object(entrada, "gh", side_effect=subprocess.CalledProcessError(1, "gh")),
            patch.object(entrada, "execucoes_de_hoje", return_value=0),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                entrada.liberar(self.env)
        self.assertFalse(self.saida.exists())

    def test_so_a_reserva_confirmada_libera_o_trabalho(self):
        for fluxo in ("review", "implement-pr"):
            gate = jobs(fluxo)[1]["liberar"]
            self.assertIn("liberado: ${{ steps.reserva.outputs.liberado }}", gate)
            self.assertEqual(gate.count("if: steps.reserva.outputs.liberado"), 2)
            self.assertIn("python3 -m scripts.fabrica.reserva_pr", gate)
