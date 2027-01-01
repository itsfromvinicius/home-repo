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

    def test_conserto_aceita_ramo_da_casa_sem_marca_no_corpo(self):
        cabeca = EVENTO["pull_request"]["head"]
        for ramo in ("agent/issue-7-99", "pi/minha"):
            pr = {"head": {**cabeca, "ref": ramo}, "body": ""}
            self.assertIsNone(self.recusa(label={"name": "agent:implement"}, pr=pr))
            self.assertIn("quem pôs", self.recusa("triage", label={"name": "agent:implement"}, pr=pr))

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

    def test_onde_reconhece_as_formas_de_escrever_o_caminho(self):
        for linha, nome in (
            ("Onde: .github/workflows/links.yml:12", ".github/workflows/links.yml"),
            ("- **Onde:** `./.github/workflows/`", ".github/workflows"),
            ("onde : a.py, .github/actions/x.", ".github/actions/x"),
            ("Onde: https://github.com/a/b/blob/main/.github/workflows/x.yml", ".github/workflows/x.yml"),
            ("Onde: https://github.com/a/b/tree/main/.github/workflows/", ".github/workflows"),
        ):
            with self.subTest(linha=linha):
                self.assertIn(f"`Onde: {nome}`", porteiro.onde_vedado(f"Texto\r\n{linha}\r\nmais"))
        for linha in (
            "Onde: docs/freios.md",
            "Onde: .github/workflows_novos/a",
            "Onde: scripts/freios/a.py",
            "Onde:\n.github/workflows/a",
        ):
            with self.subTest(linha=linha):
                self.assertIsNone(porteiro.onde_vedado(linha))
        for ligado in ({"FABRICA_AMBIENTE": "x"}, {"FLUXOS_ABERTOS": "sim"}):
            self.assertIsNone(porteiro.onde_vedado("Onde: .github/workflows/x.yml", ligado))


if __name__ == "__main__":
    unittest.main()
