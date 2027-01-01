import unittest
from unittest import mock

from scripts.fabrica import entrada, passo
from scripts.fabrica.test_passo import HEAD, RAMO, VELHO
from scripts.fabrica.test_rigor import COMUM, Protegida

ENTREGUE = "c" * 40
ROBO = {"login": "github-actions[bot]"}


def pergunta(base=HEAD, execucao=55, autor=ROBO):
    marca = f"<!-- fabrica:fluxo-espera-sim {ENTREGUE} {base} {execucao} -->"
    return dict(id=0, body=f"{marca}\nO robô quer mudar um fluxo protegido", user=autor, author_association="NONE")


class Laco(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.api = Protegida(COMUM)
        self.api.pr["labels"] = [{"name": "needs-a-human"}]

    def depois_da_falha(self, *comentarios):
        self.api.comentarios = list(comentarios)
        passo.continuar(self.api, RAMO, "agent-implement-pr.yml", {"HEAD_SHA": HEAD, "CONCLUSAO": "failure"})
        return [item["body"] for item in self.api.comentarios[len(comentarios) :]]

    def test_pergunta_aberta_nao_ganha_aviso_de_falha_para_o_chief(self):
        self.assertEqual([], self.depois_da_falha(pergunta()))

    def test_sem_pergunta_valida_o_aviso_de_antes_continua(self):
        publicada = dict(body=f"<!-- fabrica:fluxo-publicado {ENTREGUE} -->", author_association="OWNER")
        for conversa in ([], [pergunta(base=VELHO)], [pergunta(autor={"login": "x"})], [pergunta(), publicada]):
            with self.subTest(conversa):
                (aviso,) = self.depois_da_falha(*conversa)
                self.assertIn("a execução falhou", aviso)

    def test_com_bloqueio_junto_o_aviso_continua(self):
        self.api.pr["labels"].append({"name": "agent:blocked"})
        (aviso,) = self.depois_da_falha(pergunta())
        self.assertIn("a execução falhou", aviso)


if __name__ == "__main__":
    unittest.main()
