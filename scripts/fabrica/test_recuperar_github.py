import contextlib
import io
from pathlib import Path
from unittest import mock

from scripts.fabrica import passo, recuperar_github as fluxo
from scripts.fabrica.test_passo import CORPO, HEAD, Cenario, GitHub, check
from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.registro_da_pr import EsperaRevisao, versao_do_corpo


class Api(GitHub):
    def __init__(self):
        super().__init__()
        self.checks[-1] = {**check("Registro da PR", "failure"), "id": 5, "app": {"slug": "github-actions"}}
        self.run = {
            "id": 1,
            "status": "completed",
            "conclusion": "failure",
            "head_sha": HEAD,
            "run_attempt": 1,
            "pull_requests": [{"number": 12}],
            "event": "pull_request",
            "path": ".github/workflows/registro-da-pr.yml",
        }
        self.job = {
            "id": 5,
            "head_sha": HEAD,
            "name": "Registro da PR",
            "conclusion": "failure",
            "completed_at": "2026-12-31T23:59:59Z",
        }
        self.anotacoes = [
            {
                "title": EsperaRevisao.titulo,
                "annotation_level": "failure",
                "message": f"{EsperaRevisao.motivo} Corpo: {versao_do_corpo(CORPO)}",
            }
        ]
        self.comentarios = []
        self.ativos = []
        self.incerto = False

    def todas(self, caminho):
        if caminho == "pulls":
            return [self.pr]
        if caminho == "issues/12/comments":
            return self.comentarios
        return super().todas(caminho)

    def pedir(self, metodo, caminho, corpo=None):
        if caminho == f"actions/workflows/registro-da-pr.yml/runs?head_sha={HEAD}&per_page=1":
            return {"workflow_runs": [self.run]}
        if caminho == f"actions/runs/1/attempts/{self.run['run_attempt']}/jobs":
            return {"jobs": [self.job], "total_count": 1}
        if caminho == "check-runs/5/annotations":
            return self.anotacoes
        if caminho.startswith("actions/runs?branch="):
            return {"workflow_runs": self.ativos}
        resultado = super().pedir(metodo, caminho, corpo)
        if metodo == "POST" and self.incerto:
            raise ErroDoGitHub("sem resposta")
        return resultado


class Recuperar(Cenario):
    def setUp(self):
        super().setUp()
        self.github = Api()
        self.depois = None

    def comentar(self, *args):
        self.assertEqual(args[:4], ("pr", "comment", "12", "--body"))
        self.github.comentarios.append({"body": args[-1], "author_association": "OWNER"})
        if self.depois:
            self.depois()
        return self.recusa

    def executar(self, evento="schedule", chave="ligada"):
        with (
            mock.patch.object(fluxo, "Cliente", return_value=self.github),
            mock.patch.object(passo, "gh", side_effect=self.comentar),
            mock.patch.object(passo, "subprocess", mock.Mock(run=self.diff)),
            mock.patch.object(passo.entrada, "permissao_por_id", return_value="write"),
            contextlib.redirect_stdout(io.StringIO()) as dito,
        ):
            fluxo.main({"GITHUB_EVENT_NAME": evento, "NUMERO": "12", "RECUPERAR_REGISTRO": chave})
        return dito.getvalue()

    def test_evento_e_agenda_dividem_o_recibo_ate_verde(self):
        self.assertIn("solicitada", self.executar("issue_comment"))
        self.assertIn("ocupada", self.executar())
        self.github.run["conclusion"] = "success"
        self.assertIn("sem falha", self.executar())
        self.assertEqual(self.github.refeitas, ["actions/runs/1/rerun"])
        self.assertEqual(len(self.github.comentarios), 1)

    def test_perdeu_resposta_do_post(self):
        self.github.incerto = True
        self.assertIn("efeito incerto", self.executar())
        self.assertIn("ocupada", self.executar("issue_comment"))
        self.assertEqual(self.github.refeitas, ["actions/runs/1/rerun"])

    def test_chave_e_concorrencia(self):
        self.assertEqual(self.executar(chave=""), "")
        self.assertEqual(self.executar("push"), "")
        self.assertIn("esperar", self.rodar(RECUPERAR_REGISTRO="ligada"))
        self.assertFalse(self.github.refeitas)
        pasta = Path(__file__).resolve().parents[2] / ".github/workflows"
        for nome in ("agent-loop", "reexecutar-registro-da-pr"):
            texto = (pasta / f"{nome}.yml").read_text(encoding="utf-8")
            self.assertIn("vars.RECUPERAR_REGISTRO == 'ligada'", texto)
        laco = (pasta / "agent-loop.yml").read_text(encoding="utf-8")
        self.assertIn("|| ':registro' }}", laco)
        self.assertIn("schedule|issue_comment) python3 -m scripts.fabrica.recuperar_github", laco)

    def test_erro_na_reserva_ou_ocupacao_tardia(self):
        self.recusa = (1, "não confirmado")
        self.assertIn("reserva não confirmada", self.executar())
        self.recusa = (0, "")
        self.github = Api()
        self.depois = lambda: self.github.pr["labels"].append({"name": "agent:blocked"})
        self.assertIn("ocupada", self.executar())
        self.assertFalse(self.github.refeitas)

    def test_nao_generaliza_para_outros_vermelhos(self):
        for mudar in (
            lambda g: g.anotacoes.clear(),
            lambda g: g.pr.update(body=CORPO + "\ncorpo novo"),
            lambda g: g.pr.update(body="cartão inválido"),
            lambda g: g.pr["labels"].append({"name": "agent:blocked"}),
            lambda g: g.arquivos[0].update(filename=".github/workflows/agent-loop.yml"),
            lambda g: g.checks[0].update(conclusion="failure"),
            lambda g: g.run.update(run_attempt=3),
            lambda g: g.run.update(pull_requests=[{"number": 13}]),
            lambda g: g.run.update(path="outro.yml"),
            lambda g: g.job.update(id=7),
            lambda g: g.job.update(completed_at="2027-01-01T00:00:01Z"),
            lambda g: g.revisoes.clear(),
            lambda g: g.ativos.append({"status": "queued"}),
        ):
            with self.subTest(linha=mudar.__code__.co_firstlineno):
                self.github = Api()
                mudar(self.github)
                self.executar()
                self.assertFalse(self.github.comentarios)
                self.assertFalse(self.github.refeitas)
