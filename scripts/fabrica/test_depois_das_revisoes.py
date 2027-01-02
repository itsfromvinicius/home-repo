import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import conserto, depois_das_revisoes, entrada, passo, prova_pedida
from scripts.fabrica.test_passo import ACHADO, HEAD, REPO, SEM_PROVA, VELHO, GitHub, registro
from scripts.freios import registrar_na_pr
from scripts.freios.github_api import corpos_em_ordem, so_texto_depois

ROBO = {"name": "agent-factory[bot]", "email": "48294278+itsfromvinicius@users.noreply.github.com"}
PESSOA = {"name": "vinicius", "email": "pessoa@example.org"}
ARMA = ("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)
TESTE = "scripts.fabrica.test_x.X.test_y"
PONTA = "c" * 40


class DuasGastas(GitHub):
    def __init__(self, *nomes, quem=PESSOA):
        super().__init__()
        self.quem, self.nomes = quem, nomes
        self.arquivos = [{"filename": nome} for nome in nomes]
        self.pr["body"] = SEM_PROVA
        self.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        self.execucoes = {"agent-review.yml": ["success"] * 2, "agent-implement-pr.yml": []}
        self.comentarios = []
        self.consertado = None

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST" and caminho == "pulls/12/reviews":
            quando = "2027-01-02T00:00:00Z"
            return self.revisoes.append(dict(corpo, author_association="OWNER", submitted_at=quando))
        if metodo in ("POST", "PATCH") and "comments" in caminho:
            return self.comentarios.append(corpo["body"])
        if caminho.startswith("actions/workflows/"):
            self.revisado = VELHO if "agent-review" in caminho else self.consertado
        if caminho.startswith("compare/"):
            ponta = caminho.rsplit("...", 1)[1]
            commits = self.commits_da_pr(ponta)
            resposta = {"status": "ahead", "total_commits": len(commits), "commits": commits}
            return dict(resposta, files=self.linhas_da_pr(ponta))
        if caminho == f"commits/{HEAD}":
            return {"files": [{"filename": nome} for nome in self.nomes]}
        return super().pedir(metodo, caminho, corpo)

    def linhas_da_pr(self, ponta):
        return [] if ponta == VELHO else [{"filename": nome, "patch": "+novo"} for nome in self.nomes]

    def commits_da_pr(self, ponta):
        if ponta == VELHO:
            return []
        commit = {"author": self.quem, "committer": self.quem, "message": "ajuste"}
        return [{"sha": HEAD, "parents": [{"sha": VELHO}], "commit": commit}]

    def todas(self, caminho):
        if caminho == "issues/12/comments":
            return []
        return super().todas(caminho)


class Caso(unittest.TestCase):
    def preparar(self, api):
        self.api = api
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))
        rodar = subprocess.run

        def registrador(comando, **opcoes):
            if "scripts.freios.registrar_na_pr" not in comando:
                return rodar(comando, **opcoes)
            args = registrar_na_pr.ler_argumentos(comando[3:])
            dito = io.StringIO()
            with contextlib.redirect_stdout(dito):
                registrar_na_pr.executar(api, args, Path(args.nota).read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(comando, 0, dito.getvalue())

        self.enterContext(patch.object(depois_das_revisoes.subprocess, "run", registrador))
        self.enterContext(patch.dict(os.environ, {"GITHUB_RUN_ID": "7", "GH_TOKEN": "x"}))

    def rodar(self):
        self.gh.reset_mock()
        with contextlib.redirect_stdout(io.StringIO()):
            passo.automatico(self.api, 12, "agent-review.yml", HEAD)
        return [chamada.args for chamada in self.gh.call_args_list]

    def etiquetas(self, chamadas):
        return [um[um.index("--add-label") + 1] for um in chamadas if "--add-label" in um]


class TextoOuTeste(Caso):
    def test_commit_de_pessoa_so_de_texto_ou_teste_segue_com_os_checks_verdes(self):
        for nome in ("docs/x.md", "scripts/fabrica/test_x.py"):
            with self.subTest(nome):
                self.preparar(DuasGastas(nome))
                chamadas = self.rodar()
                self.assertIn(ARMA, chamadas)
                self.assertEqual([], self.etiquetas(chamadas))
                texto = self.api.revisoes[-1]["body"]
                self.assertIn(f"Commit revisado: {VELHO}. Entrou depois: {HEAD[:8]} ajuste", texto)
                self.assertIn(nome, texto)
                self.assertIn("Sem terceira revisão", texto)

    def test_check_vermelho_segura_o_commit_de_texto(self):
        self.preparar(DuasGastas("docs/x.md"))
        self.api.checks[0]["conclusion"] = "failure"
        self.assertNotIn(ARMA, self.rodar())

    def test_a_prova_do_commit_revisado_vale_para_o_commit_de_texto(self):
        self.preparar(DuasGastas("docs/x.md"))
        self.rodar()
        registros = corpos_em_ordem(self.api.revisoes)
        self.assertEqual(VELHO, so_texto_depois(registros, HEAD))
        self.assertIsNone(so_texto_depois(registros, VELHO))

    def test_texto_nao_libera_achado_de_codigo_que_a_revisao_deixou(self):
        self.preparar(DuasGastas("docs/x.md"))
        self.api.revisoes = [dict(registro(VELHO, achado=ACHADO), commit_id=VELHO)]
        chamadas = self.rodar()
        self.assertNotIn(ARMA, chamadas)
        self.assertEqual([], self.etiquetas(chamadas))
        self.assertIn("deixou achado para consertar", self.api.comentarios[-1])

    def test_texto_que_mexe_no_arquivo_do_achado_segue(self):
        self.preparar(DuasGastas("docs/x.md"))
        do_texto = ACHADO.replace("scripts/x.py", "docs/x.md")
        self.api.revisoes = [dict(registro(VELHO, achado=do_texto), commit_id=VELHO)]
        self.assertIn(ARMA, self.rodar())


class Codigo(Caso):
    def test_codigo_sem_prova_vai_ao_implementador_e_nunca_a_mescla(self):
        self.preparar(DuasGastas("scripts/x.py"))
        chamadas = self.rodar()
        self.assertEqual(["agent:implement"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)
        self.assertEqual(1, len(self.api.revisoes))

    def test_texto_junto_de_codigo_continua_sendo_codigo(self):
        self.preparar(DuasGastas("docs/x.md", "scripts/x.py"))
        chamadas = self.rodar()
        self.assertEqual(["agent:implement"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)

    def test_codigo_renomeado_para_texto_continua_sendo_codigo(self):
        self.preparar(DuasGastas("docs/x.md"))
        renomeado = {"filename": "docs/x.md", "previous_filename": "scripts/x.py", "sha": "1"}
        with patch.object(self.api, "linhas_da_pr", lambda ponta: [] if ponta == VELHO else [renomeado]):
            chamadas = self.rodar()
        self.assertEqual(["agent:implement"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)

    def test_tentativas_gastas_param_pela_prova_e_sem_mescla(self):
        self.preparar(DuasGastas("scripts/x.py"))
        self.api.execucoes["agent-implement-pr.yml"] = ["success"] * 2
        self.api.consertado = HEAD
        chamadas = self.rodar()
        self.assertNotIn(ARMA, chamadas)
        self.assertIn("a prova deste commit não saiu", " ".join(map(str, chamadas)))
        self.assertNotIn("agent:review", self.etiquetas(chamadas))

    def test_consertos_de_antes_do_commit_da_pessoa_nao_gastam_o_limite(self):
        self.preparar(DuasGastas("scripts/x.py"))
        self.api.execucoes["agent-implement-pr.yml"] = ["success"] * 2
        self.api.consertado = VELHO
        self.assertEqual(["agent:implement"], self.etiquetas(self.rodar()))

    def test_commit_da_propria_fabrica_sem_aprovacao_so_comenta(self):
        self.preparar(DuasGastas("scripts/x.py", quem=ROBO))
        chamadas = self.rodar()
        self.assertEqual([], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)
        self.assertIn("não há terceira", self.api.comentarios[-1])


class Conferencia(Caso):
    def decidir(self, api, antes, depois):
        self.preparar(api)
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (pasta / "resposta.md").write_text(f"- Prova: Teste: {TESTE}\n", encoding="utf-8")
        self.enterContext(patch.object(conserto, "ENTREGA", pasta / "resposta.md"))
        self.enterContext(patch.object(conserto, "commits_do_conserto", return_value=[HEAD]))
        self.enterContext(patch.object(conserto, "Cliente", return_value=api))
        self.enterContext(patch.object(conserto.reserva_pr, "main"))
        medidos = {"fechos": [], "provas": {TESTE: {"antes": antes, "depois": depois, "saida": "x"}}}
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": HEAD, "GITHUB_RUN_ID": "88"}
        ambiente |= {"GITHUB_OUTPUT": str(pasta / "saida"), "MEDIDOS": json.dumps(medidos)}
        ambiente |= {"GITHUB_REPOSITORY": REPO, "GH_TOKEN": "x"}
        with contextlib.redirect_stdout(io.StringIO()):
            conserto.decidir(ambiente)
        return pasta / "saida"

    def test_teste_que_prova_o_commit_registra_o_que_entrou_sem_revisao(self):
        saida = self.decidir(DuasGastas("scripts/x.py"), "asserção", "passou")
        self.assertEqual(f"liberado={HEAD}\n", saida.read_text(encoding="utf-8"))
        texto = self.api.revisoes[-1]["body"]
        self.assertIn(f"Commit revisado: {VELHO}", texto)
        self.assertIn(f"{TESTE} | sem a mudança: asserção | com a mudança: passou", texto)
        self.assertIn(ARMA, self.rodar())

    def test_teste_que_passa_sem_o_commit_nao_libera(self):
        saida = self.decidir(DuasGastas("scripts/x.py"), "passou", "passou")
        self.assertFalse(saida.exists())
        texto = self.api.revisoes[-1]["body"]
        self.assertTrue(texto.startswith(f"<!-- fabrica:pedido-de-prova origem={HEAD} -->"))
        self.assertNotIn(ARMA, self.rodar())

    def test_trava_da_fabrica_pede_o_sim_dizendo_o_que_mudou(self):
        self.decidir(DuasGastas("scripts/freios/graves.py"), "asserção", "passou")
        self.assertIn("O que muda: ", self.api.comentarios[-1])
        self.assertIn("scripts/freios/graves.py", self.api.comentarios[-1])
        self.assertIn("Exige pessoa: sim", self.api.revisoes[-1]["body"])
        with patch.object(prova_pedida, "ler_prova", return_value=None):
            chamadas = self.rodar()
        self.assertNotIn(ARMA, chamadas)
        self.assertNotIn("agent:blocked", self.etiquetas(chamadas))

    def test_instrucao_dos_robos_chama_o_dono_com_o_que_o_commit_mudou(self):
        self.preparar(DuasGastas("AGENTS.md"))
        chamadas = self.rodar()
        self.assertNotIn(ARMA, chamadas)
        self.assertEqual(["needs-a-human"], self.etiquetas(chamadas))
        self.assertIn(f"O que muda: {HEAD[:8]} ajuste; mexeu em AGENTS.md. Pergunte ao dono", self.api.comentarios[-1])

    def test_o_implementador_nao_publica_codigo_ao_provar_o_commit_da_pessoa(self):
        api = DuasGastas("scripts/x.py")
        self.preparar(api)
        self.enterContext(patch.object(conserto, "Cliente", return_value=api))
        self.enterContext(patch.object(conserto, "mexidos_no_conserto", return_value=["scripts/x.py"]))
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": PONTA}
        self.assertTrue(conserto.recusar_fora_do_teste(ambiente))
        self.assertIn("só aceita arquivo de teste", api.revisoes[-1]["body"])

    def test_com_check_vermelho_o_implementador_pode_consertar_o_codigo(self):
        api = DuasGastas("scripts/x.py")
        api.checks[0]["conclusion"] = "failure"
        self.preparar(api)
        self.enterContext(patch.object(conserto, "Cliente", return_value=api))
        self.enterContext(patch.object(conserto, "mexidos_no_conserto", return_value=["scripts/x.py"]))
        self.assertEqual("", prova_pedida.pedido_ao_implementador(api, "12", HEAD))
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": PONTA}
        self.assertFalse(conserto.recusar_fora_do_teste(ambiente))
        self.assertEqual(1, len(api.revisoes))

    def test_pedido_ao_implementador_diz_o_commit_revisado(self):
        self.preparar(DuasGastas("scripts/x.py"))
        texto = prova_pedida.pedido_ao_implementador(self.api, "12", HEAD)
        self.assertIn("## Proof request", texto)
        self.assertIn(f"git diff {VELHO}...HEAD", texto)
        self.assertIn("git commit --allow-empty", texto)
        self.assertNotIn("Review record", texto)
        self.api.revisoes = [dict(registro(VELHO, achado=ACHADO), commit_id=VELHO)]
        self.assertIn("Review record", prova_pedida.pedido_ao_implementador(self.api, "12", HEAD))


class Base(unittest.TestCase):
    def test_a_base_da_prova_e_o_commit_revisado_com_a_principal(self):
        anterior = os.getcwd()
        os.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(os.chdir, anterior)

        def git(*args):
            return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()

        def commit(nome):
            Path(nome).write_text(nome, encoding="utf-8")
            git("add", nome)
            git("-c", "user.name=a", "-c", "user.email=a@b.c", "commit", "-qm", nome)
            return git("rev-parse", "HEAD")

        git("init", "-q", "-b", "main")
        commit("a")
        git("switch", "-qc", "ramo")
        revisado = commit("revisado")
        git("switch", "-q", "main")
        git("update-ref", "refs/remotes/origin/main", commit("da-principal"))
        git("switch", "-q", "ramo")
        git("-c", "user.name=a", "-c", "user.email=a@b.c", "merge", "-q", "--no-edit", "main")
        base = conserto.com_a_principal(revisado, commit("da-pessoa"))
        self.assertEqual(["a", "da-principal", "revisado"], git("ls-tree", "--name-only", base).split())

    def test_commit_revisado_que_saiu_do_ramo_e_buscado_antes_de_medir(self):
        revisado, pedidos = "a" * 40, []

        def git(*args):
            pedidos.append(args)
            return {"merge-base": "b" * 40, "merge-tree": "c" * 40}.get(args[0], "")

        with patch.object(conserto, "git", git):
            conserto.com_a_principal(revisado, "d" * 40)
        self.assertIn(("fetch", "--quiet", "--no-tags", "origin", revisado), pedidos)
