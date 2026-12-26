import copy
import unittest

from scripts.fabrica import porteiro

REPO = "dono/repo"
EVENTO = {"action": "labeled", "label": {"name": "fabrica:revisar"}, "repository": {"default_branch": "main"},
          "pull_request": {"state": "open", "base": {"ref": "main"}, "head": {"sha": "a" * 40, "repo": {"full_name": "Dono/Repo"}}}}


def uso(estado="ligada", hoje=1, teto=""):
    return {"estado": estado, "hoje": hoje, "teto": teto}


class Porteiro(unittest.TestCase):
    def recusa(self, permissao="write", quanto=None, **muda):
        evento = copy.deepcopy(EVENTO)
        evento["pull_request"].update(muda.pop("pr", {}))
        evento.update(muda)
        return porteiro.recusa(evento, REPO, permissao, quanto or uso())

    def test_quem_escreve_passa(self):
        for permissao in ("admin", "maintain", "write"):
            self.assertIsNone(self.recusa(permissao))

    def test_quem_nao_escreve_e_recusado(self):
        for permissao in ("read", "triage", "none", "", None):
            self.assertIn("escrita", self.recusa(permissao))

    def test_nasce_desligada(self):
        for estado in ("", None, "desligada", "LIGADA", "true"):
            self.assertIn("desligada", self.recusa(quanto=uso(estado)))

    def test_cada_condicao_da_pr(self):
        cabeca = EVENTO["pull_request"]["head"]
        casos = [({"label": {"name": "bug"}}, "etiqueta"), ({"action": "unlabeled"}, "etiqueta"), ({"pr": {"state": "closed"}}, "aberta"),
                 ({"pr": {"head": {**cabeca, "repo": {"full_name": "outro/repo"}}}}, "fork"),
                 ({"pr": {"head": {**cabeca, "repo": None}}}, "fork"), ({"pr": {"base": {"ref": "outra"}}}, "principal")]
        for muda, esperado in casos:
            with self.subTest(muda=muda):
                self.assertIn(esperado, self.recusa(**muda))

    def test_teto_do_dia(self):
        self.assertIsNone(self.recusa(quanto=uso(hoje=3, teto="3")))
        self.assertIn("teto de 3", self.recusa(quanto=uso(hoje=4, teto="3")))
        self.assertIn("teto de 0", self.recusa(quanto=uso(hoje=1, teto="0")))
        for ruim in ("", None, "-1", "9999", "vinte"):
            self.assertIn("teto de 20", self.recusa(quanto=uso(hoje=21, teto=ruim)))

    def test_head_novo_descarta(self):
        self.assertFalse(porteiro.head_mudou(EVENTO, "a" * 40))
        self.assertTrue(porteiro.head_mudou(EVENTO, "b" * 40))


if __name__ == "__main__":
    unittest.main()
