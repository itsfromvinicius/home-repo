import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import atualiza_aviso, conserto, estado, historico_paradas, prova_do_revisor, ultima_revisao
from scripts.fabrica import registro_do_revisor as registro
from scripts.fabrica import test_registro_do_revisor as base
from scripts.fabrica import test_rigor as rigor_base
from scripts.fabrica.entrega import git
from scripts.freios.github_api import corpos_em_ordem

HEAD, OUTRO = base.HEAD, base.OUTRO
COMMITS = ["1" * 40, OUTRO]

INSTRUCAO = ".sandcastle/agent-workflows/review/prompt.md"
MARCA = "## Standards: PASS\n\n<!-- factory:reviewed {} -->"


class Sequencia1518(unittest.TestCase):
    gravar, processo = base.Registro.gravar, base.Registro.processo
    rodar, marca = base.Registro.rodar, base.Registro.marca

    def setUp(self):
        base.Registro.setUp(self)
        self.head = OUTRO
        self.marcadas = [HEAD]
        self.sem_prova = []
        self.parecer["fixed"] = [{"commit": commit[:9], "danger": 4} for commit in COMMITS]
        self.enterContext(mock.patch.object(registro, "commits_conferidos", return_value=COMMITS))
        self.enterContext(mock.patch.object(ultima_revisao, "sem_prova", side_effect=lambda *_: self.sem_prova))
        self.gh = self.enterContext(mock.patch.object(estado, "gh", return_value=""))

    def pedir(self, metodo, caminho, dados=None):
        if metodo == "GET" and caminho.split("?")[0] == "issues/12/comments":
            return [{"body": MARCA.format(sha), "author_association": "OWNER"} for sha in self.marcadas]
        lido = base.Registro.pedir(self, metodo, caminho, dados)
        return dict(lido, number=12) if metodo == "GET" and caminho == "pulls/12" else lido

    def com_achado(self):
        self.parecer.update(spec="CHANGES REQUESTED", findings=[base.ACHADO])
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")

    def test_1518_mescla_ja_na_primeira_com_o_sim_do_dono(self):
        self.parecer.update(requiresHuman="não", product="não", proofs=[{"command": "x", "result": "OK"}])
        self.assertEqual("prova=completa\n", self.marca(OUTRO))
        self.assertEqual([], self.bloqueios)
        (publicado,) = self.publicados
        self.assertIn(f"Veredito: CLEAN\nHead: {OUTRO}\n", publicado)
        for commit in COMMITS:
            self.assertIn(f"- Commit do revisor: {commit}", publicado)
        self.assertNotIn(ultima_revisao.PEDE_SEGUNDA, publicado)
        oficial = dict(rigor_base.oficial(), body=publicado.replace(OUTRO, rigor_base.HEAD))
        for revisoes, mescla in (([oficial], False), ([oficial, rigor_base.com_sim()], True)):
            with self.subTest(mescla=mescla):
                api = rigor_base.Protegida(INSTRUCAO)
                api.revisoes = revisoes
                api.execucoes["agent-review.yml"] = ["success", "success"]
                chamadas = rigor_base.Caminho.rodar(self.laco(), api)
                self.assertEqual(mescla, rigor_base.ARMA in chamadas)
                self.assertFalse(any("agent:blocked" in um or "agent:review" in um for um in chamadas))

    def laco(self):
        caso = rigor_base.Caminho()
        self.addCleanup(caso.doCleanups)
        caso.setUp()
        return caso

    def test_caso_serio_pede_a_segunda_e_para_nela(self):
        for nome, fixed, sem_prova in (
            ("perigo 5", [{"commit": commit, "danger": 5} for commit in COMMITS], []),
            ("sem teste", self.parecer["fixed"], [OUTRO]),
            ("sem dizer o perigo", self.parecer["fixed"][:1], []),
        ):
            with self.subTest(nome):
                self.marcadas, self.bloqueios, self.publicados = [HEAD], [], []
                self.parecer["fixed"], self.sem_prova = fixed, sem_prova
                self.assertIn("segunda e última revisão", self.rodar(left=OUTRO))
                self.assertEqual([], self.publicados)
                self.marcadas.append(OUTRO)
                self.bloqueios, self.sem_prova = [], []
                self.rodar(left=OUTRO)
                self.assertIn("Veredito: CLEAN", self.publicados[0])
                self.assertEqual([], self.bloqueios)

    def test_serio_com_achado_leva_o_motivo_ao_conserto_so_na_primeira(self):
        self.com_achado()
        self.sem_prova = [OUTRO]
        self.rodar(left=OUTRO)
        self.assertIn("sem teste que falhe", ultima_revisao.segunda_pedida(self.publicados[0]))
        self.assertEqual([], ultima_revisao.sem_teste_na_segunda(self.publicados[0]))
        self.publicados, self.sem_prova = [], []
        self.parecer["fixed"] = []
        self.marcadas.append(OUTRO)
        self.rodar(left=OUTRO)
        self.assertIsNone(ultima_revisao.segunda_pedida(self.publicados[0]))

    def test_codigo_sem_prova_na_segunda_para_com_o_motivo_e_sem_registro(self):
        self.marcadas.append(OUTRO)
        self.sem_prova = ["1" * 40]
        self.rodar(left=OUTRO)
        self.assertEqual([], self.publicados)
        ((rota, dados),) = self.bloqueios
        self.assertEqual("issues/12/comments", rota)
        self.assertIn("sem teste que falhe sem ele", dados["body"])
        self.assertIn("1" * 40, dados["body"])
        self.assertIn(mock.call("pr", "edit", "12", "--add-label", "agent:blocked"), self.gh.call_args_list)

    def test_achado_com_codigo_sem_prova_na_segunda_vai_ao_conserto_e_nao_libera(self):
        self.com_achado()
        self.marcadas.append(OUTRO)
        self.sem_prova = ["1" * 40]
        self.rodar(left=OUTRO)
        self.assertEqual([], self.bloqueios)
        (publicado,) = self.publicados
        self.assertIn(f"Veredito: FINDINGS\nHead: {OUTRO}\n", publicado)
        self.assertNotIn(ultima_revisao.PEDE_SEGUNDA, publicado)
        self.assertEqual("", self.consertar(publicado))
        ((_, dados),) = self.bloqueios
        self.assertIn("sem teste que falhe sem ele", dados["body"])
        self.assertIn("1" * 40, dados["body"])
        self.assertIn(mock.call("pr", "edit", "12", "--add-label", "agent:blocked"), self.gh.call_args_list)

    def test_achado_aberto_no_ultimo_conserto_tambem_bloqueia_pelo_codigo_sem_prova(self):
        self.com_achado()
        self.marcadas.append(OUTRO)
        self.sem_prova = ["1" * 40]
        self.rodar(left=OUTRO)
        self.assertEqual("", self.consertar(self.publicados[0], "- Achado 1: recusado"))
        aberto, parada = [dados["body"] for _, dados in self.bloqueios]
        self.assertIn("o achado 1 foi recusado", aberto)
        self.assertIn("1" * 40, parada)
        self.assertIn(mock.call("pr", "edit", "12", "--add-label", "agent:blocked"), self.gh.call_args_list)

    def consertar(self, publicado, resposta=f"- Achado 1: fechado | Commit: {'d' * 40} | Prova: rodei"):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ponta = "d" * 40
        (pasta / "resposta.md").write_text(resposta, encoding="utf-8")
        oficial = dict(rigor_base.oficial(), body=publicado, commit_id=OUTRO)
        dados = {"head": ponta, "registros": corpos_em_ordem([oficial]), "arquivos": ["scripts/x.py"]}
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": OUTRO, "LEFT_SHA": ponta, "GITHUB_RUN_ID": "9"}
        ambiente |= {"GITHUB_OUTPUT": str(pasta / "saida"), "RUN_URL": "https://example.org/run/9"}
        cliente = mock.Mock()
        cliente.pedir.side_effect = self.pedir_no_conserto
        with (
            mock.patch.object(conserto, "ENTREGA", pasta / "resposta.md"),
            mock.patch.object(conserto, "commits_do_conserto", return_value=[ponta]),
            mock.patch.object(conserto, "ler_pr", return_value=dados),
            mock.patch.object(conserto, "Cliente", return_value=cliente),
            mock.patch.object(registro, "Cliente", return_value=cliente),
            mock.patch.object(conserto.subprocess, "run") as publicar,
        ):
            publicar.return_value.stdout = "Publicado; o GitHub roda o check\n"
            conserto.decidir(ambiente)
        saida = pasta / "saida"
        return saida.read_text(encoding="utf-8") if saida.exists() else ""

    def pedir_no_conserto(self, metodo, caminho, dados=None):
        if metodo == "POST":
            self.bloqueios.append((caminho, dados))
        return {"number": 12, "labels": []}


class Prova(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(pasta)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "t")
        git("config", "user.email", "t@example.org")
        git("config", "core.hooksPath", "/dev/null")
        self.inicial = self.commit({"scripts/conta.py": "def dobrar(n):\n    return n\n"})

    def commit(self, arquivos):
        for nome, texto in arquivos.items():
            Path(nome).parent.mkdir(parents=True, exist_ok=True)
            Path(nome).write_text(texto, encoding="utf-8")
        git("add", *arquivos)
        git("commit", "-qm", "x")
        return git("rev-parse", "HEAD").strip()

    def caso(self, esperado):
        return (
            "import unittest\n\nfrom scripts.conta import dobrar\n\n\nclass Conta(unittest.TestCase):\n"
            f"    def test_dobro(self):\n        self.assertEqual({esperado}, dobrar(3))\n"
        )

    def faltam(self, ponta):
        arquivo = Path(ultima_revisao.NOME).resolve()
        with mock.patch.object(ultima_revisao, "ARQUIVO", arquivo):
            prova_do_revisor.anotar(self.inicial)
        self.assertEqual(ponta, json.loads(arquivo.read_text())["ponta"])
        return ultima_revisao.sem_prova(arquivo.parent, self.inicial, ponta)

    def test_codigo_com_teste_que_falha_sem_ele_segue(self):
        conta = "def dobrar(n):\n    return n * 2\n"
        ponta = self.commit({"scripts/conta.py": conta, "scripts/test_conta.py": self.caso(6)})
        self.assertEqual([], self.faltam(ponta))

    @unittest.skipUnless(shutil.which("node"), "precisa do node")
    def test_conserto_de_tela_com_teste_que_a_suite_roda_segue(self):
        teste = (
            'const assert = require("node:assert/strict");\nconst { test } = require("node:test");\n'
            'test("dobro", () => assert.equal(require("./conta.js")(3), 6));\n'
        )
        suite = 'import subprocess\n\nsubprocess.run(["node", "--test", "conta.test.cjs"])\n'
        self.inicial = self.commit({"scripts/conta.js": "module.exports = (n) => n;\n", "scripts/test_tela.py": suite})
        ponta = self.commit({"scripts/conta.js": "module.exports = (n) => n * 2;\n", "scripts/conta.test.cjs": teste})
        self.assertEqual([], self.faltam(ponta))
        sem = self.commit({"scripts/conta.js": "module.exports = (n) => 2 * n;\n"})
        self.assertEqual([sem], self.faltam(sem))

    def test_codigo_sem_teste_ou_com_teste_que_ja_passava_nao_segue(self):
        sem = self.commit({"scripts/conta.py": "def dobrar(n):\n    return n * 2\n"})
        self.assertEqual([sem], self.faltam(sem))
        frouxo = self.commit(
            {"scripts/conta.py": "def dobrar(n):\n    return 2 * n\n", "scripts/test_conta.py": self.caso(6)}
        )
        self.assertEqual([sem, frouxo], self.faltam(frouxo))

    def test_conserto_so_de_texto_ou_de_teste_segue_com_os_checks(self):
        self.commit({"AGENTS.md": "instrução\n"})
        ponta = self.commit({"scripts/test_conta.py": self.caso(3)})
        self.assertEqual([], self.faltam(ponta))

    def test_nota_ausente_ou_de_outra_ponta_nao_prova(self):
        ponta = self.commit({"scripts/conta.py": "def dobrar(n):\n    return n * 2\n"})
        self.assertEqual([ponta], ultima_revisao.sem_prova(Path.cwd(), self.inicial, ponta))
        Path(ultima_revisao.NOME).write_text(json.dumps({"ponta": self.inicial, "provados": [ponta]}))
        self.assertEqual([ponta], ultima_revisao.sem_prova(Path.cwd(), self.inicial, ponta))


class SegundaNoConserto(unittest.TestCase):
    def test_so_conta_duas_revisoes_publicadas(self):
        self.assertFalse(ultima_revisao.foi_a_segunda([MARCA.format(HEAD), "outro"]))
        self.assertTrue(ultima_revisao.foi_a_segunda([MARCA.format(HEAD), MARCA.format(OUTRO)]))


class BloqueioDepoisDaAtualizacao(unittest.TestCase):
    def setUp(self):
        self.comentarios = []

    def gh(self, *args):
        if args[:2] == ("pr", "comment"):
            self.comentarios.append({"body": args[-1], "author_association": "OWNER"})
        return ""

    def parar(self, motivo, *etiquetas):
        pr = {"number": 7, "labels": [{"name": nome} for nome in etiquetas]}
        estado.na_pr(self.gh, pr, estado.BLOQUEIO, motivo=motivo)

    def atualizar(self, *etiquetas):
        estado.reservar_conflito(self.gh, {"number": 7, "labels": [{"name": nome} for nome in etiquetas]})
        return atualiza_aviso.bloqueio_a_devolver(self.comentarios)

    def test_bloqueio_a_espera_de_pessoa_volta(self):
        self.parar("a revisão pede o chief")
        self.assertEqual("a revisão pede o chief", self.atualizar(estado.BLOQUEIO))

    def test_bloqueio_da_propria_atualizacao_nao_volta_e_o_anterior_volta(self):
        self.parar(atualiza_aviso.FALHA.motivo)
        self.assertIsNone(self.atualizar(estado.BLOQUEIO))
        self.comentarios = []
        self.parar("a revisão pede o chief")
        self.atualizar(estado.BLOQUEIO)
        self.parar(atualiza_aviso.FALHA.motivo, estado.ATIVA)
        self.assertEqual("a revisão pede o chief", self.atualizar(estado.BLOQUEIO))

    def test_so_a_liberacao_que_tirou_o_bloqueio_conta(self):
        self.parar("a revisão pede o chief")
        for motivo in (historico_paradas.LIBERA_O_CONFLITO, f"{historico_paradas.TIROU_O_BLOQUEIO} de novo"):
            with self.subTest(motivo):
                liberou = historico_paradas.da_fabrica("Liberação", motivo)
                avisos = [*self.comentarios, {"body": liberou, "author_association": "OWNER"}]
                self.assertIsNone(atualiza_aviso.bloqueio_a_devolver(avisos))

    def test_sem_bloqueio_agora_ou_liberado_por_alguem_nada_volta(self):
        self.parar("a revisão pede o chief")
        self.assertIsNone(self.atualizar())
        self.atualizar(estado.BLOQUEIO)
        liberou = historico_paradas.da_fabrica("Liberação", "o chief liberou")
        self.comentarios.append({"body": liberou, "author_association": "OWNER"})
        self.assertIsNone(self.atualizar())


if __name__ == "__main__":
    unittest.main()
