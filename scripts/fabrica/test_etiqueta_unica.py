import json
import re
import subprocess
import unittest
from unittest.mock import patch

import yaml

from scripts.fabrica import cota_etapa, entrada, estado
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ
from scripts.fabrica.test_gatilho_da_principal import vale
from scripts.freios.github_api import ErroDoGitHub

PASTA = RAIZ / ".github/workflows"
NOVO = "agent-etiqueta.yml"
ETAPAS = ("explore", "research", "triage", "prototype", "benchmark")
ALHEIAS = ("bug", "agent:implement", "agent:review", "agent:spec", "agent:implement-spec", "agent:research-queued")


def roteador():
    return yaml.safe_load((PASTA / NOVO).read_text(encoding="utf-8"))


def dispara(etiqueta, chave="ligada"):
    regra = re.sub(
        r"contains\(fromJSON\('(.*?)'\), github\.event\.label\.name\)",
        lambda achado: "1 == 1" if etiqueta in json.loads(achado[1]) else "1 == 0",
        roteador()["jobs"]["etapa"]["if"],
    )
    return vale(regra, {"vars.FABRICA_AGENTES": chave})


class Roteador(unittest.TestCase):
    def test_cada_etiqueta_chama_a_etapa(self):
        for nome in ETAPAS:
            with self.subTest(etiqueta=nome):
                self.assertTrue(dispara(f"agent:{nome}"))
                self.assertFalse(dispara(f"agent:{nome}", "desligada"))
        self.assertEqual({f"agent:{nome}" for nome in ETAPAS}, estado.ETAPAS)

    def test_etiqueta_de_outra_coisa_nao_inicia_etapa(self):
        for etiqueta in ALHEIAS:
            with self.subTest(etiqueta=etiqueta):
                self.assertFalse(dispara(etiqueta))

    def test_mesmas_permissoes_chaves_e_nome_de_execucao(self):
        dados = roteador()
        self.assertEqual({"issues": {"types": ["labeled"]}}, dados[True])
        self.assertEqual(
            dict.fromkeys(("contents", "actions", "issues", "pull-requests"), "read"), dados["permissions"]
        )
        self.assertNotIn("concurrency", dados)
        self.assertEqual("${{ github.event.label.name }} #${{ github.event.issue.number }}", dados["run-name"])
        self.assertEqual(["etapa"], list(dados["jobs"]))
        job = dados["jobs"]["etapa"]
        self.assertEqual({"if", "uses", "secrets"}, set(job))
        self.assertEqual("./.github/workflows/agent-etapa.yml", job["uses"])
        chaves = ("FACTORY_PAT", "CLAUDE_CODE_OAUTH_TOKEN")
        self.assertEqual({chave: f"${{{{ secrets.{chave} }}}}" for chave in chaves}, job["secrets"])

    def test_os_cinco_antigos_sairam(self):
        for nome in ETAPAS:
            self.assertFalse((PASTA / f"agent-{nome}.yml").exists(), nome)


class Teto(unittest.TestCase):
    def contar(self, falha):
        def gh(caminho, *_):
            if "/jobs" in caminho:
                return {"jobs": []}
            fluxo = caminho.split("/workflows/")[1].split("/")[0]
            if fluxo not in (NOVO, "agent-research.yml"):
                raise subprocess.CalledProcessError(1, "gh", stderr=falha)
            run = {"id": 1, "conclusion": "success", "path": f".github/workflows/{fluxo}"}
            return [{"workflow_runs": [run]}]

        casa = patch.object(entrada, "FLUXOS", (NOVO,))
        with casa, patch.object(entrada, "gh", side_effect=gh):
            return entrada.execucoes_de_hoje("org/r")

    def test_conta_a_execucao_nova_e_a_antiga(self):
        self.assertEqual(2, self.contar("gh: Not Found (HTTP 404)"))

    def test_erro_que_nao_e_fluxo_ausente_nao_some_da_conta(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.contar("gh: Server Error (HTTP 502)")

    def test_recusa_por_cota_no_fluxo_novo_nao_gasta(self):
        run = {"id": 1, "conclusion": "success", "path": f".github/workflows/{NOVO}"}
        job = {"name": "etapa / apply", "steps": [{"name": "Quota only", "conclusion": "success"}]}
        with patch.object(entrada, "gh", return_value={"jobs": [job]}):
            self.assertFalse(entrada.gastou("org/r", run))


def execucao(titulo, status="completed"):
    return {"display_title": titulo, "status": status, "created_at": "2027-01-02", "conclusion": "success"}


class Cliente:
    def __init__(self, novas, antigas=(), falha=None):
        self.runs = {NOVO: list(novas), "agent-research.yml": list(antigas)}
        self.falha = falha

    def pedir(self, _, caminho):
        fluxo = caminho.split("/")[2]
        if self.falha and fluxo != NOVO:
            raise ErroDoGitHub(f"o GitHub respondeu {self.falha} a {caminho}")
        return {"workflow_runs": self.runs[fluxo]}

    def todas(self, _):
        return [{"event": "labeled", "created_at": "2027-01-01", "label": {"name": "agent:research"}}]


class Fila(unittest.TestCase):
    def test_etapa_ocupada_pelo_fluxo_novo_ou_antigo_e_nao_pela_vizinha(self):
        rodando = execucao("agent:research #7", "in_progress")
        vizinha = execucao("agent:explore #7", "in_progress")
        self.assertTrue(cota_etapa.ocupada(Cliente([rodando]), "agent:research"))
        self.assertTrue(cota_etapa.ocupada(Cliente([], [rodando]), "agent:research"))
        self.assertFalse(cota_etapa.ocupada(Cliente([vizinha]), "agent:research"))

    def test_pedido_terminado_e_achado_no_fluxo_novo_ou_antigo(self):
        feita = execucao("agent:research #7")
        self.assertTrue(cota_etapa.terminou(Cliente([feita]), 7, "agent:research"))
        self.assertTrue(cota_etapa.terminou(Cliente([], [feita]), 7, "agent:research"))
        self.assertTrue(cota_etapa.terminou(Cliente([feita], falha=404), 7, "agent:research"))
        with self.assertRaises(ErroDoGitHub):
            cota_etapa.terminou(Cliente([feita], falha=502), 7, "agent:research")


if __name__ == "__main__":
    unittest.main()
