import copy
import unittest

from scripts.fabrica import porteiro

REPO = "dono/repo"
EVENTO = {
    "action": "labeled",
    "label": {"name": "agent:review"},
    "repository": {"default_branch": "main"},
    "pull_request": {
        "state": "open",
        "base": {"ref": "main"},
        "head": {"sha": "a" * 40, "repo": {"full_name": "Dono/Repo"}},
    },
}


ISSUE = {
    "action": "labeled",
    "label": {"name": "agent:implement"},
    "repository": {"default_branch": "main"},
    "issue": {"state": "open"},
}


def uso(estado="ligada", hoje=1, teto="", tentativa="1"):
    return {"estado": estado, "hoje": hoje, "teto": teto, "tentativa": tentativa}


class Porteiro(unittest.TestCase):
    def recusa(self, permissao="write", autor="write", quanto=None, evento=EVENTO, **muda):
        evento = copy.deepcopy(evento)
        if "pr" in muda:
            evento["pull_request"].update(muda.pop("pr"))
        evento.update(muda)
        return porteiro.recusa(evento, REPO, {"quem_etiquetou": permissao, "autor": autor}, quanto or uso())

    def test_quem_escreve_passa(self):
        for permissao in ("admin", "maintain", "write"):
            self.assertIsNone(self.recusa(permissao))

    def test_quem_nao_escreve_e_recusado(self):
        for permissao in ("read", "triage", "none", "", None):
            self.assertIn("quem pôs", self.recusa(permissao))
            self.assertIn("quem escreveu", self.recusa(autor=permissao))

    def test_issue_passa_e_issue_ruim_nao(self):
        for rotulo in ("agent:implement", "agent:explore"):
            self.assertIsNone(self.recusa(evento=ISSUE, label={"name": rotulo}))
        self.assertIn("aberta", self.recusa(evento=ISSUE, issue={"state": "closed"}))
        self.assertIn("aberta", self.recusa(evento=ISSUE, issue={"state": "open", "pull_request": {"url": "x"}}))
        self.assertIn("etiqueta", self.recusa(evento=ISSUE, label={"name": "agent:review"}))

    def test_o_conserto_so_vale_na_pr_que_a_fabrica_abriu(self):
        cabeca = EVENTO["pull_request"]["head"]
        rotulo = {"name": "agent:implement"}
        for ramo, passa in (("agent/issue-7-99", True), ("agent/issue-7-99-1", False), ("pi/minha", False)):
            corpo = f"Built unattended by [this run](https://github.com/{cabeca['repo']['full_name']}/actions/runs/99)."
            dito = self.recusa(label=rotulo, pr={"head": {**cabeca, "ref": ramo}, "body": corpo})
            self.assertEqual(passa, dito is None, dito)

    def test_rascunho_da_fabrica_aceita_revisao_e_recusa_conserto(self):
        cabeca = {**EVENTO["pull_request"]["head"], "ref": "agent/issue-7-99"}
        corpo = "Built unattended by [this run](https://github.com/Dono/Repo/actions/runs/99)."
        motivo = "tire a PR do rascunho antes de etiquetar"
        casos = [
            ("agent:implement", True, motivo),
            ("agent:implement", False, None),
            ("agent:review", True, None),
            ("agent:review", False, None),
        ]
        for rotulo, rascunho, esperado in casos:
            with self.subTest(rotulo=rotulo, rascunho=rascunho):
                pr = {"head": cabeca, "body": corpo, "draft": rascunho}
                self.assertEqual(esperado, self.recusa(label={"name": rotulo}, pr=pr))

    def test_execucao_repetida_e_recusada(self):
        self.assertIn("repetida", self.recusa(quanto=uso(tentativa="2")))

    def test_nasce_desligada(self):
        for estado in ("", None, "desligada", "LIGADA", "true"):
            self.assertIn("desligada", self.recusa(quanto=uso(estado)))

    def test_cada_condicao_da_pr(self):
        cabeca = EVENTO["pull_request"]["head"]
        casos = [
            ({"label": {"name": "bug"}}, "etiqueta"),
            ({"action": "unlabeled"}, "etiqueta"),
            ({"pr": {"state": "closed"}}, "aberta"),
            ({"pr": {"head": {**cabeca, "repo": {"full_name": "outro/repo"}}}}, "fork"),
            ({"pr": {"head": {**cabeca, "repo": None}}}, "fork"),
            ({"pr": {"base": {"ref": "outra"}}}, "principal"),
        ]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, self.recusa(**muda))

    def test_teto_do_dia(self):
        self.assertIsNone(self.recusa(quanto=uso(hoje=3, teto="3")))
        self.assertIn("teto de 3", self.recusa(quanto=uso(hoje=4, teto="3")))
        self.assertIn("teto de 0", self.recusa(quanto=uso(hoje=1, teto="0")))
        for ruim in ("", None, "-1", "9999", "vinte"):
            self.assertIn("teto de 20", self.recusa(quanto=uso(hoje=21, teto=ruim)))


if __name__ == "__main__":
    unittest.main()
