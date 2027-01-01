import unittest
from unittest import mock

from scripts.fabrica import entrada, espera_fluxo, espera_sim, passo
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


class Teto(unittest.TestCase):
    def teto(self, *comentarios):
        api = Protegida(COMUM)
        api.comentarios = list(comentarios)
        runs = [dict(id=n, conclusion="failure", head_sha=HEAD) for n in (55, 56, 57)]
        with (
            mock.patch.object(entrada.rodadas, "todas", lambda c, fluxo, pr: runs if "implement" in fluxo else []),
            mock.patch.object(entrada, "contou", return_value=True),
            mock.patch.object(entrada.laco, "publicou", return_value=False),
        ):
            return entrada.teto_da_pr(api, api.pr, "agent:implement", "")

    def test_entrega_recusada_por_fluxo_nao_conta_como_tentativa_falhada(self):
        self.assertIsNone(self.teto(pergunta()))

    def test_falhas_sem_pergunta_do_robo_continuam_contando(self):
        for conversa in ([], [pergunta(execucao=99)], [pergunta(autor={"login": "x"})]):
            with self.subTest(conversa):
                self.assertIn("teto de rodadas", self.teto(*conversa))


class SimDaMescla(unittest.TestCase):
    def esperando(self, ponta, espera):
        api = Protegida(COMUM)
        api.pr["head"]["sha"] = ponta
        api.comentarios = [pergunta(base=VELHO)]
        if espera:
            api.comentarios.append(dict(body=f"Estado\n\n{espera_sim.marca(espera, 'commit')}", user=ROBO))
        item = {"labels": [{"name": "needs-a-human"}], "pull_request": {}}
        ler = api.pedir
        api.pedir = lambda metodo, rota, corpo=None: item if rota == "issues/12" else ler(metodo, rota, corpo)
        return espera_fluxo.esperando(api, 12)

    def test_pergunta_velha_nao_toma_o_sim_que_a_mescla_espera_na_ponta_nova(self):
        self.assertIsNone(self.esperando(HEAD, HEAD))

    def test_sem_espera_da_mescla_na_ponta_a_entrega_continua_pendente(self):
        for ponta, espera in ((HEAD, None), (HEAD, VELHO), (VELHO, VELHO), (ENTREGUE, ENTREGUE)):
            with self.subTest(ponta=ponta, espera=espera):
                self.assertEqual(ENTREGUE, self.esperando(ponta, espera).sha)


if __name__ == "__main__":
    unittest.main()
