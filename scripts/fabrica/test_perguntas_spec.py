import json
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import divisao, perguntas_spec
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

    with patch.object(api, "pedir", falhar), unittest.TestCase().assertRaises(ErroDoGitHub):
        etiquetar(api)
    return api


class Perguntas(unittest.TestCase):
    def test_queda_antes_ou_depois_do_comentario(self):
        def baixar(cmd, **opcoes):
            self.assertEqual(cmd[:-1], ["gh", "run", "download", "777", "--repo", REPO, "--name", "sintese", "--dir"])
            Path(cmd[-1], "spec.json").write_text(json.dumps(proposta()))

        for depois in (True, False):
            api = queda(depois)
            self.assertEqual(len(api.duvidas), int(depois))
            with patch.object(perguntas_spec.subprocess, "run", side_effect=baixar) as pedido:
                etiquetar(api, GITHUB_RUN_ID="888")
                etiquetar(api, GITHUB_RUN_ID="999")
                self.assertEqual(pedido.call_count, int(not depois))
            self.assertEqual((len(api.specs), api.geracoes), (1, 1))
            [comentario] = api.duvidas
            self.assertIn("Quem apaga", comentario["body"])
            self.assertIn("Como tratar", comentario["body"])
            self.assertNotIn("Quem apaga", api.specs[0]["body"])

    def test_versao_ou_pergunta_diferente_nao_autoriza_envio(self):
        for campo in ("notas", "perguntas_chief"):
            api = queda(False)
            texto = proposta()
            texto[campo] += "!"
            with patch.object(perguntas_spec, "recuperar", return_value=texto):
                etiquetar(api)
            self.assertFalse(api.duvidas)
            self.assertIn("Perguntas pendentes", api.comentarios[-1])

    def test_nao_duplica_comentario_editado_nem_recupera_com_fontes_alteradas(self):
        for depois in (True, False):
            api = queda(depois)
            if depois:
                api.duvidas[0]["body"] += "!"
            else:
                api.issues[0]["body"] += "\n"
            with patch.object(perguntas_spec, "recuperar", return_value=proposta()):
                etiquetar(api)
            self.assertEqual(len(api.duvidas), int(depois))
            self.assertIn("Perguntas pendentes", api.comentarios[-1])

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
        [comentario] = api.duvidas
        for invalido in (dict(comentario, user=DONO), dict(comentario, body="outro texto")):
            gh.recursos[COMENTARIOS][1:] = [invalido]
            with self.assertRaisesRegex(Recusa, "comentário de perguntas"):
                divisao.ler(gh, 2, versao, DONO)
        gh.recursos[COMENTARIOS][1:] = [comentario]
        self.assertIn(comentario, divisao.ler(gh, 2, versao, DONO)[1])
