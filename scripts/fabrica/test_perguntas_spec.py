import unittest
from unittest.mock import patch

from scripts.fabrica import divisao
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, PAI, GitHub as Divisao
from scripts.fabrica.test_spec_do_mapa import REPO, GitHub, etiquetar, proposta
from scripts.freios.github_api import ErroDoGitHub


def queda(depois):
    api = GitHub()
    enviar = api.pedir

    def falhar(metodo, caminho, corpo=None):
        if caminho == "issues/21/comments":
            if depois:
                enviar(metodo, caminho, corpo)
            raise ErroDoGitHub("sem confirmação")
        return enviar(metodo, caminho, corpo)

    with (
        patch.object(api, "pedir", falhar),
        unittest.TestCase().assertRaisesRegex(ErroDoGitHub, "issues/21.*perguntas"),
    ):
        etiquetar(api)
    return api


class Perguntas(unittest.TestCase):
    def test_queda_antes_ou_depois_do_comentario(self):
        for depois in (True, False):
            api = queda(depois)
            etiquetar(api)
            self.assertEqual(len(api.duvidas), int(depois))
            self.assertEqual((len(api.specs), api.geracoes), (1, 1))
            self.assertIn("já existe:", api.comentarios[-1])

    def test_sem_duvida_nao_comenta(self):
        api = GitHub(corpo="")
        texto = proposta()
        texto.update(decisoes=texto["testes"], perguntas_dono=[], perguntas_chief=[])
        etiquetar(api, texto)
        self.assertNotIn("perguntas", api.specs[0]["body"])
        self.assertFalse(api.duvidas)

    def test_divisao_le_somente_o_comentario_integro_do_robo(self):
        api = queda(True)
        gh = Divisao(api.specs[0]["body"].replace(REPO, "dono/repo"))
        gh.confirmar()
        versao = divisao.versao(gh.recursos[PAI])
        with self.assertRaisesRegex(Recusa, "comentário de perguntas"):
            divisao.ler(gh, 2, versao, DONO)
        [comentario] = api.duvidas
        for invalido in (dict(comentario, user=DONO), dict(comentario, body="outro texto")):
            gh.recursos[COMENTARIOS][1:] = [invalido]
            with self.assertRaisesRegex(Recusa, "comentário de perguntas"):
                divisao.ler(gh, 2, versao, DONO)
        gh.recursos[COMENTARIOS][1:] = [comentario]
        self.assertIn(comentario, divisao.ler(gh, 2, versao, DONO)[1])
