import unittest
from unittest import mock

from scripts.fabrica import entrada, passo
from scripts.freios.test_cartao_da_pr import CARTAO

REPO = "itsfromvinicius/fabrica-teste"
RAMO = "agent/issue-7-99"
VELHO, HEAD = "a" * 40, "b" * 40
CORPO = (
    CARTAO.replace("parada real.", "nada").partition("## Summary")[0]
    + f"""## Summary

**Muda o produto:** não

**Categoria:** conserto

Closes https://github.com/{REPO}/issues/7

Built unattended by [this run](https://github.com/{REPO}/actions/runs/99).
"""
)
SEM_PROVA = CORPO
CORPO += f"""
## Prova real

PROVADO 100% REAL
Head: {HEAD}

Reproduzi a mudança em uma cópia isolada e conferi o resultado esperado.
"""
PROVA_DEPOIS = (
    f"\n## Prova real\n\nProva depois de entrar\nHead: {HEAD}\n\n"
    "Provado agora: testes locais.\nPrimeiro caso real: próxima PR ALTA.\nComo desfazer: reverter.\n"
)
ACHADO = "- Achado 1: scripts/x.py:3 | nada chama a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio"


def registro(head, risco="BAIXA", achado=""):
    linhas = [f"Veredito: {'FINDINGS' if achado else 'CLEAN'}", f"Head: {head}", "Autor: agent-implement"]
    linhas += [
        "Revisor: agent-review (execução 1)",
        f"Risco: {risco}",
        "Muda o produto: não",
        "Exige pessoa: não",
        f"Achados: {1 if achado else 0}",
        "",
        achado,
    ]
    return {"body": "\n".join(linhas), "author_association": "OWNER", "submitted_at": "2027-01-01T00:00:00Z"}


def check(nome, conclusao="success", quando="2", execucao=1):
    url = f"https://github.com/{REPO}/actions/runs/{execucao}/job/5"
    return {"name": nome, "status": "completed", "conclusion": conclusao, "started_at": quando, "details_url": url}


class GitHub:
    repositorio = REPO

    def __init__(self):
        self.pr = {
            "number": 12,
            "state": "open",
            "body": CORPO,
            "labels": [],
            "mergeable": True,
            "draft": False,
            "auto_merge": None,
            "user": {"login": "dono"},
            "created_at": "2027-01-01T00:00:00Z",
            "head": {"sha": HEAD, "ref": RAMO, "repo": {"full_name": REPO}},
            "base": {"ref": "main", "repo": {"default_branch": "main"}},
        }
        self.eventos = [{"event": "labeled", "label": {"name": "agent:review"}, "actor": {"login": "dono", "id": 1}}]
        self.revisoes = [registro(HEAD)]
        self.arquivos = [{"filename": "scripts/x.py"}]
        self.checks = [check("Freios"), check("Auditoria de dependências"), check("Registro da PR")]
        self.execucoes = {"agent-review.yml": ["success", "skipped"], "agent-implement-pr.yml": []}
        self.tentativa = 1
        self.refeitas = []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST":
            return self.refeitas.append(caminho)
        if caminho.startswith("pulls?"):
            return [self.pr] if f"itsfromvinicius:{self.pr['head']['ref']}&" in caminho else []
        if caminho.startswith("actions/workflows/"):
            inicio = (int(caminho.rsplit("=", 1)[1]) - 1) * 100
            lote = self.execucoes[caminho.split("/")[2]][inicio : inicio + 100]
            return {"workflow_runs": [{"conclusion": fim} for fim in lote]}
        if caminho == "actions/runs/99":
            return {"path": ".github/workflows/agent-implement.yml", "event": "issues"}
        if caminho.startswith("actions/runs/"):
            return {"run_attempt": self.tentativa}
        if caminho.startswith(f"commits/{self.pr['head']['sha']}/"):
            return {"check_runs": self.checks}
        return {"pulls/12": self.pr}[caminho]

    def todas(self, caminho):
        if caminho == "issues/12/events":
            return self.eventos
        return {"pulls/12/reviews": self.revisoes, "pulls/12/files": self.arquivos, "issues/12/comments": []}[caminho]


class Passo(unittest.TestCase):
    def setUp(self):
        self.api = GitHub()
        self.api.arquivos = [{"filename": "scripts/logins.py"}]
        self.chamar = self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))

    def rodar(self, fluxo="agent-review.yml"):
        self.chamar.reset_mock()
        passo.continuar(self.api, RAMO, fluxo)
        return self.chamar.call_args_list[0].args[-1] if self.chamar.called else None

    def test_comum_nao_chama_modelo(self):
        self.api.arquivos = [{"filename": "docs/x.md"}]
        self.api.revisoes = []
        self.assertIsNone(self.rodar())

    def test_um_conserto_uma_conferencia_ou_pessoa(self):
        self.api.revisoes = [registro(HEAD, achado=ACHADO)]
        self.assertEqual(self.rodar(), "agent:implement")
        self.api.execucoes["agent-implement-pr.yml"] = ["success"]
        self.assertEqual(self.rodar("agent-implement-pr.yml"), "needs-a-human")
        self.api.revisoes = [registro(VELHO, achado=ACHADO)]
        self.assertEqual(self.rodar("agent-implement-pr.yml"), "agent:review")
        self.api.execucoes["agent-review.yml"].append("success")
        self.api.revisoes = [registro(HEAD)]
        self.assertIsNone(self.rodar())
        self.api.revisoes = [registro(HEAD, achado=ACHADO)]
        self.assertEqual(self.rodar(), "needs-a-human")
        self.api.revisoes = []
        self.assertEqual(self.rodar(), "needs-a-human")

    def test_bloqueios_e_evento_nao_autorizado(self):
        self.api.revisoes = []
        for etiqueta in ("agent:blocked", "needs-a-human", "agent:in-progress"):
            self.api.pr["labels"] = [{"name": etiqueta}]
            self.assertIsNone(self.rodar())
        self.api.pr["labels"] = []
        self.api.eventos = []
        self.assertIsNone(self.rodar())

    def test_implement_so_etiqueta_grave_inclusive_renomeado(self):
        env = dict(PR_URL="https://github.com/" + REPO + "/pull/12", HEAD_SHA=HEAD)
        with mock.patch.object(passo, "Cliente", return_value=self.api):
            self.api.arquivos = [{"filename": "x.py"}]
            passo.main(env)
            self.chamar.assert_not_called()
            self.api.arquivos[0]["previous_filename"] = "scripts/freios/graves.py"
            passo.main(env)
            self.chamar.assert_called_once_with("pr", "edit", "12", "--add-label", "agent:review")

    def test_quatro_revisoes_nao_admitem_quinta(self):
        self.api.execucoes["agent-review.yml"] = ["success"] * 4
        self.assertTrue(entrada.teto_da_pr(self.api, self.api.pr, "agent:review", "5"))
