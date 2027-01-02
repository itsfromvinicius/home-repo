import contextlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts.fabrica import atualiza_pr, entrada, repo_de_trabalho
from scripts.fabrica.simulador import GitHubSimulado, Simulador
from scripts.freios.github_api import Cliente

FABRICA = "dono/fabrica"
TRABALHO = "dono/trabalho"
RAIZ = Path(__file__).resolve().parents[2]


def recursos(titulo):
    return {
        "issues/1": {"title": titulo},
        "issues/1/comments": [],
        "pulls/2": {"title": titulo, "labels": [], "head": {"sha": "a"}, "auto_merge": None},
        "commits/a/check-runs": {"check_runs": [{"name": titulo}]},
    }


class DoisRepositorios(unittest.TestCase):
    def setUp(self):
        self.fabrica = Simulador(FABRICA, recursos("um"))
        self.trabalho = Simulador(TRABALHO, recursos("dois"))
        GitHubSimulado(self.fabrica, self.trabalho)

    def test_ler_um_nao_ve_o_outro(self):
        for rota in ("issues/1", "pulls/2"):
            self.assertEqual(self.fabrica.pedir("GET", rota)["title"], "um")
            self.assertEqual(self.trabalho.pedir("GET", rota)["title"], "dois")
        self.assertEqual(self.trabalho.pedir("GET", "commits/a/check-runs")["check_runs"], [{"name": "dois"}])

    def test_escrever_em_um_nao_toca_o_outro(self):
        antes = json.dumps(self.fabrica.recursos, sort_keys=True)
        self.trabalho.gh("pr", "edit", "2", "--add-label", "agent:review")
        self.trabalho.pedir("POST", "issues/1/comments", {"body": "oi"})
        self.assertEqual(json.dumps(self.fabrica.recursos, sort_keys=True), antes)
        self.assertEqual(self.fabrica.efeitos, [])
        self.assertEqual(self.trabalho.recursos["pulls/2"]["labels"], [{"name": "agent:review"}])

    def test_cliente_da_fabrica_troca_so_o_repositorio(self):
        with mock.patch.dict(os.environ, {"FABRICA_REPO": FABRICA}):
            self.assertIs(repo_de_trabalho.cliente_da_fabrica(self.trabalho), self.fabrica)
            real = Cliente({"GITHUB_REPOSITORY": TRABALHO, "GITHUB_TOKEN": "t"})
            outro = repo_de_trabalho.cliente_da_fabrica(real)
        self.assertEqual((outro.repositorio, outro.token, real.repositorio), (FABRICA, "t", TRABALHO))


class Entrar(unittest.TestCase):
    def test_sem_repo_de_trabalho_nada_muda(self):
        for pedido in ({}, {"REPO_DE_TRABALHO": ""}, {"REPO_DE_TRABALHO": FABRICA}):
            ambiente = {"GITHUB_REPOSITORY": FABRICA, **pedido}
            antes = dict(ambiente)
            self.assertEqual(repo_de_trabalho.entrar(ambiente), antes)
            self.assertEqual(repo_de_trabalho.da_fabrica(FABRICA, ambiente), FABRICA)

    def test_com_repo_de_trabalho_guarda_a_fabrica_mesmo_entrando_duas_vezes(self):
        ambiente = {"GITHUB_REPOSITORY": FABRICA, "REPO_DE_TRABALHO": TRABALHO}
        repo_de_trabalho.entrar(repo_de_trabalho.entrar(ambiente))
        self.assertEqual((ambiente["GITHUB_REPOSITORY"], ambiente["GH_REPO"]), (TRABALHO, TRABALHO))
        self.assertEqual(repo_de_trabalho.da_fabrica(TRABALHO, ambiente), FABRICA)

    def test_cancela_na_fabrica_so_as_rodadas_disparadas_por_ela(self):
        cliente = SimpleNamespace(raiz=f"repos/{TRABALHO}")
        for ambiente, dono in (({"FABRICA_REPO": FABRICA}, FABRICA), ({}, TRABALHO)):
            with mock.patch.dict(os.environ, ambiente):
                disparada = atualiza_pr.raiz_das_rodadas(cliente, "branch=main&event=workflow_dispatch")
                da_pr = atualiza_pr.raiz_das_rodadas(cliente, "head_sha=a")
            self.assertEqual((disparada, da_pr), (f"repos/{dono}/actions/runs", f"repos/{TRABALHO}/actions/runs"))

    def test_execucoes_e_implementando_ficam_na_fabrica(self):
        lidos = []

        def gh(caminho, *args):
            lidos.append(caminho)
            return [{"workflow_runs": []}]

        with mock.patch.dict(os.environ, {"FABRICA_REPO": FABRICA}), mock.patch.object(entrada, "gh", gh):
            entrada.execucoes_de_hoje(TRABALHO)
            entrada.implementando(TRABALHO, 1)
        self.assertTrue(lidos)
        self.assertEqual([um for um in lidos if not um.startswith(f"repos/{FABRICA}/actions/")], [])


GH_FALSO = """#!/bin/sh
echo "gh $GH_REPO $*" >> "$REGISTRO"
exit 1
"""


class Api(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open(self.server.registro, "a", encoding="utf-8") as saida:
            saida.write(f"api {self.path}\n")
        self.send_error(404)

    def log_message(self, *args):
        pass


ENTRADAS = {
    "entrada": ("spec", {"PR_NUMBER": "1", "BRANCH": "x"}),
    "fila": ("reconciliar", {"FILA_PAT": "t", "BASE_REF": "main"}),
    "estado": ("issue 1 agent:blocked", {}),
    "reserva_pr": ("vigiar", {}),
    "pedido_da_pr": ("", {}),
    "retorno": ("conserto", {"PR_NUMBER": "1", "HEAD_SHA": "a"}),
    "laudo": ("anexar", {"NUMERO": "1", "ARQUIVO": "nada"}),
    "conserto": ("decidir", {"PR_NUMBER": "1", "HEAD_SHA": "a", "LEFT_SHA": "b"}),
    "registro_do_revisor": ("", {"PR_NUMBER": "1"}),
    "partida": ("", {"PEDIDO": "agent:review", "NUMERO": "1", "BOT_TOKEN": "t"}),
    "atualiza_pr": ("preparar saida.json", {"BASE_REF": "main"}),
    "atualiza_git": ("publicar-ramo", {"BRANCH": "x", "HEAD_SHA": "a", "BASE_REF": "main"}),
    "passo": ("", {"ACAO": "agenda", "PR": "1", "HEAD_SHA": "a", "LIGADA": "true"}),
    "juncao": ("", {"PR_NUMBER": "1", "HEAD_SHA": "a", "BASE_SHA": "b", "NOVO": "c"}),
    "disparo": ("", {"FABRICA_AMBIENTE": "producao"}),
    "destravar": ("", {"FABRICA_DESTRAVA": "ligada", "MUTACAO_PAT": "t"}),
    "observador": ("preparar", {"PR_NUMBER": "1", "HEAD_SHA": "a", "LEFT_SHA": "b", "RUNNER_TEMP": "."}),
}


class EntradasPublicas(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.registro = self.pasta / "registro"
        for nome in ("gh", "git"):
            (self.pasta / nome).write_text(GH_FALSO.replace("gh $", f"{nome} $"), encoding="utf-8")
            (self.pasta / nome).chmod(0o755)
        servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
        servidor.registro = self.registro
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.url = f"http://127.0.0.1:{servidor.server_port}"

    def chamadas(self, modulo, extra):
        argumentos, proprio = ENTRADAS[modulo]
        evento = self.pasta / "evento.json"
        pr = {"number": 1, "head": {"sha": "a"}}
        dados = {"pull_request": pr, "label": {"name": "agent:review"}}
        if modulo == "pedido_da_pr":
            dados = {"inputs": {"numero": "1", "head": "a" * 40}}
        evento.write_text(json.dumps(dados), encoding="utf-8")
        ambiente = {
            "PATH": f"{self.pasta}{os.pathsep}{os.environ['PATH']}",
            "PYTHONPATH": str(RAIZ),
            "REGISTRO": str(self.registro),
            "GITHUB_API_URL": self.url,
            "GITHUB_REPOSITORY": FABRICA,
            "GH_REPO": FABRICA,
            "GITHUB_TOKEN": "t",
            "GH_TOKEN": "t",
            "GITHUB_EVENT_PATH": str(evento),
            "GITHUB_OUTPUT": str(self.pasta / "saida"),
            "IDENTIDADE": "1",
            "PONTA": "a",
            **proprio,
            **extra,
        }
        self.registro.write_text("", encoding="utf-8")
        with contextlib.suppress(subprocess.TimeoutExpired):
            comando = [sys.executable, "-m", f"scripts.fabrica.{modulo}", *argumentos.split()]
            subprocess.run(comando, env=ambiente, cwd=self.pasta, capture_output=True, timeout=60, check=False)
        return self.registro.read_text(encoding="utf-8").splitlines()

    def conferir(self, extra, esperado, alheio):
        for modulo in ENTRADAS:
            with self.subTest(modulo):
                lidas = self.chamadas(modulo, extra)
                self.assertTrue(lidas, "a entrada não chamou o GitHub")
                self.assertIn(esperado, lidas[0])
                self.assertNotIn(alheio, "\n".join(lidas))

    def test_cada_entrada_usa_o_repo_de_trabalho(self):
        self.conferir({"REPO_DE_TRABALHO": TRABALHO}, TRABALHO, FABRICA)

    def test_sem_repo_de_trabalho_cada_entrada_usa_o_home_repo(self):
        self.conferir({}, FABRICA, TRABALHO)


if __name__ == "__main__":
    unittest.main()
