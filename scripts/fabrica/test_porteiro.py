import unittest

from scripts.fabrica import porteiro

REPO = "dono/repo"
CASA, FORK = {"full_name": "Dono/Repo"}, {"full_name": "outro/repo"}
PR = {"state": "open", "base": {"ref": "main"}, "labels": [{"name": "bug"}], "head": {"sha": "a" * 40, "repo": CASA}}
CORRIDA = {"path": ".github/workflows/agent-review.yml", "event": "pull_request", "conclusion": "success", "head_repository": CASA}


def uso(estado="ligada", hoje=1, teto=""):
    return {"estado": estado, "hoje": hoje, "teto": teto}


class Porteiro(unittest.TestCase):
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
        casos = [({"path": ".github/workflows/outro.yml"}, "revisão do modelo"), ({"event": "push"}, "revisão do modelo"), ({"conclusion": "failure"}, "terminou bem"),
                 ({"conclusion": "skipped"}, "terminou bem"), ({"head_repository": FORK}, "fork"), ({"head_repository": None}, "fork")]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, porteiro.da_execucao({**CORRIDA, **muda}, REPO))

    def test_cada_condicao_da_pr(self):
        self.assertIsNone(porteiro.da_pr(PR, REPO, "main"))
        casos = [({"state": "closed"}, "aberta"), ({"head": {"repo": FORK}}, "fork"), ({"head": {"repo": None}}, "fork"),
                 ({"base": {"ref": "outra"}}, "principal"), ({"labels": [{"name": "agent:blocked"}]}, "bloqueada")]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, porteiro.da_pr({**PR, **muda}, REPO, "main"))


if __name__ == "__main__":
    unittest.main()
