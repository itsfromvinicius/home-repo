import os
import unittest
from unittest import mock

from scripts.freios import prova_da_fabrica as prova
from scripts.freios.github_api import SEM_PERMISSAO, ErroDoGitHub, ler_prova
from scripts.freios.registro_da_pr import Pr, falta_da_prova_grave, falta_da_prova_no_head

HEAD, OUTRO = "b" * 40, "a" * 40
GRAVE = "scripts/freios/graves.py"


def registro(head=HEAD, revisor="agent-review (execução 77)"):
    return f"Registro de revisão independente\n\nVeredito: CLEAN\nHead: {head}\nAutor: a\nRevisor: {revisor}\n"


class Prova(unittest.TestCase):
    def setUp(self):
        self.erro = None
        self.lidas = []
        self.dados = {"arquivos": [GRAVE], "registros": [registro()], "head": HEAD}
        self.execucao = {
            "path": prova.FLUXO,
            "event": "pull_request",
            "head_sha": HEAD,
            "pull_requests": [{"number": 12, "base": {"ref": "main"}}],
        }
        self.passos = [{"name": "Factory proof: complete", "conclusion": "success"}]
        self.job = {"name": "publish", "conclusion": "success"}

    def pedir(self, _metodo, rota):
        self.lidas.append(rota)
        if self.erro:
            raise self.erro
        if rota == "actions/runs/77":
            return self.execucao
        self.assertEqual("actions/runs/77/jobs?per_page=100", rota)
        return {"jobs": [{"name": "review"}, dict(self.job, steps=self.passos)]}

    def ler(self):
        return ler_prova(self, "12", self.dados)

    def test_aceita_a_execucao_disparada_na_principal_para_esta_ponta(self):
        original = self.execucao
        disparada = {
            "path": prova.FLUXO,
            "event": "workflow_dispatch",
            "head_branch": "main",
            "head_sha": OUTRO,
            "display_title": f"agent:review #12 {HEAD}",
        }
        for troca, esperada in (
            ({}, "completa"),
            ({"head_branch": "pi/teste"}, None),
            ({"event": "schedule"}, None),
            ({"display_title": f"agent:review #13 {HEAD}"}, None),
        ):
            self.execucao = {**disparada, **troca}
            with self.subTest(troca=troca):
                self.assertEqual(esperada, self.ler())
        self.execucao = original

    def test_revisao_da_fabrica_no_head_vale_como_prova(self):
        self.assertEqual(prova.COMPLETA, self.ler())
        self.passos[0]["name"] = "Factory proof: after merge"
        self.assertEqual(prova.DEPOIS, self.ler())

    def test_execucao_que_nao_e_a_revisao_deste_head_nao_vale(self):
        trocas = {
            "path": ".github/workflows/outro.yml",
            "event": "workflow_dispatch",
            "head_sha": OUTRO,
            "pull_requests": [{"number": 13, "base": {"ref": "main"}}],
        }
        certa = self.execucao
        for campo, valor in trocas.items():
            with self.subTest(campo):
                self.execucao = dict(certa, **{campo: valor})
                self.assertIsNone(self.ler())
        self.execucao = dict(certa, event="issues")
        self.assertIsNone(self.ler())
        self.execucao = dict(certa, head_sha="f" * 40)
        self.assertIsNone(self.ler())
        for base in ("outra", "a"):
            self.execucao = dict(certa, pull_requests=[{"number": 12, "base": {"ref": base}}])
            self.assertIsNone(self.ler())

    def test_verde_sem_a_marca_do_fluxo_nao_vale(self):
        depois = {"name": "Factory proof: after merge", "conclusion": "success"}
        for passos in (
            [],
            *([dict(self.passos[0], conclusion=dito)] for dito in ("skipped", "timed_out")),
            [*self.passos, depois],
        ):
            with self.subTest(passos=passos):
                self.passos = passos
                self.assertIsNone(self.ler())

    def test_marca_so_vale_no_job_que_publica_e_ja_terminou(self):
        for troca in (
            {"name": "review"},
            {"name": "finish"},
            {"conclusion": None},
            {"conclusion": "failure"},
            {"conclusion": "timed_out"},
        ):
            with self.subTest(troca):
                self.job = {"name": "publish", "conclusion": "success"} | troca
                self.assertIsNone(self.ler())

    def test_registro_de_outro_head_ou_de_outro_revisor_nem_consulta(self):
        for texto in (registro(OUTRO), registro(revisor="Ana (execução 77)"), f"Head: {HEAD}\nRevisor: agent-review"):
            with self.subTest(texto):
                self.dados["registros"] = [texto]
                self.assertIsNone(self.ler())
        self.assertEqual([], self.lidas)
        self.assertEqual((None, False), prova.execucao_citada(self.dados["registros"], HEAD))

    def conserto(self, head=HEAD, **troca):
        self.dados["registros"] = [registro(revisor="conserto conferido (execução 77)")]
        self.execucao = dict(self.execucao, path=prova.CONSERTO, head_sha=OUTRO)
        self.job = {"name": f"Factory fix {head}", "conclusion": "success"} | troca
        return self.ler()

    def test_conserto_selado_pela_fabrica_vale_como_prova(self):
        self.assertEqual(prova.COMPLETA, self.conserto())

    def test_conserto_sem_selo_deste_head_nao_vale(self):
        self.assertIsNone(self.conserto(OUTRO))
        self.assertIsNone(self.conserto(conclusion=None))
        self.assertIsNone(self.conserto(name="publish"))

    def test_revisor_e_fluxo_trocados_nao_valem(self):
        self.conserto()
        self.execucao["path"] = prova.FLUXO
        self.assertIsNone(self.ler())
        self.execucao["path"] = prova.CONSERTO
        self.dados["registros"] = [registro()]
        self.assertIsNone(self.ler())

    def test_vale_o_registro_mais_recente_da_fabrica(self):
        antigo = registro(revisor="agent-review (execução 76)")
        self.dados["registros"] = [antigo, registro(), registro(revisor="chief")]
        self.assertEqual(prova.COMPLETA, self.ler())

    def test_registro_mais_novo_de_outro_head_nao_esconde_o_deste(self):
        for outro in (OUTRO, "f" * 40):
            self.dados["registros"] = [registro(), registro(outro)]
            self.assertEqual(prova.COMPLETA, self.ler())
            self.dados["registros"] = [registro(outro)]
            self.assertIsNone(self.ler())

    def test_caso_comum_nao_usa_a_marca(self):
        self.dados["arquivos"] = ["docs/x.md"]
        self.assertIsNone(self.ler())
        self.assertEqual([], self.lidas)

    def test_pr_que_muda_fluxo_aceita_so_a_revisao_disparada_na_principal(self):
        disparada = dict(self.execucao, event="workflow_dispatch", head_branch="main", head_sha=OUTRO)
        disparada["display_title"] = f"agent:review #12 {HEAD}"
        for nome in (".github/workflows/Agent-review.yml", ".github/actions/x/action.yml"):
            self.dados["arquivos"] = [GRAVE, nome]
            for execucao, esperada in (
                (disparada, prova.COMPLETA),
                (self.execucao, None),
                (dict(self.execucao, head_branch="main"), None),
                (dict(disparada, head_branch="pi/teste"), None),
            ):
                with self.subTest(nome=nome, execucao=execucao):
                    self.execucao, original = execucao, self.execucao
                    self.assertEqual(esperada, self.ler())
                    self.execucao = original

    def test_conserto_em_pr_que_muda_fluxo_vale_so_se_rodou_da_principal(self):
        self.dados["arquivos"] = [".github/workflows/x.yml"]
        self.assertIsNone(self.conserto())
        self.execucao.update(event="workflow_dispatch", head_branch="main")
        self.execucao["display_title"] = f"agent:implement #12 {HEAD}"
        self.assertEqual(prova.COMPLETA, self.ler())
        self.execucao["head_branch"] = "pi/teste"
        self.assertIsNone(self.ler())

    def test_juncao_vale_so_se_rodou_da_principal_mude_ou_nao_o_fluxo(self):
        self.dados["registros"] = [registro(revisor="junção da Fábrica (execução 77)")]
        certa = {"path": prova.JUNCAO, "event": "workflow_dispatch", "head_branch": "main"}
        self.passos = [{"name": f"Factory merge #12 {HEAD} completa", "conclusion": "success"}]
        for nome in (".github/workflows/x.yml", GRAVE):
            self.dados["arquivos"] = [nome]
            for troca, esperada in (
                ({}, prova.COMPLETA),
                ({"head_branch": "pi/teste"}, None),
                ({"event": "pull_request"}, None),
            ):
                with self.subTest(nome=nome, troca=troca):
                    self.execucao = {**certa, **troca}
                    self.assertEqual(esperada, self.ler())

    def test_segunda_revisao_com_conserto_dela_prova_a_ponta_que_ela_publicou(self):
        self.dados["registros"] = [registro() + f"- Commit do revisor: {HEAD}\n"]
        self.execucao["head_sha"] = OUTRO
        robo = {"email": prova.EMAIL_DA_FABRICA}
        alheio = {"email": "pessoa@example.org"}
        boa = {"status": "ahead", "total_commits": 1, "commits": [{"commit": {"author": robo, "committer": robo}}]}
        trocas = (
            ({}, "completa"),
            ({"status": "diverged"}, None),
            ({"total_commits": 2}, None),
            ({"commits": [{"commit": {"author": alheio, "committer": robo}}]}, None),
            ({"commits": [{"commit": {"author": robo, "committer": alheio}}]}, None),
        )
        original = self.pedir
        for troca, esperada in trocas:
            comparacao = f"compare/{OUTRO}...{HEAD}"
            self.pedir = lambda metodo, rota, t=troca, c=comparacao: (
                {**boa, **t} if rota == c else original(metodo, rota)
            )
            with self.subTest(troca=troca):
                self.assertEqual(esperada, self.ler())

    def test_execucao_apagada_ou_sem_permissao_volta_ao_corpo_e_queda_nao_passa_calada(self):
        for texto in ("o GitHub respondeu 404 a x", f"o GitHub respondeu 403 a x{SEM_PERMISSAO}"):
            with self.subTest(texto):
                self.erro = ErroDoGitHub(texto)
                self.assertIsNone(self.ler())
        self.erro = ErroDoGitHub("o GitHub respondeu 502 a x")
        self.assertRaises(ErroDoGitHub, self.ler)


class CasoDaPr1556(unittest.TestCase):
    head = "f235860f7addc643b2982fcbe5126c2d43321f10"
    revisado = "47d3a9563471d41239cb863ba53bbaf3b1dff1d5"

    def pedir(self, _metodo, rota):
        if rota == "actions/runs/53121893507":
            return {
                "path": prova.FLUXO,
                "event": "workflow_dispatch",
                "head_branch": "main",
                "display_title": f"agent:review #1556 {self.revisado}",
            }
        if rota == f"compare/{self.revisado}...{self.head}":
            robo = {"email": prova.EMAIL_DA_FABRICA}
            commit = {"commit": {"author": robo, "committer": robo}}
            return {"status": "ahead", "total_commits": 4, "commits": [commit] * 4}
        self.assertEqual("actions/runs/53121893507/jobs?per_page=100", rota)
        passo = {"name": "Factory proof: after merge", "conclusion": "success"}
        return {"jobs": [{"name": "publish", "conclusion": "success", "steps": [passo]}]}

    def test_prova_da_revisao_vale_na_pr_que_muda_workflow(self):
        texto = registro(self.head, "agent-review (execução 53121893507)")
        dados = {
            "arquivos": [".github/workflows/agent-tickets.yml", "scripts/fabrica/divisao.py"],
            "registros": [f"{texto}- Commit do revisor: {self.head}\n"],
            "head": self.head,
        }
        self.assertEqual(prova.DEPOIS, ler_prova(self, "1556", dados))


class NoRepoDeTrabalho(unittest.TestCase):
    def test_a_execucao_vem_da_fabrica_e_os_commits_do_repo_de_trabalho(self):
        caso = CasoDaPr1556()
        pedidos = []

        def cliente(nome):
            falso = mock.Mock(repositorio=nome)
            falso.pedir.side_effect = lambda metodo, rota: pedidos.append((nome, rota)) or caso.pedir(metodo, rota)
            return falso

        trabalho = cliente("dono/trabalho")
        trabalho.em.side_effect = cliente
        texto = registro(caso.head, "agent-review (execução 53121893507)")
        dados = {
            "arquivos": [".github/workflows/agent-tickets.yml", "scripts/fabrica/divisao.py"],
            "registros": [f"{texto}- Commit do revisor: {caso.head}\n"],
            "head": caso.head,
        }
        with mock.patch.dict(os.environ, FABRICA_REPO="dono/fabrica"):
            self.assertEqual(prova.DEPOIS, ler_prova(trabalho, "1556", dados))
        donos = [(nome, rota.split("/")[0]) for nome, rota in pedidos]
        self.assertEqual(
            [("dono/fabrica", "actions"), ("dono/trabalho", "compare"), ("dono/fabrica", "actions")], donos
        )

    def test_a_juncao_se_prova_so_com_a_execucao_da_fabrica(self):
        passo = {"name": f"Factory merge #12 {HEAD} completa", "conclusion": "success"}
        execucao = {"path": prova.JUNCAO, "event": "workflow_dispatch", "head_branch": "main"}
        fabrica, trabalho = mock.Mock(), mock.Mock(repositorio="dono/trabalho")
        fabrica.pedir.side_effect = [execucao, {"jobs": [{"name": "publish", "steps": [passo]}]}]
        trabalho.em.return_value = fabrica
        dados = {"arquivos": [GRAVE], "registros": [registro(revisor="junção da Fábrica (execução 77)")], "head": HEAD}
        with mock.patch.dict(os.environ, FABRICA_REPO="dono/fabrica"):
            self.assertEqual(prova.COMPLETA, prova.ler(trabalho, "12", dados))
        trabalho.pedir.assert_not_called()


class NaTrava(unittest.TestCase):
    def test_marca_dispensa_o_corpo_e_o_depois_ainda_pede_o_sim(self):
        self.assertIn("Prova real", falta_da_prova_no_head(Pr("", HEAD)))
        self.assertIsNone(falta_da_prova_no_head(Pr("", HEAD, prova=prova.COMPLETA)))
        self.assertIsNone(falta_da_prova_grave(Pr("", HEAD, prova=prova.COMPLETA)))
        self.assertIn("Sim do dono", falta_da_prova_grave(Pr("", HEAD, prova=prova.DEPOIS)))


if __name__ == "__main__":
    unittest.main()
