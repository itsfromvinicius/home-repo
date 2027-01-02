import contextlib
import functools
import io
import json
import os
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest import mock

from scripts.fabrica import (
    atualiza_pr,
    destravar,
    disparo,
    entrada,
    entrega,
    espera_conserto,
    espera_fluxo,
    fila,
    laudo,
    na_hora,
    partida,
    passo,
    reserva_pr,
    tentativas,
    travas,
)
from scripts.fabrica import diagnostico as d

FABRICA, TRABALHO = "dono/fabrica", "dono/trabalho"
HORA = "2027-01-01T00:00:00Z"
RAMO = "agent/issue-7-55"
HEAD = "a" * 40
CORPO = f"Built unattended by [this run](https://github.com/{FABRICA}/actions/runs/55)."
PR = {
    "number": 12,
    "created_at": HORA,
    "draft": False,
    "user": {"login": "x"},
    "body": CORPO,
    "head": {"sha": HEAD, "ref": RAMO, "repo": {"full_name": TRABALHO}},
}
TENTATIVA = tentativas.Tentativa(7, "", d.Diagnostico(d.DESCONHECIDA, "x", ""), "55:1")
PARADA = SimpleNamespace(numero=7, head="h", etiquetas=frozenset())
PEDIDO = SimpleNamespace(numero=7, anterior="a", ultima="b", etiquetas=set())
EVENTO = {"event": "labeled", "label": {"name": "agent:review"}, "created_at": HORA}


class Leu(BaseException):
    pass


class Anotador:
    base = "https://api.invalid"
    token = ""

    def __init__(self, repositorio=TRABALHO, lidas=None):
        self.repositorio = repositorio
        self.lidas = [] if lidas is None else lidas

    def em(self, repositorio):
        return Anotador(repositorio, self.lidas)

    def pedir(self, metodo, rota, corpo=None):
        self.lidas.append((self.repositorio, rota))
        if rota.startswith("actions/"):
            raise Leu
        return {}

    def todas(self, rota):
        self.lidas.append((self.repositorio, rota))
        return [EVENTO]


def contexto(cliente):
    return SimpleNamespace(cliente=cliente, escrita=cliente, agora=datetime(2027, 1, 1, tzinfo=UTC))


PELO_CLIENTE = {
    "disparar": lambda c: disparo.disparar(c, PR, "agent:review"),
    "falta disparar": lambda c: disparo.falta_disparar(c, PR, "agent:review"),
    "encerradas": lambda c: entrada.encerradas(c, PR, "agent-review.yml"),
    "execucoes": lambda c: entrada.execucoes(c, "agent-review.yml", PR),
    "pedido nosso": lambda c: partida.pedido_nosso(c, {"PEDIDO": "agent:review", "GITHUB_RUN_ID": "55"}, 12),
    "registro": lambda c: na_hora.registro(c, 55, 1),
    "na hora": lambda c: na_hora.main(7, {"BOT_TOKEN": "", "GH_TOKEN": "", "GITHUB_RUN_ID": "55"}),
    "conferir execucao": lambda c: espera_fluxo.conferir_execucao(c, SimpleNamespace(numero=7, execucao=55), None),
    "origem": lambda c: travas.dos_arquivos(c, PR, ["a"]),
    "repor": lambda c: passo.pode_repor(c, PR),
    "confirmar": lambda c: reserva_pr.confirmar(c, {"pull_request": PR}, {"GITHUB_RUN_ID": "55"}),
    "laudo": lambda c: laudo.retomar(contexto(c), (PARADA, TENTATIVA), {"proximo": ""}, ""),
    "conserto": lambda c: espera_conserto.voltar_a_fila(contexto(c), PARADA, TENTATIVA, 9),
    "tratar": lambda c: destravar.tratar(contexto(c), 7, fila.ESPERA),
}
VIZINHOS = (
    (destravar, "ler_parada", lambda *_: PARADA),
    (destravar, "ultimo", lambda *_: ({"body": ""}, TENTATIVA)),
    (destravar, "gravar", lambda *_: None),
    (destravar.recibo, "volta_pendente", lambda *_: False),
    (reserva_pr, "mudou", lambda *_: None),
    (travas.porteiro, "dos_arquivos", lambda _, origem, **__: origem()),
)


class PeloCliente(unittest.TestCase):
    def test_cada_leitura_de_execucao_vai_a_fabrica_e_o_resto_ao_trabalho(self):
        run = {"head_sha": "b" * 40, "id": 1, "conclusion": "failure"}
        for nome, chamar in PELO_CLIENTE.items():
            with self.subTest(nome), contextlib.ExitStack() as pilha:
                cliente = Anotador()
                pilha.enter_context(mock.patch.dict(os.environ, FABRICA_REPO=FABRICA))
                pilha.enter_context(contextlib.redirect_stdout(io.StringIO()))
                for alvo, atributo, troca in VIZINHOS:
                    pilha.enter_context(mock.patch.object(alvo, atributo, troca))
                pilha.enter_context(mock.patch.object(na_hora, "Cliente", lambda _, c=cliente: c))
                if nome == "repor":
                    pilha.enter_context(mock.patch.object(entrada, "encerradas", lambda *_: [run]))
                with self.assertRaises(Leu):
                    chamar(cliente)
                execucoes = {repo for repo, rota in cliente.lidas if rota.startswith("actions/")}
                outras = {repo for repo, rota in cliente.lidas if not rota.startswith("actions/")}
                self.assertEqual({FABRICA}, execucoes)
                self.assertLessEqual(outras, {TRABALHO})


class PeloGh(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, FABRICA_REPO=FABRICA, GITHUB_RUN_ID="55"))
        self.ditas = []

    def gh(self, resposta, *args):
        self.ditas.append(args)
        return resposta

    def test_rotas_de_execucao_apontam_para_a_fabrica(self):
        vazia = functools.partial(self.gh, [{"workflow_runs": []}])
        with mock.patch.object(entrada, "gh", vazia):
            fila.em_admissao(TRABALHO)
            fila.ja_reposto(TRABALHO, PEDIDO)
        with mock.patch.object(entrada, "gh", functools.partial(self.gh, {"path": "", "event": ""})):
            entrada.da_implementacao(TRABALHO, PR)
        self.assertEqual(7, len(self.ditas))
        for dita in self.ditas:
            self.assertTrue(dita[0].startswith(f"repos/{FABRICA}/actions/"), dita)

    def test_baixar_e_despachar_usam_o_repositorio_da_fabrica(self):
        with mock.patch.object(espera_fluxo, "gh", functools.partial(self.gh, "")):
            espera_fluxo.baixar(TRABALHO, 55, "p")
        with mock.patch.object(atualiza_pr, "gh", functools.partial(self.gh, "")):
            atualiza_pr.GitHub(TRABALHO, "main").despachar(12)
        self.assertEqual([FABRICA] * 2, [dita[dita.index("--repo") + 1] for dita in self.ditas])

    def test_log_do_job_vem_da_fabrica(self):
        with mock.patch.object(na_hora.urllib.request, "urlopen", side_effect=Leu) as abrir, self.assertRaises(Leu):
            na_hora.baixar(Anotador(), 9)
        self.assertIn(f"/repos/{FABRICA}/actions/jobs/9/logs", abrir.call_args.args[0].full_url)

    def test_diagnostico_le_execucao_avisos_e_atraso_na_fabrica(self):
        job = {"databaseId": 9, "conclusion": "cancelled", "steps": []}
        dados = dict(event="issues", headBranch="main", headSha=HEAD, createdAt=HORA, conclusion="failure", jobs=[job])

        def gh(*args):
            self.ditas.append(args)
            if args[0] == "run":
                return "KeyError: 'X" if "--log-failed" in args else json.dumps(dados)
            return "[]" if "annotations" in args[1] else "0"

        self.assertTrue(d.ler(55, gh=gh).em_dia)
        rotas = [dita[1] for dita in self.ditas if dita[0] == "api"]
        self.assertEqual(3, len(rotas))
        self.assertTrue(all(rota.startswith(f"repos/{FABRICA}/") for rota in rotas), rotas)
        corridas = [dita[dita.index("--repo") + 1] for dita in self.ditas if dita[0] == "run"]
        self.assertEqual([FABRICA] * 2, corridas)

    def test_links_de_execucao_apontam_para_a_fabrica(self):
        cliente, escrita = Anotador(), mock.Mock()
        destino = f"https://github.com/{FABRICA}/actions/runs/55"
        agora = contexto(cliente)
        self.assertIn(destino, destravar.explicar(agora, TENTATIVA, "", agora.agora))
        self.assertEqual(destino, espera_fluxo.url_da_execucao(TRABALHO, 55))
        with mock.patch.object(fila.estado, "via_api"):
            fila.interromper(escrita, PEDIDO, TRABALHO)
        self.assertIn(destino, escrita.pedir.call_args.args[2]["body"])
        comentario = {"author_association": "OWNER", "body": f"[logs]({destino})\n\nEntrega: integral {HEAD}"}
        cliente.todas = lambda _: [comentario]
        self.assertEqual([f"Entrega: integral {HEAD}"], entrega.declaracao_da_execucao(cliente, 12, 55, HEAD))


if __name__ == "__main__":
    unittest.main()
