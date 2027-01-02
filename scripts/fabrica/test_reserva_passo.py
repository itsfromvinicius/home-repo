import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from scripts.fabrica import entrada, mescla_vps as vps, passo, reserva_passo as reserva
from scripts.fabrica import test_gatilho_da_principal as gatilho
from scripts.fabrica.test_mescla_vps import pronta
from scripts.fabrica.test_passo import HEAD, VELHO
from scripts.freios.github_api import ErroDoGitHub


class Escrita:
    def __init__(self, pr):
        self.pr = pr
        self.reservas = {}
        self.mesclas = []

    def pedir(self, metodo, rota, corpo=None):
        if metodo == "POST" and rota == reserva.ROTA:
            chave = f"{rota}/{corpo['name']}"
            if chave in self.reservas:
                raise ErroDoGitHub("o GitHub respondeu 409 a actions/variables")
            self.reservas[chave] = dict(corpo, created_at=datetime.now(timezone.utc).isoformat())
        elif metodo == "GET":
            return self.reservas[rota]
        elif metodo == "DELETE":
            del self.reservas[rota]
        elif metodo == "PUT" and rota == "pulls/12/merge":
            if corpo != {"sha": self.pr["head"]["sha"], "merge_method": "merge"} or self.pr["state"] != "open":
                raise ErroDoGitHub("ponta diferente")
            self.mesclas.append(corpo)
            self.pr["state"] = "closed"
            return {"merged": True, "sha": "c" * 40}
        else:
            raise AssertionError((metodo, rota))


class Corridas(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ"))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))
        self.api = pronta()
        self.modo = self.api.recursos["actions/variables/FABRICA_VPS"]
        self.modo.update(value="ligada")
        self.pr = self.api.recursos["pulls/12"]
        self.escrita = Escrita(self.pr)
        self.env = dict(FABRICA_VPS="ligada", PR="12", HEAD_SHA=HEAD, GITHUB_RUN_ID="11", RESERVA_PAT="teste")
        self.enterContext(patch.object(reserva, "Cliente", return_value=self.escrita))

    def rodar(self):
        vps.rodada(self.api, {}, self.escrita)

    def test_duas_decisoes_sobre_o_mesmo_head(self):
        with reserva.reservar(self.escrita, 12, HEAD) as livre:
            self.assertTrue(livre)
            reserva.agenda(self.env, lambda: self.fail("Actions entrou durante a rodada da VPS"))
            self.rodar()
            self.assertEqual([], self.escrita.mesclas)
        reserva.agenda(self.env, self.rodar)
        self.assertEqual([], self.escrita.mesclas)
        self.rodar()
        self.rodar()
        self.assertEqual(1, len(self.escrita.mesclas))

    def test_vps_caiu_depois_de_reservar_relogio_retoma(self):
        reserva.criar(self.escrita, f"PASSO_12_{HEAD.upper()}", "vps:interrompida")
        for item in self.escrita.reservas.values():
            item.update(created_at="2020-01-01T00:00:00Z")
        with patch.object(passo, "exigir", self.api.gh):
            reserva.agenda(self.env, lambda: passo.automatico(self.api, 12, "agenda", HEAD))
        self.assertEqual(HEAD, self.api.efeitos[0][-1])
        self.assertFalse(self.escrita.reservas)

    def test_queda_depois_da_decisao_e_commit_antes_do_put(self):
        with patch.object(vps, "avaliar", side_effect=OSError):
            self.rodar()
        self.assertFalse(self.escrita.reservas)
        self.api.trocar_depois(f"git/trees/{HEAD}?recursive=1", lambda r: self.trocar_apos_parecer())
        self.rodar()
        self.assertEqual(VELHO, self.pr["head"]["sha"])
        self.assertEqual([], self.escrita.mesclas)

    def trocar_apos_parecer(self):
        self.api.trocar_depois("pulls/12/reviews", lambda r: self.pr["head"].update(sha=VELHO))

    def test_revisao_so_com_chave_e_uma_vez(self):
        self.api.recursos["pulls/12/reviews"] = []
        chave = self.api.recursos["actions/variables/FABRICA_VPS_REVISAO"]
        with patch.object(passo, "exigir", self.api.gh), patch.object(entrada, "teto_da_pr", return_value=None):
            chave.update(value="")
            self.rodar()
            self.assertFalse(self.api.efeitos)
            chave.update(value="ligada")
            self.rodar()
            self.rodar()
        self.assertEqual([("pr", "edit", "12", "--add-label", "agent:review")], self.api.efeitos)

    def test_desligar_depois_de_listar_as_prs_impede_a_mescla(self):
        self.api.trocar_depois("pulls", lambda r: r["actions/variables/FABRICA_VPS"].update(value="desligada"))
        self.rodar()
        self.assertEqual([], self.escrita.mesclas)
        self.assertFalse(self.escrita.reservas)

    def test_agenda_so_toma_reserva_de_execucao_encerrada(self):
        nome = f"PASSO_12_{HEAD.upper()}"
        execucao = {"status": "in_progress"}
        self.escrita.reservas["actions/runs/9"] = execucao
        reserva.criar(self.escrita, nome, "9:outra")
        seguir = Mock()
        reserva.agenda(self.env, seguir)
        seguir.assert_not_called()
        execucao["status"] = "completed"
        reserva.agenda(self.env, seguir)
        seguir.assert_called_once()
        self.assertNotIn(f"{reserva.ROTA}/{nome}", self.escrita.reservas)

    def test_vps_solta_a_reserva_enquanto_a_agenda_confere(self):
        seguir = Mock()
        ocupada = ErroDoGitHub("o GitHub respondeu 409 a actions/variables")
        for codigo, passa in ((404, True), (500, False)):
            solta = ErroDoGitHub(f"o GitHub respondeu {codigo} a actions/variables/x")
            with patch.object(self.escrita, "pedir", side_effect=[ocupada, solta]):
                try:
                    reserva.agenda(self.env, seguir)
                    passou = True
                except ErroDoGitHub:
                    passou = False
            self.assertEqual(passa, passou, codigo)
        seguir.assert_not_called()

    def test_observacao_e_desligado_nunca_escrevem(self):
        for modo in ("observar", "", "desligada"):
            self.modo.update(value=modo)
            escrita = Mock()
            vps.rodada(self.api, {}, escrita)
            escrita.pedir.assert_not_called()

    def test_evento_pula_maquina_mas_relogio_segue(self):
        contexto = {
            **gatilho.Troca.ligada,
            "vars.FABRICA_VPS": "ligada",
            "github.event_name": "pull_request",
            "github.event.pull_request.head.repo.full_name": gatilho.Troca.ligada["github.repository"],
        }
        regra = gatilho.fluxo("loop")["jobs"]["next-step"]["if"]
        self.assertFalse(gatilho.vale(regra, contexto))
        self.assertTrue(gatilho.vale(regra, {**contexto, "vars.FABRICA_VPS": ""}))
        relogio = gatilho.fluxo("promote-queued")
        jobs = relogio["jobs"]
        agenda = jobs["listar"]["if"]
        for indice, item in enumerate(relogio[True]["schedule"]):
            env = {
                **contexto,
                "github.event_name": "schedule",
                "github.event.schedule": item["cron"],
                "github.ref_name": "main",
                "github.event.repository.default_branch": "main",
                "vars.FABRICA_FILA": "ligada",
            }
            self.assertTrue(gatilho.vale(agenda, env))
            self.assertEqual(indice == 0, gatilho.vale(agenda, {**env, "vars.FABRICA_VPS": ""}))
            for nome in ("promote", "etapas"):
                self.assertEqual(indice == 0, gatilho.vale(jobs[nome]["if"], env))
