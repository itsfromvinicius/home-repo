import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts.fabrica import check_da_porta, comum, falha, mesclar, porta, sim, tarefas
from scripts.fabrica.comum import Recusa
from scripts.fabrica.github_de_ensaio import CORPO, HEAD, REPO, GitHub, erro

NOVO = "c" * 40
MODULOS = (comum, falha, mesclar, check_da_porta, tarefas, sim)


class Base(unittest.TestCase):
    def setUp(self):
        self.github, self.relogio = GitHub(), 0
        self.github.pr()
        self.porta("success")
        descritor, self.saida = tempfile.mkstemp()
        os.close(descritor)
        self.addCleanup(os.remove, self.saida)
        for alvo, nome, troca in (
            *((modulo, "gh", self.github) for modulo in MODULOS),
            (falha, "texto", self.github.texto),
            (mesclar.time, "sleep", self.dormir),
            (mesclar.time, "monotonic", lambda: self.relogio),
        ):
            um = mock.patch.object(alvo, nome, troca)
            um.start()
            self.addCleanup(um.stop)

    def dormir(self, segundos):
        self.relogio += segundos

    def porta(self, conclusao, titulo="", head=HEAD, corpo=CORPO):
        self.github.check(
            head, check_da_porta.NOME, conclusao, external_id=porta.marca_do_corpo(corpo), output={"title": titulo}
        )

    def ambiente(self, **mais):
        return {
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": "9",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_OUTPUT": self.saida,
            "NUMERO": "5",
            "HEAD": HEAD,
            "PRINCIPAL": "main",
            **mais,
        }

    def rodar(self, passo=mesclar.juntar, **mais):
        mesclar.da_fila(passo)(self.ambiente(**mais))

    def recusada(self, passo=mesclar.juntar, **mais):
        with self.assertRaises((Recusa, subprocess.CalledProcessError)) as erro:
            self.rodar(passo, **mais)
        self.assertEqual(list(self.github.ramos), ["main"])
        return str(erro.exception)


class Fila(Base):
    def test_testa_a_soma_e_a_main_vira_aquela_soma(self):
        self.rodar()
        self.assertEqual(self.github.ramos, {"main": "m0+a"})
        self.assertEqual(self.github.disparos, [("freios.yml", "m0+a", None)])
        self.assertEqual(
            {um["name"]: um["conclusion"] for um in self.github.checks["m0+a"]},
            {"Registro da PR": "success", "Porta": "success"},
        )

    def test_disparo_perdido_ou_no_commit_velho_dispara_de_novo(self):
        for recusa in (False, True):
            with self.subTest(recusa=recusa):
                self.github.ramos["main"], self.github.disparos = "m0", []
                self.github.disparos_perdidos, self.github.recusa_disparo = 2, recusa
                self.rodar()
                self.assertEqual(self.github.ramos, {"main": "m0+a"})
                self.assertEqual(self.github.disparos[-1], ("freios.yml", "m0+a", None))

    def test_teste_que_nunca_comeca_para_com_motivo(self):
        self.github.disparos_perdidos = 99
        self.assertIn("não começou", self.recusada())
        self.assertEqual(len(self.github.disparos), mesclar.DISPAROS)
        self.assertLess(self.relogio, 10 * 60)
        self.assertEqual(self.github.rotulos[5], ["fabrica:parada"])

    def test_recusa_que_nao_e_do_ramo_novo_nao_repete(self):
        rotas = [(padrao, self.sem_permissao if "dispatches" in padrao else acao) for padrao, acao in self.github.ROTAS]
        with mock.patch.object(self.github, "ROTAS", rotas):
            self.recusada()
        self.assertEqual(self.negados, 1)

    negados = 0

    def sem_permissao(self, *_):
        self.negados += 1
        raise erro(403)

    def test_main_que_anda_refaz_a_soma(self):
        self.github.antes_de_avancar = [lambda: self.github.ramos.update(main="m1")]
        self.rodar()
        self.assertEqual(self.github.ramos, {"main": "m1+a"})
        self.assertEqual([soma for _, soma, _ in self.github.disparos], ["m0+a", "m1+a"])

    def test_passam_sozinhas_e_quebram_juntas(self):
        self.github.pr(6, "b" * 40)
        self.porta("success", head="b" * 40)
        self.github.resultado["m0+a+b"] = "failure"
        self.rodar()
        self.assertIn("check vermelho", self.recusada(NUMERO="6", HEAD="b" * 40))
        self.assertEqual(self.github.disparos[-1], ("corrigir.yml", "m0+a", {"numero": "6", "corrida": "m0+a+b"}))
        self.assertEqual(self.github.ramos["main"], "m0+a")
        self.assertEqual(self.github.rotulos, {5: ["fabrica:na-fila-esperando-checks"], 6: ["fabrica:corrigir"]})
        self.assertIn("Saiu da fila", self.github.comentarios[6][0])
        self.assertEqual(check_da_porta.ultimos(REPO, "b" * 40)["Porta"]["conclusion"], "failure")

    def test_a_soma_sai_com_o_dono_como_autor(self):
        self.rodar()
        self.assertEqual(self.github.autores, ["7+x@users.noreply.github.com"])

    def test_falha_de_maquina_repete_e_nao_chama_o_agente(self):
        self.github.resultado["m0+a"], self.github.log = "failure", "npm error ECONNRESET"
        self.assertIn("falha de máquina", self.recusada())
        self.assertEqual(self.github.repetidas, ["m0+a"] * 2)
        self.assertEqual([fluxo for fluxo, *_ in self.github.disparos], ["freios.yml"])
        self.assertEqual(self.github.rotulos[5], ["fabrica:parada"])

    def test_so_a_autoria_da_soma_nao_e_defeito_da_pr(self):
        self.github.resultado["m0+a"], self.github.log = "failure", "✗ autoria: um commit (1)"
        self.assertIn("autoria", self.recusada())
        self.assertEqual([fluxo for fluxo, *_ in self.github.disparos], ["freios.yml"])
        self.assertEqual(self.github.rotulos[5], ["fabrica:parada"])

    def test_sem_poder_nao_entra(self):
        for muda in (
            {"head": {"sha": NOVO}},
            {"state": "closed"},
            {"base": {"ref": "outra"}},
            {"body": CORPO + "\nApaga x."},
        ):
            with self.subTest(muda=muda), mock.patch.dict(self.github.prs[5], muda):
                self.recusada()
        self.github.rotulos[5] = []
        self.assertIn("etiqueta", self.recusada())
        self.assertEqual(self.github.disparos, [])

    def test_sem_o_sim_nao_entra(self):
        self.porta("failure", sim.ESPERA_O_SIM)
        self.assertIn("Porta", self.recusada())
        self.assertEqual(self.github.disparos, [])

    def test_commit_novo_durante_o_teste_nao_entra(self):
        original = self.github.execucoes
        with mock.patch.object(
            self.github,
            "ROTAS",
            [
                (
                    p,
                    (lambda g, d, s: (g.prs[5]["head"].update(sha=NOVO), original(d, s))[1])
                    if "runs" in p and "actions" in p
                    else a,
                )
                for p, a in self.github.ROTAS
            ],
        ):
            self.assertIn("mudou depois", self.recusada())
        self.assertEqual(self.github.ramos["main"], "m0")

    def test_conflito_teste_cancelado_e_protecao(self):
        self.github.conflito = True
        self.assertIn("conflito", self.recusada())
        self.github.conflito, self.github.resultado["m0+a"] = False, "cancelled"
        self.porta("success")
        self.github.rotulos[5] = ["fabrica:na-fila-esperando-checks"]
        self.assertIn("falha de máquina", self.recusada())
        self.github.resultado, self.github.protegida, self.github.rotulos[5] = (
            {},
            True,
            ["fabrica:na-fila-esperando-checks"],
        )
        self.assertIn("proteção", self.recusada())
        self.assertEqual(self.github.rotulos[5], ["fabrica:parada"])


class Espera(Base):
    def test_espera_o_registro_acordar(self):
        self.github.check(HEAD, "Registro da PR", "failure")
        original = self.dormir

        def acorda(segundos):
            original(segundos)
            self.github.check(HEAD, "Registro da PR")

        with mock.patch.object(mesclar.time, "sleep", acorda):
            self.rodar(mesclar.esperar)

    def test_check_preso_com_sucesso_so_passa_se_nao_for_exigido(self):
        self.github.check(HEAD, "Ensaio", "success", status="in_progress")
        self.rodar(mesclar.esperar)
        self.rodar()
        self.assertEqual(self.github.ramos, {"main": "m0+a"})
        for nome in mesclar.EXIGIDOS:
            with self.subTest(nome=nome):
                self.github.pr()
                self.porta("success")
                self.github.check(HEAD, nome, "success", status="in_progress")
                self.assertIn("tempo", self.recusada(mesclar.esperar))
                self.github.rotulos[5] = ["fabrica:na-fila-esperando-checks"]
                self.recusada()

    def test_check_preso_e_lido_de_novo_e_vermelho_barra(self):
        self.github.check(HEAD, "Ensaio", "success", status="in_progress")
        original = self.dormir

        def fica_vermelho(segundos):
            original(segundos)
            self.github.checks[HEAD][-1].update(status="completed", conclusion="failure")

        with mock.patch.object(mesclar.time, "sleep", fica_vermelho):
            self.assertIn("vermelho", self.recusada(mesclar.esperar))

    def test_check_preso_sem_sucesso_nao_passa(self):
        for conclusao in ("failure", "cancelled", None):
            with self.subTest(conclusao=conclusao):
                self.github.check(HEAD, "Ensaio", conclusao, status="in_progress")
                self.recusada(mesclar.esperar)
                self.github.rotulos[5] = ["fabrica:na-fila-esperando-checks"]

    def test_vermelho_ou_ausente_nao_passa(self):
        for nome, conclusao, motivo in (
            ("Freios", "failure", "vermelho"),
            ("e2e", "cancelled", "máquina"),
            ("Registro da PR", "failure", "vermelho"),
            ("Freios", None, "tempo"),
            ("Freios", "skipped", "tempo"),
        ):
            with self.subTest(nome=nome, conclusao=conclusao):
                self.github.check(HEAD, nome, conclusao)
                self.github.resultado["500"], self.github.rotulos[5] = conclusao, ["fabrica:na-fila-esperando-checks"]
                self.assertIn(motivo, self.recusada(mesclar.esperar))
                self.github.checks[HEAD] = []
                self.github.pr()
        self.github.checks[HEAD] = [um for um in self.github.checks[HEAD] if um["name"] != "Freios"]
        self.assertIn("tempo", self.recusada(mesclar.esperar))

    def test_revisao_recusada_nao_e_defeito_do_codigo(self):
        self.github.check(HEAD, "liberar", "failure", details_url="https://g/actions/runs/700/job/1")
        self.rodar(mesclar.esperar)
        self.rodar()
        self.assertEqual([fluxo for fluxo, *_ in self.github.disparos], ["freios.yml"])
        self.assertNotIn("fabrica:corrigir", self.github.rotulos[5])

    def test_check_de_outro_app_nao_conta(self):
        self.github.checks[HEAD] = [um for um in self.github.checks[HEAD] if um["name"] != "Porta"]
        self.github.check(HEAD, "Porta", app={"id": 1})
        self.assertIn("tempo", self.recusada(mesclar.esperar))


class Sim(Base):
    def dizer(self, prs, **mais):
        sim.sim(self.ambiente(PRS=prs, QUEM="x", **mais))

    def negado(self, prs, **mais):
        with self.assertRaises(Recusa) as erro:
            self.dizer(prs, **mais)
        return str(erro.exception)

    def aprovadas(self):
        with open(self.saida, encoding="utf-8") as arquivo:
            return json.loads(arquivo.read().splitlines()[-1].partition("=")[2])

    def test_varias_de_uma_vez_e_cada_sim_e_de_um_commit(self):
        self.github.pr(6, "b" * 40)
        self.porta("failure", sim.ESPERA_O_SIM)
        self.porta("failure", sim.ESPERA_O_SIM, "b" * 40)
        self.dizer("5@aaaaaaaa, #6@bbbbbbbb")
        self.assertEqual(self.aprovadas(), [{"numero": "5", "head": HEAD}, {"numero": "6", "head": "b" * 40}])
        self.rodar()

    def test_commit_novo_derruba_o_sim(self):
        self.porta("failure", sim.ESPERA_O_SIM)
        self.dizer("5@aaaaaaaa")
        self.github.pr(5, NOVO)
        self.github.checks[NOVO] = [um for um in self.github.checks[NOVO] if um["name"] != "Porta"]
        self.assertIn("Porta", self.recusada(HEAD=NOVO))
        self.assertIn("o sim era para", self.negado("5@aaaaaaaa"))

    def test_uma_recusada_nao_derruba_a_outra(self):
        self.porta("failure", sim.ESPERA_O_SIM)
        self.github.pr(6, "b" * 40)
        self.porta("failure", "A revisão achou defeito", "b" * 40)
        self.assertIn("#6", self.negado("6@bbbbbbbb 5@aaaaaaaa"))
        self.assertEqual(self.aprovadas(), [{"numero": "5", "head": HEAD}])

    def test_fabrica_e_pr_nao_lida_ficam_verdes_sem_ir_para_a_fila(self):
        self.porta("failure", sim.MEXE_NA_FABRICA)
        self.dizer("5@aaaaaaaa")
        self.assertEqual(self.aprovadas(), [])
        self.assertTrue(check_da_porta.aberta(REPO, HEAD, porta.marca_do_corpo(CORPO)))

    def test_nao_vale(self):
        for prs, mais in (
            ("5", {}),
            ("", {}),
            ("5@aaa", {}),
            ("5@aaaaaaaa", {"QUEM": "outro"}),
            ("5@aaaaaaaa", {"GITHUB_RUN_ATTEMPT": "2"}),
        ):
            with self.subTest(prs=prs, mais=mais), self.assertRaises(Recusa):
                sim.sim(self.ambiente(PRS=prs, **{"QUEM": "x", **mais}))


class Tarefas(Base):
    def setUp(self):
        super().setUp()
        self.github.issues = {n: {"state": "open"} for n in (3, 7, 8)}
        self.github.rotulos |= {7: ["spec:3", "agent:in-review"], 8: ["spec:3"]}
        self.github.prs[5].update(liga=[7], merged=True)

    def estados(self):
        return {n: uma["state"] for n, uma in self.github.issues.items()}

    def test_fecha_a_tarefa_e_chama_a_proxima_sem_fechar_o_spec(self):
        tarefas.tarefas(self.ambiente())
        self.assertEqual(self.estados(), {3: "open", 7: "closed", 8: "open"})
        self.assertIn("u/5 entrou na main no commit m", self.github.comentarios[7][0])
        self.assertEqual(self.github.disparos, [("agent-implement-spec.yml", "m0", {"spec_issue": "3"})])
        self.assertEqual(self.github.rotulos[7], ["spec:3"])

    def test_a_ultima_filha_fecha_o_spec_e_refazer_nao_duplica(self):
        self.github.issues[8]["state"] = "closed"
        for _ in range(2):
            tarefas.tarefas(self.ambiente())
        self.github.issues[7]["state"] = "open"
        tarefas.tarefas(self.ambiente())
        self.assertEqual(self.estados(), {3: "closed", 7: "closed", 8: "closed"})
        self.assertEqual({n: len(self.github.comentarios[n]) for n in (3, 7)}, {3: 1, 7: 1})
        self.assertEqual(self.github.disparos, [])

    def test_spec_ligado_direto_espera_as_filhas(self):
        self.github.prs[5]["liga"] = [3]
        tarefas.tarefas(self.ambiente())
        self.assertEqual(self.estados()[3], "open")

    def test_sem_merge_na_main_nada_fecha(self):
        for muda in ({"merged": False}, {"base": {"ref": "outra"}}):
            with self.subTest(muda=muda), mock.patch.dict(self.github.prs[5], muda), self.assertRaises(Recusa):
                tarefas.tarefas(self.ambiente())
        self.assertEqual(self.estados(), {3: "open", 7: "open", 8: "open"})


if __name__ == "__main__":
    unittest.main()
