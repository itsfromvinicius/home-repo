import unittest
from unittest.mock import patch

from scripts.fabrica import divisao, spec_do_mapa
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, PAI, GitHub as Divisao
from scripts.fabrica.test_spec_do_mapa import PESSOA, REPO, GitHub, etiquetar, filha, proposta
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
    def test_so_a_marca_do_robo_reserva_a_criacao(self):
        api = GitHub()
        ler = api.todas
        bot = dict(id=41898282, login="github-actions[bot]")
        extras = [dict(user=PESSOA, body=spec_do_mapa.RESERVA), dict(user=bot, body="Outro aviso")]
        with patch.object(
            api, "todas", side_effect=lambda rota: ler(rota) + (extras if rota == "issues/10/comments" else [])
        ):
            etiquetar(api)
        self.assertEqual(len(api.specs), 1)

    def test_contagem_divergente_ou_filha_repetida_impede_geracao(self):
        for total, numeros in ((2, [11]), (1, [11, 12]), (2, [11, 11])):
            api = GitHub(filhas=[filha(n) for n in numeros])
            api.issues[0]["sub_issues_summary"]["total"] = total
            etiquetar(api)
            self.assertIn("lista de filhas incompleta", api.comentarios[0])
            self.assertEqual(api.geracoes, 0)
            self.assertFalse(api.specs)

    def test_autor_do_mapa_sem_permissao_mesmo_com_pedido_autorizado(self):
        api = GitHub()
        api.issues[0]["user"] = dict(login="outra", id=2)
        etiquetar(api)
        self.assertIn("escreveu o mapa", api.comentarios[0])
        self.assertEqual(api.geracoes, 0)

    def test_marca_de_perguntas_injetada_no_titulo_impede_publicacao(self):
        api = GitHub()
        api.issues[0]["title"] += "<!-- perguntas-da-spec:outra -->"
        etiquetar(api)
        self.assertFalse(api.specs)
        self.assertIn("identificação", api.comentarios[0])

    def test_perguntas_so_do_dono_ou_so_do_chief(self):
        for campo in ("perguntas_dono", "perguntas_chief"):
            api = GitHub(corpo="")
            texto = proposta()
            texto.update(decisoes=texto["testes"], perguntas_dono=[], perguntas_chief=[])
            texto[campo] = ["Dúvida única?"]
            etiquetar(api, texto)
            self.assertIn("Dúvida única?", api.duvidas[0]["body"])
            self.assertIn("Nenhuma.", api.duvidas[0]["body"])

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
