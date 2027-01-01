import json
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from scripts.fabrica import atualiza_pr, disparo, rodadas
from scripts.fabrica import test_destravar as destrava
from scripts.fabrica import test_gatilho_da_principal as gatilho
from scripts.freios.execucao_da_pr import titulo

HEAD, OUTRO, PRINCIPAL = "a" * 40, "b" * 40, "c" * 40


def na_principal(numero, head, **mudancas):
    dados = dict(event="workflow_dispatch", head_branch="main", head_sha=PRINCIPAL, pull_requests=[])
    return dados | dict(display_title=titulo("agent:review", numero, head)) | mudancas


class Cancelar(unittest.TestCase):
    def cancelar(self, antigas=(), novas=()):
        canceladas = []

        def gh(*args):
            if "POST" in args:
                return canceladas.append(int(args[-1].split("/")[-2]))
            rota = args[-1]
            lote = novas if "branch=main&event=workflow_dispatch&" in rota else antigas
            self.assertTrue(lote is novas or f"head_sha={HEAD}&" in rota)
            return json.dumps([{"workflow_runs": [uma for uma in lote if rota.endswith(f"status={uma['status']}")]}])

        with mock.patch.object(atualiza_pr, "gh", gh):
            atualiza_pr.cancelar(SimpleNamespace(raiz="repos/o/r"), 7, HEAD)
        return canceladas

    def test_cancela_a_disparada_na_principal_so_desta_pr_e_desta_ponta(self):
        novas = (
            dict(na_principal(7, HEAD), id=1, status="in_progress"),
            dict(na_principal(7, HEAD), id=2, status="queued"),
            dict(na_principal(7, OUTRO), id=3, status="in_progress"),
            dict(na_principal(8, HEAD), id=4, status="in_progress"),
            dict(na_principal(7, HEAD, display_title="Agent Update Branch"), id=5, status="in_progress"),
        )
        self.assertEqual([2, 1], self.cancelar(novas=novas))

    def test_a_do_ramo_continua_sendo_cancelada(self):
        desta, alheia = ([{"number": n, "base": {"ref": "main"}}] for n in (7, 8))
        comum = dict(event="pull_request", head_branch="r", head_sha=HEAD, status="queued")
        antigas = (dict(comum, id=1, pull_requests=desta), dict(comum, id=2, pull_requests=alheia))
        self.assertEqual([1], self.cancelar(antigas))


class Retomada(destrava.Base):
    def test_a_disparada_que_falha_volta_com_a_etiqueta_e_a_ponta_da_pr(self):
        for fluxo, marca in (("agent-review.yml", "agent:review"), ("agent-implement-pr.yml", "agent:implement")):
            with self.subTest(fluxo):
                self.api = destrava.GitHub(fluxo=fluxo)
                self.api.execucao |= na_principal(7, destrava.HEAD)
                self.pedidos_do_teto.clear()
                self.assertTrue(self.falhar())
                self.assertEqual([marca], self.api.marcas)
                self.assertEqual({(marca, "55")}, set(self.pedidos_do_teto))
                self.assertEqual([destrava.HEAD], [recibo.head for recibo in self.recibos()])


class EtiquetaAntesDoFim(unittest.TestCase):
    def test_espera_a_execucao_acabar_e_a_varredura_seguinte_dispara_uma_vez(self):
        falha = gatilho.rodada(1, status="in_progress", conclusion=None)
        api = gatilho.Api(gatilho.proposta(), novas=[falha])
        self.assertEqual((0, []), (disparo.varrer(api), api.disparos))
        falha.update(status="completed", conclusion="failure")
        self.assertEqual(0, disparo.varrer(api))
        self.assertEqual(1, len(api.disparos))


class SoDepoisDeFalhar(unittest.TestCase):
    def test_o_laco_ouve_a_disparada_que_falhou_e_so_ela(self):
        run = "github.event.workflow_run"
        regra = gatilho.fluxo("loop")["jobs"]["next-step"]["if"]
        disparada = {
            **gatilho.Troca.ligada,
            "vars.FABRICA_AMBIENTE": "fabrica",
            "github.event_name": "workflow_run",
            f"{run}.path": ".github/workflows/agent-review.yml",
            f"{run}.event": "workflow_dispatch",
            f"{run}.head_branch": "main",
            f"{run}.head_repository.full_name": gatilho.REPO,
        }
        for fim in ("failure", "success", "cancelled", "skipped", ""):
            with self.subTest(fim):
                self.assertEqual(fim == "failure", gatilho.vale(regra, {**disparada, f"{run}.conclusion": fim}))
        falhou = {**disparada, f"{run}.conclusion": "failure"}
        self.assertFalse(gatilho.vale(regra, {**falhou, f"{run}.head_branch": "pi/teste"}))


class Chaves(unittest.TestCase):
    def test_uma_chave_no_repositorio_responde_sim_e_nenhuma_responde_nao(self):
        passo = gatilho.fluxo("chaves")["jobs"]["conferir"]["steps"][-1]
        condicao, sim, nao = re.fullmatch(
            r"\$\{\{ (.+) && '(\w+)' \|\| '(\w+)' \}\}", passo["env"]["CHAVE_NO_REPOSITORIO"]
        ).groups()
        casos = (((), "nao"), (("FACTORY_PAT",), "sim"), (("CLAUDE_CODE_OAUTH_TOKEN",), "sim"))
        for existem, esperado in casos:
            with self.subTest(existem):
                contexto = {f"secrets.{nome}": "x" for nome in existem}
                self.assertEqual(esperado, sim if gatilho.vale(condicao, contexto) else nao)


class Paginas(unittest.TestCase):
    def test_a_rodada_da_segunda_pagina_tambem_conta(self):
        cheia = [{"id": n, "event": "push"} for n in range(rodadas.POR_PAGINA)]
        paginas = {"1": cheia, "2": [gatilho.rodada(900)]}
        pedidas = []

        def pedir(_metodo, rota):
            pagina = rota.rpartition("&page=")[2]
            pedidas.append(pagina)
            return {"workflow_runs": paginas[pagina]}

        lidas = list(rodadas.despachadas(SimpleNamespace(pedir=pedir), "agent-review.yml", gatilho.proposta()))
        self.assertEqual(([900], ["1", "2"]), ([uma["id"] for uma in lidas], pedidas))


if __name__ == "__main__":
    unittest.main()
