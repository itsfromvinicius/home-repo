import argparse
import json
import types
import unittest
from pathlib import Path

from scripts import crew
from scripts.test_crew_autoatualiza import AutoatualizaCase
from scripts.test_crew_frota import Repasse
from scripts.test_crew_mesclar import PR, SHA, Mesclar
from scripts.test_crew_uma_revisao import Base, argumentos

ATIVA = "agent:in-progress"
URL = "https://github.com/dono/test/actions/runs/77"


def execucao(titulo="agent:review #5 abc", fluxo="agent-review", **campos):
    padrao = dict(
        path=".github/workflows/%s.yml" % fluxo,
        event="workflow_dispatch",
        head_branch="main",
        display_title=titulo,
        html_url=URL,
        status="in_progress",
    )
    return {**padrao, **campos}


class GitHub:
    def __init__(self, *execucoes, etiquetas=(ATIVA,), fora=None):
        self.execucoes, self.etiquetas, self.fora, self.rotas = execucoes, etiquetas, fora, []

    def __call__(self, argumentos):
        rota = argumentos[0]
        self.rotas.append(rota)
        if self.fora:
            raise self.fora
        if "/actions/runs?" in rota:
            situacao = rota.split("status=")[1].split("&")[0]
            return "".join(json.dumps(um) + "\n" for um in self.execucoes if um["status"] == situacao)
        if rota.endswith("/labels"):
            return "".join(nome + "\n" for nome in self.etiquetas)
        return "pi/ramo-da-pr\n"


class Recusa(unittest.TestCase):
    def setUp(self):
        self.mod = crew.module("crew_em_execucao")

    def recusa(self, gh, **campos):
        return self.mod.recusa(("dono/test", 5), gh, **campos)

    def test_execucao_viva_recusa_e_diz_qual_esperar(self):
        for situacao in ("requested", "waiting", "pending", "queued", "in_progress"):
            with self.subTest(situacao):
                dito = self.recusa(GitHub(execucao(status=situacao)))
                self.assertIn(URL, dito)
                self.assertIn("PR #5", dito)

    def test_etiqueta_de_execucao_terminada_deixa_passar(self):
        self.assertIsNone(self.recusa(GitHub(execucao(status="completed"))))

    def test_sem_a_etiqueta_nem_procura_execucao(self):
        gh = GitHub(execucao(), etiquetas=("outra",))
        self.assertIsNone(self.recusa(gh))
        self.assertEqual(gh.rotas, ["repos/dono/test/issues/5/labels"])

    def test_cada_fluxo_que_reserva_a_pr_conta(self):
        casos = (
            execucao("agent:implement #5 abc", "agent-implement-pr"),
            execucao("agent:update-branch #5", "agent-update-branch"),
            execucao("Título da PR", event="pull_request", head_branch="pi/ramo-da-pr"),
        )
        for caso in casos:
            with self.subTest(caso["display_title"]):
                self.assertIn(URL, self.recusa(GitHub(caso)))

    def test_os_fluxos_de_verdade_dizem_no_nome_qual_pr_atendem(self):
        pasta = Path(__file__).parents[1] / ".github" / "workflows"
        for fluxo, pedido in self.mod.FLUXOS.items():
            with self.subTest(fluxo):
                [nome] = [
                    x for x in (pasta / fluxo).read_text(encoding="utf-8").splitlines() if x.startswith("run-name:")
                ]
                self.assertIn("%s #" % pedido, nome)

    def test_execucao_de_outra_pr_ou_de_outro_fluxo_nao_prende(self):
        casos = (
            execucao("agent:review #50 abc"),
            execucao("Outra", event="pull_request", head_branch="pi/outro"),
            execucao("Outra", event="pull_request", head_branch="pi/zelo"),
            execucao("agent:review #5 abc", "freios"),
        )
        for caso in casos:
            with self.subTest(caso["display_title"], fluxo=caso["path"]):
                self.assertIsNone(self.recusa(GitHub(caso)))

    def test_o_evento_decide_se_vale_o_ramo_ou_o_nome_da_execucao(self):
        for evento in ("push", "workflow_dispatch"):
            with self.subTest(evento):
                alheia = execucao("agent:review #9 abc", event=evento, head_branch="pi/ramo-da-pr")
                self.assertIsNone(self.recusa(GitHub(alheia)))

    def test_caminho_do_fluxo_com_a_ref_no_fim_ainda_vale(self):
        com_ref = execucao(path=".github/workflows/agent-review.yml@refs/heads/main")
        self.assertIn(URL, self.recusa(GitHub(com_ref)))

    def test_github_sem_resposta_diz_o_motivo(self):
        dito = self.recusa(GitHub(fora=self.mod.Fail("revisao", "HTTP 502")))
        self.assertIn("HTTP 502", dito)
        self.assertIn("não consegui conferir", dito)

    def test_resposta_ilegivel_tambem_recusa(self):
        self.assertIn("não consegui conferir", self.recusa(lambda _: "<html>", etiquetas={ATIVA}))


class Rascunho(unittest.TestCase):
    setUp, trocar, gh = Mesclar.setUp, Mesclar.trocar, Mesclar.gh

    def preparar(self, github):
        self.pr.update(isDraft=True, labels=[dict(name=ATIVA)])
        self.trocar(crew.module("crew_uma_revisao"), "chamar_gh", github)
        self.trocar(crew, "EVENTS", crew.STATE + "/events.jsonl")

    def pedir(self, **campos):
        return self.mesclar.comando(
            types.SimpleNamespace(alvo="PerpetualMiner#1205", sha=SHA, cancelar=False, **campos)
        )

    def test_viva_nao_tira_do_rascunho(self):
        self.preparar(GitHub(execucao("agent:review #1205 abc")))
        with self.assertRaises(crew.Fail) as caught:
            self.pedir()
        self.assertIn(URL, caught.exception.error)
        self.assertIn("--mesmo-em-execucao", caught.exception.error)
        self.assertEqual(self.chamadas, [])

    def test_terminada_tira_do_rascunho(self):
        self.preparar(GitHub())
        self.pedir()
        self.assertEqual(self.chamadas, [["ready"]])

    def test_emergencia_passa_e_fica_registrada(self):
        self.preparar(GitHub(execucao("agent:review #1205 abc")))
        self.pedir(mesmo_em_execucao="post sai em 10 min")
        self.assertEqual(self.chamadas, [["ready"]])
        [evento] = [e for e in crew.read_events() if e["kind"] == "pr_em_execucao_forcada"]
        self.assertEqual((evento["worker"], evento["motivo"]), (PR, "post sai em 10 min"))
        self.assertIn(URL, evento["recusa"])

    def test_emergencia_em_branco_nao_vale(self):
        self.preparar(GitHub(execucao("agent:review #1205 abc")))
        with self.assertRaises(crew.Fail):
            self.pedir(mesmo_em_execucao="  ")


class Conserto(Base):
    def conferir(self, github, **campos):
        self.mod.chamar_gh = github
        a = argumentos(type="implement", etapa="fix", task="fix-x", pr="5", **campos)
        return self.crew.module("crew_etapas").conferir(a, "t-fix", "Conserte a PR #5")

    def preparar(self):
        self.mod.gravar_livro({"dono/test#5": {"etapa": "review"}})

    def test_worker_de_conserto_nao_abre_com_execucao_viva(self):
        self.preparar()
        with self.assertRaises(self.crew.Fail) as caught:
            self.conferir(GitHub(execucao()))
        self.assertEqual(caught.exception.step, "em_execucao")
        self.assertEqual(self.mod.ler_livro()["dono/test#5"]["etapa"], "review")

    def test_tarefa_que_sai_da_fila_tambem_confere(self):
        self.preparar()
        with self.assertRaises(self.crew.Fail):
            self.conferir(GitHub(execucao()), da_fila=True)

    def test_pedido_sem_o_campo_de_ensaio_confere(self):
        self.mod.chamar_gh = GitHub(execucao())
        alvo = types.SimpleNamespace(slug="dono/test", numero=5, chave="dono/test#5")
        with self.assertRaises(self.crew.Fail):
            self.crew.module("crew_etapas").conferir_execucao(types.SimpleNamespace(), alvo)

    def test_terminada_deixa_abrir(self):
        self.preparar()
        self.assertIn("pi/ramo-da-pr", self.conferir(GitHub()))

    def test_fila_guarda_a_emergencia_e_espera_sem_acusar_falha(self):
        self.assertIn("mesmo_em_execucao", self.crew.module("crew_fila").OPCIONAIS)
        self.assertIn("em_execucao", self.crew.module("crew_fila_abrir").DO_AMBIENTE)

    def test_spawn_e_mesclar_aceitam_a_emergencia(self):
        p = argparse.ArgumentParser()
        sub = p.add_subparsers()
        sub.add_parser("spawn")
        self.crew.module("crew_etapas").registrar(sub)
        self.crew.module("crew_mesclar").registrar(sub)
        for linha in (["spawn"], ["mesclar", "7"]):
            with self.subTest(linha):
                self.assertEqual(p.parse_args([*linha, "--mesmo-em-execucao", "x"]).mesmo_em_execucao, "x")


class Vigia(AutoatualizaCase):
    def preparar(self, execucoes):
        self.prs(1)
        lista = json.loads(self.dirty_json)
        lista[0]["labels"] = [dict(name=ATIVA)]
        self.dirty_json = json.dumps(lista)
        github = GitHub(*execucoes)
        basico = self.mod.gh
        self.mod.gh = lambda cwd, *args: (0, github(list(args[1:]))) if args[0] == "api" else basico(cwd, *args)
        self.tentadas = []
        self.mod.tentar = lambda *args: self.tentadas.append(args) or ("atualizada", [])

    def test_viva_nao_empurra_nem_desiste(self):
        self.preparar([execucao("agent:review #1 abc")])
        self.mod.rodada(agora=1000)
        self.assertEqual(self.tentadas, [])
        self.mod.gh = lambda cwd, *args: (0, "") if args[0] == "api" else self.gh(cwd, *args)
        self.mod.rodada(agora=2000)
        self.assertEqual(len(self.tentadas), 1)

    def test_worker_do_ramo_so_e_chamado_depois_que_a_execucao_termina(self):
        self.preparar([execucao("agent:review #1 abc")])
        self.add_worker(name="t-dono", branch="pi/job1")
        self.assertEqual([item[1] for item in self.mod.rodada(agora=1000)["feito"]], ["em_execucao"])
        self.assertEqual([e for e in self.crew.read_events() if e["kind"] == "told"], [])
        self.mod.gh = lambda cwd, *args: (0, "") if args[0] == "api" else self.gh(cwd, *args)
        self.mod.rodada(agora=2000)
        self.assertEqual([e["worker"] for e in self.crew.read_events() if e["kind"] == "told"], ["t-dono"])

    def test_viva_diz_na_rodada_qual_execucao_esperar(self):
        self.preparar([execucao("agent:review #1 abc")])
        [erro] = self.mod.rodada(agora=1000)["erros"]
        self.assertIn("Test#1: não empurrei: a PR #1", erro)
        self.assertIn(URL, erro)

    def test_github_sem_resposta_nao_empurra_e_diz_o_motivo(self):
        for agora, codigo in ((1000, 1), (2000, -9)):
            with self.subTest(codigo):
                self.preparar([])
                self.mod.gh = lambda cwd, *args, c=codigo: (c, "HTTP 502") if args[0] == "api" else self.gh(cwd, *args)
                [erro] = self.mod.rodada(agora=agora)["erros"]
                self.assertIn("HTTP 502", erro)
                self.assertEqual(self.tentadas, [])

    def test_terminada_empurra(self):
        self.preparar([])
        self.mod.rodada(agora=1000)
        self.assertEqual(len(self.tentadas), 1)


class OutraMaquina(Repasse):
    def test_conserto_repassado_leva_a_pr_e_a_emergencia(self):
        pedido = dict(repo="home", task="tarefa", host="pc", request="faça x")
        campos = dict(etapa="fix", pr="5", mesmo_em_execucao="post sai em 10 min")
        for dados in (campos, dict.fromkeys(campos)):
            with self.subTest(dados):
                self.na_vps_rodar("spawn", **pedido, **dados)
                lido = self.analisar(self.enviados[-1][1])
                self.assertEqual({nome: getattr(lido, nome) for nome in campos}, dados)


del Mesclar, Base, AutoatualizaCase, Repasse

if __name__ == "__main__":
    unittest.main()
