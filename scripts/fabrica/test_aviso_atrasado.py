import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import entrada, estado, passo, reserva_pr
from scripts.fabrica.simulador import Interrompido
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.fabrica.test_passo import FUSAO, HEAD, RAMO, REPO, VELHO, simulado
from scripts.freios.github_api import ErroDoGitHub

REVIEW = "agent:review"
FIX = "agent:implement"
ANTES = "2026-12-30T08:29:51Z"
DEPOIS = "2026-12-30T08:36:34Z"


class AvisoAtrasado(unittest.TestCase):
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
        self.api.recursos["issues/12/events"] = []
        self.api.recursos["labels"] = [dict(name=n) for n in (estado.ATIVA, estado.BLOQUEIO)]
        self.enterContext(patch.object(reserva_pr, "Cliente", return_value=self.api))
        self.enterContext(patch.object(estado, "gh", side_effect=self.gh))
        self.pedir(REVIEW)

    def gh(self, *args):
        if args[3] == "--remove-label":
            self.pr["labels"].remove(dict(name=args[-1]))
            self.api.efeitos.append(args)
        else:
            self.api.gh(*args)

    def pedir(self, nome, quando=ANTES):
        self.pr["labels"] = [dict(name=nome)]
        self.pr["updated_at"] = quando
        pedido = dict(event="labeled", actor=dict(id=1), created_at=quando, label=dict(name=nome))
        self.api.recursos["issues/12/events"].append(pedido)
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
        return self.saida.read_text()

    def obsoleto(self):
        with patch("builtins.print") as log:
            self.assertEqual(self.executar(), "")
            self.assertIn("obsoleto", str(log.call_args))
        self.assertEqual(self.api.efeitos, [])

    def test_1235_recusa_antiga_nao_bloqueia_e_evento_novo_assume(self):
        self.evento["pull_request"]["head"]["sha"] = VELHO
        self.pr["labels"] = []
        self.env.update(LIBERADO="", MOTIVO="a PR mudou depois da etiqueta; ponha a etiqueta de novo")
        self.obsoleto()
        self.api.recursos["issues/12/events"].append(
            dict(event="unlabeled", label=dict(name=REVIEW), created_at=DEPOIS)
        )
        self.api.recursos[f"pulls?state=open&head=itsfromvinicius:{RAMO}&per_page=2"] = [self.pr]
        with (
            patch.object(entrada, "permissao_por_id", return_value="write"),
            patch.object(passo, "exigir", self.api.gh),
            patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"),
        ):
            passo.continuar(self.api, RAMO, "agent-review.yml", dict(HEAD_SHA=HEAD, CONCLUSAO="success"))
        self.assertEqual(self.api.efeitos, [FUSAO])

    def test_pedido_novo_assume_sem_herdar_recusa(self):
        self.pedir(REVIEW, DEPOIS)
        self.env.update(LIBERADO="sim", MOTIVO="")
        self.api.recursos["actions/runs/42"]["created_at"] = DEPOIS
        self.assertEqual(self.executar(), "liberado=sim\n")
        self.assertEqual(self.pr["labels"], [dict(name=estado.ATIVA)])

    def test_1227_teto_vigente_bloqueia_e_diz_quem_resolve_uma_vez(self):
        with patch.object(entrada, "execucoes", side_effect=[[HEAD, VELHO], []]):
            motivo = entrada.teto_da_pr(self.api, self.pr, REVIEW, "42")
        self.assertIn("teto de rodadas", motivo)
        self.env.update(LIBERADO="", MOTIVO=motivo)
        for _ in range(2):
            self.assertEqual(self.executar(), "")
        self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])
        (aviso,) = self.api.recursos["issues/12/comments"]
        for trecho in ("Estado da PR", motivo, "Quem resolve: chief", HEAD):
            self.assertIn(trecho, aviso["body"])

    def test_conserto_recusado_com_resposta_perdida_nao_duplica_comentario(self):
        self.pedir(FIX)
        self.env.update(LIBERADO="", MOTIVO="sem escrita")
        self.api.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            self.executar()
        self.assertEqual(self.executar(), "")
        self.assertEqual(len(self.api.recursos["issues/12/comments"]), 1)
        self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])

    def test_reserva_trocada_entre_leituras_nao_e_consumida(self):
        def repor(recursos):
            recursos["issues/12/events"][-1]["created_at"] = DEPOIS

        self.api.trocar_depois("issues/12/events", repor)
        self.obsoleto()

    def test_aviso_nao_assume_etiqueta_de_outra_pessoa(self):
        self.api.recursos["issues/12/events"][0]["actor"]["id"] = 2
        self.obsoleto()

    def test_conserto_desarma_antes_de_reservar(self):
        self.pedir(FIX)
        self.pr["auto_merge"] = True
        with patch.object(estado, "gh") as gh:
            self.assertEqual(self.executar(), "liberado=sim\n")
        self.assertEqual(
            [x.args for x in gh.call_args_list],
            [
                ("pr", "merge", "12", "--disable-auto"),
                ("pr", "edit", "12", "--add-label", estado.ATIVA),
                ("pr", "edit", "12", "--remove-label", FIX),
            ],
        )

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
        self.api.recursos["issues/12/events"].clear()
        with self.assertRaisesRegex(RuntimeError, "origem"):
            self.executar()
        self.assertEqual(self.api.efeitos, [])

    def test_resultado_ausente_ambiguo_ou_invalido_nao_libera(self):
        for dados in (dict(LIBERADO=""), dict(LIBERADO="não"), dict(LIBERADO="sim", MOTIVO="teto")):
            self.env.update(dados)
            with self.assertRaises(ValueError):
                self.executar()
        self.assertEqual(self.api.efeitos, [])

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
