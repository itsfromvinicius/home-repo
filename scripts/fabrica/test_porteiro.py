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
CASA, FORK = {"full_name": "Dono/Repo"}, {"full_name": "outro/repo"}
PR = {"state": "open", "base": {"ref": "main"}, "labels": [{"name": "bug"}], "head": {"sha": "a" * 40, "repo": CASA}}
CORRIDA = {
    "path": ".github/workflows/agent-review.yml",
    "event": "pull_request",
    "conclusion": "success",
    "head_repository": CASA,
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


class DepoisDaRevisao(unittest.TestCase):
    def test_quem_escreve_passa(self):
        for permissao in ("admin", "maintain", "write"):
            self.assertIsNone(porteiro.de_quem_pediu(permissao, uso()))

    def test_quem_nao_escreve_e_recusado(self):
        for permissao in ("read", "triage", "none", "", None):
            self.assertIn("escrita", porteiro.de_quem_pediu(permissao, uso()))

    def test_nasce_desligada(self):
        for estado in ("", None, "desligada", "LIGADA", "true"):
            self.assertIn("desligada", porteiro.de_quem_pediu("write", uso(estado)))

    def test_teto_do_dia(self):
        self.assertIsNone(porteiro.de_quem_pediu("write", uso(hoje=3, teto="3")))
        self.assertIn("teto de 3", porteiro.de_quem_pediu("write", uso(hoje=4, teto="3")))
        self.assertIn("teto de 0", porteiro.de_quem_pediu("write", uso(hoje=1, teto="0")))
        for ruim in ("", None, "-1", "9999", "vinte"):
            self.assertIn("teto de 20", porteiro.de_quem_pediu("write", uso(hoje=21, teto=ruim)))

    def test_so_a_revisao_do_modelo_que_terminou_bem_acorda(self):
        self.assertIsNone(porteiro.da_execucao(CORRIDA, REPO))
        casos = [
            ({"path": ".github/workflows/outro.yml"}, "revisão do modelo"),
            ({"event": "push"}, "revisão do modelo"),
            ({"conclusion": "cancelled"}, "terminou bem"),
            ({"conclusion": "skipped"}, "terminou bem"),
            ({"head_repository": FORK}, "fork"),
            ({"head_repository": None}, "fork"),
        ]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, porteiro.da_execucao({**CORRIDA, **muda}, REPO))

    def test_so_a_primeira_revisao_que_rodou_ate_o_fim_vale(self):
        feita, aberto = {"name": "review", "conclusion": "success"}, {"name": "liberar", "conclusion": "success"}
        self.assertIsNone(porteiro.da_revisao("success", [aberto, feita], []))
        self.assertIn("não rodou", porteiro.da_revisao("failure", [aberto, feita], []))
        for fim in ("skipped", "cancelled", "failure", "timed_out", None):
            with self.subTest(fim=fim):
                self.assertIn("não rodou", porteiro.da_revisao("success", [aberto, {**feita, "conclusion": fim}], []))
        for trabalhos in ([], [aberto], [feita, feita], [{**feita, "name": "Review"}]):
            with self.subTest(trabalhos=trabalhos):
                self.assertIn(
                    "não rodou", porteiro.da_revisao("success", trabalhos, ["Recusado: a\nb.", "outro aviso"])
                )
        self.assertEqual("o teto acabou", porteiro.da_revisao("failure", [aberto], ["Recusado: o teto acabou."]))

    def test_cada_condicao_da_pr(self):
        self.assertIsNone(porteiro.da_pr(PR, REPO, "main"))
        casos = [
            ({"state": "closed"}, "aberta"),
            ({"head": {"repo": FORK}}, "fork"),
            ({"head": {"repo": None}}, "fork"),
            ({"base": {"ref": "outra"}}, "principal"),
            ({"labels": [{"name": "agent:blocked"}]}, "bloqueada"),
        ]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, porteiro.da_pr({**PR, **muda}, REPO, "main"))


if __name__ == "__main__":
    unittest.main()
