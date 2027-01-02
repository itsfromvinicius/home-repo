import unittest
from datetime import datetime, timedelta
from unittest import mock

from scripts.fabrica import conferencia, entrega
from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.registro_da_pr import (
    falta_da_categoria,
    falta_da_issue,
    faltas_do_cartao,
    ler_categorias,
)
from scripts.freios.registro_texto import linhas_que_valem

MESCLADA = "2027-01-02T00:00:00+00:00"
AGORA = datetime.fromisoformat(MESCLADA) + timedelta(days=1)
TARDE = datetime.fromisoformat(MESCLADA) + timedelta(days=4)
CORPO = "## Prova real\n\nProva depois de entrar\nPrimeiro caso real: a próxima.\nComo desfazer: reverter.\n"


def dito(texto, quem="OWNER"):
    return {"body": texto, "author_association": quem}


class Api:
    repositorio = "dono/repo"

    def __init__(self, comentarios=(), corpo=CORPO, execucoes=(), reverte=True):
        self.pr = {"number": 5, "node_id": "n", "merged_at": MESCLADA, "body": corpo, "base": {"ref": "main"}}
        self.comentarios, self.execucoes, self.reverte = list(comentarios), list(execucoes), reverte
        self.issues, self.etiquetas, self.voltas = [], [], []

    def pedir(self, metodo, rota, dados=None):
        if rota == "pulls/5":
            return self.pr
        if rota.startswith("actions/"):
            return {"workflow_runs": [{"conclusion": c} for c in self.execucoes]}
        if rota.startswith("issues?"):
            return self.issues
        if rota == "issues":
            self.issues.append({**dados, "number": 100 + len(self.issues)})
            return self.issues[-1]
        if rota.endswith("/comments"):
            self.comentarios.append(dito(dados["body"]))
        else:
            self.etiquetas.append((rota, dados["labels"]))

    def todas(self, rota):
        return self.comentarios

    def graphql(self, consulta, variaveis):
        if consulta == conferencia.BUSCA:
            fim = variaveis["depois"] == "p2"
            pagina = {"hasNextPage": not fim, "endCursor": "p2"}
            return {"search": {"pageInfo": pagina, "nodes": [{"number": 6 if fim else 5}]}}
        if not self.reverte:
            raise ErroDoGitHub("conflito")
        self.voltas.append(variaveis)
        return {"revertPullRequest": {"revertPullRequest": {"number": 9}}}


class Conferencia(unittest.TestCase):
    def test_passou_so_marca(self):
        api = Api([dito("Conferência: passou")])
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual([("issues/5/labels", [conferencia.CONFERIDA])], api.etiquetas)
        self.assertEqual([], api.issues + api.voltas)

    def test_falhou_abre_a_pr_que_desfaz_e_o_conserto(self):
        api = Api([dito("Conferência: falhou")])
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual(["fabrica:conserto", "agent:implement"], api.issues[0]["labels"])
        self.assertEqual("n", api.voltas[0]["id"])
        self.assertIn(("issues/9/labels", ["agent:review"]), api.etiquetas)
        self.assertIn(("issues/5/labels", [conferencia.CONFERIDA]), api.etiquetas)
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual((1, 1), (len(api.issues), len(api.voltas)))

    def test_o_corpo_da_volta_passa_no_registro_da_pr(self):
        corpo = conferencia.corpo_da_volta("dono/repo", 5, 100)
        linhas = linhas_que_valem(corpo)
        self.assertEqual([], faltas_do_cartao(corpo))
        self.assertIsNone(falta_da_categoria([um.texto for um in linhas], ler_categorias()))
        self.assertIsNone(falta_da_issue(linhas, "dono/repo"))

    def test_sem_conseguir_reverter_chama_o_chief(self):
        api = Api([dito("Conferência: falhou")], reverte=False)
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual(["agent:blocked"], api.issues[-1]["labels"])

    def test_comentario_de_fora_nao_conta_e_o_prazo_chama_uma_vez(self):
        api = Api([dito("Conferência: passou", "NONE")])
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual([], api.issues)
        conferencia.conferir(api, 5, TARDE)
        conferencia.conferir(api, 5, TARDE)
        self.assertEqual([["agent:blocked"]], [um["labels"] for um in api.issues])
        self.assertEqual([], api.etiquetas)

    def test_o_fluxo_citado_responde_pela_primeira_execucao(self):
        corpo = CORPO + "Como conferir: fluxo `agent-loop.yml`\n"
        for execucoes, esperado in (
            (["failure", "success"], "passou"),
            (["success", "failure"], "falhou"),
            (["skipped"], None),
        ):
            with self.subTest(execucoes):
                api = Api(corpo=corpo, execucoes=execucoes)
                self.assertEqual(esperado, conferencia.pelo_fluxo(api, api.pr))

    def test_pr_sem_prova_depois_fica_fora(self):
        api = Api([dito("Conferência: falhou")], corpo="nada")
        conferencia.conferir(api, 5, TARDE)
        self.assertEqual([], api.issues + api.etiquetas)

    def test_prova_adiada_so_pelo_revisor_tambem_e_conferida(self):
        corpo = "Primeiro caso real: a próxima.\nComo desfazer: reverter.\n"
        api = Api([dito("Conferência: falhou")], corpo=corpo)
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual((1, 1), (len(api.issues), len(api.voltas)))
        api = Api(corpo=corpo)
        conferencia.conferir(api, 5, TARDE)
        self.assertEqual([["agent:blocked"]], [um["labels"] for um in api.issues])

    def test_entrega_a_que_so_falta_a_prova_e_conferida_sem_como_desfazer(self):
        corpo = "## Summary\n\nEntrega: falta só a prova\nPrimeiro caso real: a próxima etiqueta; o job verde.\n"
        self.assertEqual("Closes", entrega.vinculo(corpo, "a" * 40))
        api = Api([dito("Conferência: falhou")], corpo=corpo)
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual((1, 1), (len(api.issues), len(api.voltas)))
        api = Api(corpo=corpo)
        conferencia.conferir(api, 5, AGORA)
        self.assertEqual([], api.issues)
        conferencia.conferir(api, 5, TARDE)
        self.assertEqual([["agent:blocked"]], [um["labels"] for um in api.issues])

    def test_fluxo_que_nao_existe_cai_no_prazo(self):
        api = Api(corpo=CORPO + "Como conferir: fluxo nao-existe.yml\n")
        resposta = api.pedir

        def pedir(metodo, rota, dados=None):
            if rota.startswith("actions/"):
                raise ErroDoGitHub(f"o GitHub respondeu {codigo} a {rota}")
            return resposta(metodo, rota, dados)

        api.pedir = pedir
        codigo = 404
        self.assertEqual(None, conferencia.pelo_fluxo(api, api.pr))
        conferencia.conferir(api, 5, TARDE)
        self.assertEqual([["agent:blocked"]], [um["labels"] for um in api.issues])
        codigo = 500
        with self.assertRaises(ErroDoGitHub):
            conferencia.pelo_fluxo(api, api.pr)

    def test_uma_pr_que_falha_nao_esconde_as_outras(self):
        vistas = []

        def conferir(cliente, numero, agora):
            vistas.append(numero)
            if numero == 5:
                raise ErroDoGitHub("fora do ar")

        with (
            mock.patch.object(conferencia, "Cliente", return_value=Api()),
            mock.patch.object(conferencia, "conferir", side_effect=conferir),
        ):
            try:
                conferencia.main({})
            except (SystemExit, ErroDoGitHub) as erro:
                dito_no_fim = str(erro)
        self.assertEqual([5, 6], vistas)
        self.assertIn("#5: fora do ar", dito_no_fim)

    def test_a_busca_segue_as_paginas(self):
        self.assertEqual([5, 6], list(conferencia.pendentes(Api())))


if __name__ == "__main__":
    unittest.main()
