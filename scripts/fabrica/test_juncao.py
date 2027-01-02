import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import atualiza_git
from scripts.fabrica import test_rigor as base
from scripts.fabrica.test_passo import HEAD, VELHO
from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.freios.github_api import corpos_em_ordem, ler_prova

PRINCIPAL = "c" * 40
OUTRO = "d" * 40
GRAVE = "scripts/fabrica/passo.py"
FLUXO = ".github/workflows/agent-update-branch.yml"
ROBO = {"email": IDENTIDADE["GIT_AUTHOR_EMAIL"]}
PESSOA = {"email": "pessoa@example.org"}


class Juntada(base.Protegida):
    def __init__(self, arquivo=base.COMUM, pais=(VELHO, PRINCIPAL), quem=ROBO):
        super().__init__(arquivo)
        self.revisoes = [base.oficial(2, head=VELHO)]
        self.execucoes["agent-review.yml"] = ["success", "success"]
        self.junta = {"parents": [{"sha": sha} for sha in pais], "commit": {"author": quem, "committer": quem}}
        self.passos = []
        self.pr["body"] = self.pr["body"].replace(f"Head: {HEAD}", f"Head: {VELHO}")

    def pedir(self, metodo, caminho, corpo=None):
        if caminho == f"commits/{HEAD}":
            return self.junta
        if caminho == "actions/runs/55":
            return {"path": FLUXO, "event": "workflow_dispatch", "head_branch": "main"}
        if caminho == "actions/runs/55/jobs?per_page=100":
            return {"jobs": [{"name": "publish", "conclusion": None, "steps": self.passos}]}
        if metodo == "POST" and caminho == "pulls/12/reviews":
            quando = "2027-01-01T01:00:00Z"
            return self.revisoes.append(dict(corpo, author_association="OWNER", submitted_at=quando))
        return super().pedir(metodo, caminho, corpo)


class Depois(unittest.TestCase):
    def setUp(self):
        self.laco = base.Caminho()
        self.addCleanup(self.laco.doCleanups)
        self.laco.setUp()

    def publicar(self, api, comando):
        ditos = dict(zip(comando[5::2], comando[6::2]))
        campos = ("head", "autor", "revisor", "risco", "muda-produto", "exige-pessoa")
        head, autor, revisor, risco, produto, pessoa = (ditos[f"--{campo}"] for campo in campos)
        porta = f"Door: {ditos['--porta']}\nBlast Radius: {ditos['--alcance']}\n" if "--porta" in ditos else ""
        corpo = (
            f"Registro de revisão independente\n\nVeredito: CLEAN\nHead: {head}\nAutor: {autor}\n"
            f"Revisor: {revisor}\nRisco: {risco}\nMuda o produto: {produto}\n{porta}"
            f"Exige pessoa: {pessoa}\nAchados: 0\n"
        )
        api.pedir("POST", "pulls/12/reviews", {"body": corpo, "commit_id": head})
        return subprocess.CompletedProcess(comando, 0, "Publicado; ")

    def juntar(self, api, novos=(), prova="", perdidos=()):
        if not importlib.util.find_spec("scripts.fabrica.juncao"):
            return None
        from scripts.fabrica import juncao

        with tempfile.TemporaryDirectory() as pasta:
            saida = Path(pasta) / "saida"
            saida.touch()
            ambiente = {"PR_NUMBER": "12", "HEAD_SHA": VELHO, "BASE_SHA": PRINCIPAL, "NOVO": HEAD}
            ambiente |= {"GITHUB_RUN_ID": "55", "GITHUB_OUTPUT": str(saida), "PROVA": prova}
            rodar = subprocess.run

            def falso(comando, **opcoes):
                if "revisao" in comando:
                    return self.publicar(api, comando)
                return rodar(comando, **opcoes)

            self.comparados = mock.Mock(return_value=list(novos))
            self.dono = mock.Mock(return_value="")
            trocas = mock.patch.multiple(juncao, Cliente=mock.Mock(return_value=api), sleep=mock.DEFAULT)
            comparar = mock.patch.object(juncao, "codigo_novo", self.comparados)
            perdeu = mock.Mock(return_value=list(perdidos))
            with (
                mock.patch.object(juncao, "mudanca_perdida", perdeu, create=True),
                mock.patch.object(juncao.estado, "gh", self.dono),
                trocas,
                comparar,
                mock.patch.object(juncao.subprocess, "run", falso),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                juncao.registrar(ambiente)
            selo = saida.read_text(encoding="utf-8").strip().removeprefix("selo=")
        if selo:
            api.passos.append({"name": f"Factory merge #12 {selo}", "conclusion": "success"})
        return selo

    def test_conflito_resolvido_depois_de_duas_revisoes_nao_para_so_pelo_teto(self):
        api = Juntada()
        self.juntar(api)
        chamadas = self.laco.rodar(api)
        self.assertNotIn("teto de rodadas", "\n".join(item["body"] for item in api.comentarios))
        self.assertEqual([base.ARMA], chamadas)

    def test_push_de_fora_da_fabrica_nao_herda_a_aprovacao(self):
        casos = (
            {"quem": PESSOA},
            {"pais": (VELHO,)},
            {"pais": (OUTRO, PRINCIPAL)},
            {"pais": (VELHO, OUTRO)},
        )
        for caso in casos:
            with self.subTest(caso=caso):
                api = Juntada(**caso)
                self.assertEqual("", self.juntar(api))
                self.assertEqual(1, len(api.revisoes))
                self.laco.rodar(api)
                self.assertNotIn(base.ARMA, [chamada.args for chamada in self.laco.gh.call_args_list])

    def test_codigo_novo_sem_prova_com_uma_revisao_segue_para_a_revisao(self):
        api = Juntada()
        self.assertEqual("", self.juntar(api, ["scripts/usa.py"]))
        self.assertEqual(1, len(api.revisoes))
        self.comparados.assert_called_once_with(VELHO, PRINCIPAL, HEAD)
        self.dono.assert_not_called()

    def test_codigo_novo_sem_prova_com_duas_revisoes_pergunta_ao_dono(self):
        api = Juntada()
        api.revisoes = [base.oficial(1, head=OUTRO), base.oficial(2, head=VELHO)]
        self.assertEqual("", self.juntar(api, ["scripts/usa.py"]))
        self.assertEqual(2, len(api.revisoes))
        ditos = str(self.dono.call_args_list)
        self.assertIn("needs-a-human", ditos)
        self.assertIn("Recomendo", ditos)

    def test_pergunta_da_juncao_diz_a_decisao_nova_em_uma_linha(self):
        api = Juntada()
        api.revisoes = [base.oficial(1, head=OUTRO), base.oficial(2, head=VELHO)]
        self.juntar(api, ["scripts/usa.py"])
        linhas = self.dono.call_args_list[-1].args[-1].split("\n")
        decisoes = [linha for linha in linhas if linha.startswith("Decisão nova: ")]
        self.assertEqual(1, len(decisoes))
        self.assertRegex(decisoes[0], "mesclar.*conferir")

    def test_registro_de_juncao_anterior_nao_conta_como_revisao(self):
        api = Juntada()
        herdado = base.oficial(2, head=VELHO)
        herdado["body"] = herdado["body"].replace("agent-review (execução 2)", "junção da Fábrica (execução 54)")
        self.assertIn("junção da Fábrica", herdado["body"])
        api.revisoes = [base.oficial(1, head=OUTRO), herdado]
        self.assertEqual("", self.juntar(api, ["scripts/usa.py"]))
        self.dono.assert_not_called()

    def test_codigo_novo_provado_mantem_a_aprovacao(self):
        api = Juntada()
        self.assertTrue(self.juntar(api, ["scripts/usa.py"], "provada").startswith(HEAD))
        self.dono.assert_not_called()

    def test_mudanca_perdida_na_juncao_nao_herda_a_aprovacao_nem_com_prova(self):
        for prova in ("", "dispensada", "provada"):
            with self.subTest(prova=prova):
                api = Juntada()
                self.assertEqual("", self.juntar(api, prova=prova, perdidos=["scripts/usa.py"]))
                self.assertEqual(1, len(api.revisoes))

    def test_outro_commit_em_cima_da_juncao_nao_herda(self):
        api = Juntada()
        api.pr["head"]["sha"] = OUTRO
        self.assertEqual("", self.juntar(api))
        self.assertEqual(1, len(api.revisoes))

    def test_commit_anterior_sem_clean_nao_gera_aprovacao(self):
        for revisoes in ([], [base.oficial(2, head=VELHO, achado=base.ACHADO)]):
            with self.subTest(revisoes=len(revisoes)):
                api = Juntada()
                api.revisoes = list(revisoes)
                self.assertEqual("", self.juntar(api))
                self.assertEqual(revisoes, api.revisoes)

    def test_arquivo_da_fabrica_nao_herda_clean_de_quem_nao_e_independente(self):
        api = Juntada(base.DA_FABRICA)
        dados = api.revisoes[0]
        api.revisoes = [dict(dados, body=dados["body"].replace("agent-review (execução 2)", "chief"))]
        self.assertEqual("", self.juntar(api))

    def test_trava_continua_pedindo_o_sim_e_o_registro_herda_a_exigencia(self):
        api = Juntada(GRAVE)
        api.revisoes = [base.oficial(2, head=VELHO, pessoa="sim")]
        self.assertEqual(f"{HEAD} completa", self.juntar(api))
        registro = corpos_em_ordem(api.revisoes)[-1]
        self.assertIn("Exige pessoa: sim", registro)
        self.assertIn(f"Revisor: {'junção da Fábrica'} (execução 55)", registro)
        chamadas = self.laco.rodar(api)
        self.assertNotIn(base.ARMA, chamadas)
        self.assertIn("needs-a-human", self.laco.etiquetas(chamadas))

    def test_door_e_blast_radius_do_parecer_passam_para_a_juncao(self):
        api = Juntada(GRAVE)
        parecer = base.oficial(2, head=VELHO)
        corpo = parecer["body"].replace("Exige pessoa:", "Door: two-way\nBlast Radius: grande\nExige pessoa:")
        api.revisoes = [dict(parecer, body=corpo)]
        self.juntar(api)
        registro = corpos_em_ordem(api.revisoes)[-1]
        self.assertIn(f"Head: {HEAD}", registro)
        self.assertIn("Door: two-way\nBlast Radius: grande\n", registro)

    def test_origem_propria_prova_o_commit_novo(self):
        api = Juntada(GRAVE)
        self.juntar(api)
        dados = {"arquivos": [GRAVE], "registros": corpos_em_ordem(api.revisoes), "head": HEAD}
        self.assertEqual("completa", ler_prova(api, "12", dados))
        self.assertIsNone(ler_prova(api, "13", dados))
        api.passos[0]["conclusion"] = None
        self.assertIsNone(ler_prova(api, "12", dados))

    def test_sem_prova_no_commit_anterior_o_novo_segue_sem_prova(self):
        api = Juntada(GRAVE)
        api.pr["body"] = base.GitHub().pr["body"].partition("## Prova real")[0]
        self.assertEqual(f"{HEAD} nenhuma", self.juntar(api))
        dados = {"arquivos": [GRAVE], "registros": corpos_em_ordem(api.revisoes), "head": HEAD}
        self.assertIsNone(ler_prova(api, "12", dados))


class NoGit(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        atualiza_git.git("init", "-q", "-b", "main")
        self.commit("a.py", "x = 0\n")
        atualiza_git.git("checkout", "-qb", "pr")
        self.antes = self.commit("a.py", "x = 1\n")
        atualiza_git.git("checkout", "-q", "main")
        self.principal = self.commit("a.py", "y = 0\n")
        atualiza_git.git("checkout", "-q", "--detach", self.antes)
        atualiza_git.rodar("merge", "--no-commit", self.principal)

    def commit(self, nome, texto):
        Path(nome).write_text(texto, encoding="utf-8")
        atualiza_git.git("add", nome)
        atualiza_git.git("commit", "-qm", "muda", env={**os.environ, **IDENTIDADE})
        return atualiza_git.git("rev-parse", "HEAD")

    def aprovada(self, texto):
        from scripts.fabrica import juncao

        novo = self.commit("a.py", texto)
        dados = {"head": novo, "registros": [], "autor": "robo"}
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": self.antes, "BASE_SHA": self.principal, "NOVO": novo}
        ambiente |= {"GITHUB_OUTPUT": "saida", "PROVA": "sem"}
        with (
            mock.patch.multiple(juncao, Cliente=mock.DEFAULT, estava_aprovado=mock.DEFAULT, so_a_juncao=mock.DEFAULT),
            mock.patch.object(juncao, "ler_publicada", return_value=dados),
            mock.patch.object(juncao, "prova_herdada", return_value="completa"),
            mock.patch.object(juncao, "publicar") as publicar,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            juncao.registrar(ambiente)
        return publicar.called

    def test_codigo_que_ninguem_leu_dentro_do_conflito_nao_herda_a_aprovacao(self):
        self.assertFalse(self.aprovada("x = 1\ny = 0\napagar_tudo()\n"))

    def test_conflito_que_so_reune_os_dois_lados_herda_a_aprovacao(self):
        self.assertTrue(self.aprovada("y = 0\nx = 1\n"))


class Fluxo(unittest.TestCase):
    def test_atualizador_registra_a_juncao_antes_de_pedir_revisao(self):
        raiz = Path(__file__).resolve().parents[2]
        texto = (raiz / ".github/workflows/agent-update-branch.yml").read_text(encoding="utf-8")
        publicador = texto.split("\n  publish:\n")[1]
        antes = publicador.split("      - name: Request review of the new head")[0]
        self.assertIn("python3 -m scripts.fabrica.juncao", antes)
        self.assertIn('name: "Factory merge #${{ inputs.pr }} ${{ steps.juncao.outputs.selo }}"', antes)


if __name__ == "__main__":
    unittest.main()
