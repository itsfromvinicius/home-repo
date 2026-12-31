import json
import os
import sys
from unittest import mock

from scripts.test_crew import HERE
from scripts.test_crew_uma_revisao import Base


class SegundaNaFabrica(Base):
    def setUp(self):
        super().setUp()
        remoto = "https://github.com/dono/home-repo.git"
        with open(os.environ["CREW_REPOS"], "w") as f:
            json.dump(
                {"Test": dict(path=self.repo, remote=remoto, short="t", branch="pi/{task}", default_branch="main")}, f
            )
        self.arquivos = "scripts/fabrica/passo.py\n"
        falso = self.gh
        self.mod.chamar_gh = lambda args: self.arquivos if any(a.endswith("/files") for a in args) else falso(args)

    def registrar(self, *revisores):
        self.gh.reviews[("dono/home-repo", 5)] = [
            "Registro de revisão independente\n\nVeredito: CLEAN\nRevisor: %s" % nome for nome in revisores
        ]

    def test_pr_da_fabrica_aceita_a_segunda_e_recusa_a_terceira(self):
        self.revisar("rev-1", 5)
        self.assertTrue(self.revisar("rev-2", 5)["ok"])
        with self.assertRaises(self.crew.Fail):
            self.revisar("rev-3", 5)

    def test_primeira_so_no_github_conta(self):
        self.registrar("agent-review (execução 1)")
        self.assertTrue(self.revisar("rev-2", 5)["ok"])
        with self.assertRaises(self.crew.Fail):
            self.revisar("rev-3", 5)

    def test_duas_no_github_recusam(self):
        self.registrar("um", "outro")
        with self.assertRaises(self.crew.Fail):
            self.revisar("rev-3", 5)

    def test_quem_nao_e_independente_nao_conta(self):
        for extra in (
            "chief",
            "worker chief",
            "agent-implement-pr (execução 9)",
            "t-job",
            "outro\nSim do dono: autorizo",
        ):
            with self.subTest(extra):
                self.registrar("um", extra)
                self.gh.reviews[("dono/home-repo", 5)][1] += "\nAutor: t-job"
                self.assertEqual(["um"], self.mod.revisoes_no_github("dono/home-repo", 5))

    def test_achado_conserto_e_outro_revisor_depois_ninguem(self):
        self.revisar("rev-1", 5)
        self.registrar("rev-1")
        self.assertTrue(self.revisar("rev-2", 5)["ok"])
        self.registrar("rev-1", "rev-2")
        with self.assertRaises(self.crew.Fail):
            self.revisar("rev-3", 5)

    def test_outra_pasta_continua_com_uma(self):
        self.arquivos = "docs/x.md\n"
        self.revisar("rev-1", 5)
        with self.assertRaises(self.crew.Fail):
            self.revisar("rev-2", 5)


class QuemPodeSerOSegundo(Base):
    CHAVE = "home-repo#5"

    def setUp(self):
        super().setUp()
        self.mod.toca_a_fabrica = lambda _: True
        self.alvo = self.mod.Alvo("dono/home-repo", 5, self.CHAVE)

    def pedir(self, entrada, revisores=(), da_fila=False):
        self.mod.revisoes_no_github = lambda *_: list(revisores)
        return self.mod.conferir_uma(self.alvo, entrada, self.mod.Quem("b", None, da_fila))

    def test_quem_passa(self):
        casos = (
            ("ninguém revisou", {}, [], False, False),
            ("autorizado pelo dono reabre", {"worker": "b", "autorizadas": [{"worker": "b"}]}, [], True, False),
            ("segundo reaberto pela fila", {"worker": "b", "segunda": "b"}, ["x", "y"], True, True),
            ("primeiro reaberto pela fila", {"worker": "b"}, [], True, False),
            ("fila com outro antes no livro", {"worker": "a"}, [], True, True),
            ("fila com outro depois no livro", {"worker": "c"}, [], True, True),
            ("uma no GitHub", {}, ["x"], False, True),
        )
        for nome, entrada, revisores, da_fila, segundo in casos:
            with self.subTest(nome):
                self.assertIs(segundo, self.pedir(entrada, revisores, da_fila))

    def test_quem_nao_passa(self):
        casos = (
            ("mesmo nome fora da fila", {"worker": "b"}, ["x", "y"]),
            ("já houve troca no livro", {"antes": [{"worker": "a"}]}, ["x"]),
            ("o segundo já foi reservado", {"segunda": "a"}, ["x"]),
            ("troca no livro com outro worker", {"worker": "a", "antes": [{"worker": "z"}]}, []),
        )
        for nome, entrada, revisores in casos:
            with self.subTest(nome), self.assertRaises(self.crew.Fail):
                self.pedir(entrada, revisores)

    def test_recusa_diz_quem_ja_revisou(self):
        with self.assertRaises(self.crew.Fail) as recusa:
            self.pedir({}, ["x", "y"])
        self.assertIn("(revisor x, y)", recusa.exception.error)


class OQueTocaAFabrica(Base):
    def toca(self, slug):
        self.mod.chamar_gh = lambda _: "scripts/fabrica/passo.py\n"
        return self.mod.toca_a_fabrica(self.mod.Alvo(slug, 5, "x#5"))

    def test_so_o_home_repo_tem_fabrica(self):
        for repo, tem in (("home-repo", True), ("Home-Repo", True), ("aaa", False), ("zzz", False)):
            with self.subTest(repo):
                self.assertIs(tem, self.toca("dono/" + repo))

    def test_a_raiz_entra_no_caminho_de_importacao(self):
        raiz = os.path.dirname(HERE)
        sem_raiz = [pasta for pasta in sys.path if pasta != raiz]
        with mock.patch.object(sys, "path", sem_raiz):
            self.toca("dono/home-repo")
            self.assertIn(raiz, sys.path)
