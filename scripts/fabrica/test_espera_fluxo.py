import io
import shutil
import subprocess
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import crew
from scripts.fabrica import destravar, entrega, estado, na_hora, test_entrega
from scripts.fabrica import diagnostico as d

try:
    from scripts.fabrica import espera_fluxo
except ImportError:
    espera_fluxo = None

crew_sim = crew.module("crew_sim")
REPO = "dono/repo"
ROBO = "github-actions[bot]"
FLUXO = ".github/workflows/x.yml"
RECUSA = f"##[error]The agent changed {FLUXO}, which the factory does not push."


class GitHub:
    repositorio = REPO

    def __init__(self, base, fluxo="agent-implement.yml", da_pr=False):
        self.base, self.da_pr, self.head = base, da_pr, base
        self.marcas, self.comentarios, self.escritas = [estado.ATIVA], [], []
        self.execucao = dict(id=55, run_attempt=1, head_sha=base, head_branch="main")
        self.execucao |= dict(path=f".github/workflows/{fluxo}", display_title="Implementar issue #7")
        if da_pr:
            self.execucao["display_title"] = f"agent:implement #7 {base}"

    def todas(self, rota):
        return self.comentarios[:] if rota == "issues/7/comments" else []

    def pedir(self, metodo, rota, corpo=None):
        if metodo != "GET":
            return self.escrever(metodo, rota, corpo)
        item = dict(number=7, state="open", title="Título da issue", labels=[{"name": m} for m in self.marcas])
        if rota == "issues/7":
            return item | ({"pull_request": {}} if self.da_pr else {})
        if rota == "pulls/7" and self.da_pr:
            return item | dict(head=dict(sha=self.head, ref="ramo", repo=dict(full_name=REPO)))
        return {"actions/runs/55": self.execucao}[rota]

    def escrever(self, metodo, rota, corpo):
        self.escritas.append((metodo, rota, corpo))
        if rota.endswith("/comments"):
            login = ROBO if "fluxo-espera-sim" in corpo["body"] else "dono"
            self.comentarios.append(dict(corpo, user={"login": login}, author_association="OWNER"))
        elif rota.endswith("/labels"):
            self.marcas += corpo["labels"]
        elif metodo == "DELETE":
            self.marcas.remove(rota.split("/")[-1])


class Base(unittest.TestCase):
    git = test_entrega.Entrega.git
    commit = test_entrega.Entrega.commit

    def setUp(self):
        test_entrega.Entrega.setUp(self)
        self.remoto = str(self.raiz / "remoto.git")
        self.git("init", "-q", "--bare", "-b", "main", self.remoto)
        self.git("push", "-q", self.remoto, "main", "main:ramo")
        self.commit("a.txt", "dois\n")
        self.sha = self.commit(FLUXO, "on: push\n")
        Path(self.raiz / "pr-body.md").write_text("## Summary\n\nEntrega pronta.\n", encoding="utf-8")
        self.pacote = self.raiz / "artefato"
        entrega.guardar(self.pacote, self.base, self.raiz / "pr-body.md")
        self.git("clone", "-q", self.remoto, str(self.raiz / "fim"))
        self.chamadas, self.corpos, self.vencido = [], [], False
        self.enterContext(mock.patch.dict("os.environ", GITHUB_ACTIONS="", CREW_AGENT_NAME=""))
        if espera_fluxo:
            self.enterContext(mock.patch.object(espera_fluxo, "gh", self.gh))
            self.enterContext(mock.patch.object(espera_fluxo, "remoto", lambda repo: self.remoto))
        test_entrega.os.chdir(self.raiz / "fim")

    def gh(self, *args):
        self.chamadas.append(args)
        if args[:2] == ("run", "download"):
            if self.vencido:
                raise subprocess.CalledProcessError(1, "gh", stderr="no valid artifacts found")
            shutil.copytree(self.pacote, args[args.index("-D") + 1], dirs_exist_ok=True)
        if args[:2] == ("pr", "create"):
            self.corpos.append(Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8"))
            return "https://github.com/dono/repo/pull/9\n"
        return ""

    def falhar(self, api, modo="ligada", registro=RECUSA):
        ambiente = dict(FABRICA_DESTRAVA=modo, BOT_TOKEN="robo", GH_TOKEN="escrita")
        ambiente |= dict(GITHUB_RUN_ID="55", GITHUB_RUN_ATTEMPT="1")
        lida = d.Execucao("issues", "main", "failure", frozenset({"Check the agent's work"}), registro)
        parada = destravar.Parada(7, frozenset(), estado.ATIVA, api.head if api.da_pr else "", "")
        with (
            mock.patch.object(na_hora, "Cliente", lambda env: api),
            mock.patch.object(destravar, "ler_parada", lambda *a: parada),
            mock.patch.object(d, "ler", lambda *a, **k: lida),
            redirect_stdout(io.StringIO()),
        ):
            na_hora.main(7, ambiente)

    def esperando(self, **opcoes):
        api = GitHub(self.base, **opcoes)
        self.falhar(api)
        return api

    def no_remoto(self, ramo):
        return self.git("ls-remote", self.remoto, f"refs/heads/{ramo}").split("\t")[0]

    def sim(self, api, fala="pode publicar"):
        return crew_sim.registrar_sim(api, 7, fala)

    def recusa(self, api, trecho):
        antes = self.no_remoto("ramo"), self.no_remoto("agent/issue-7-55")
        with self.assertRaisesRegex(crew_sim.Recusa, trecho):
            self.sim(api)
        self.assertEqual(antes, (self.no_remoto("ramo"), self.no_remoto("agent/issue-7-55")))
        self.assertEqual([], self.corpos)


class Causa(unittest.TestCase):
    def test_recusa_de_fluxo_e_causa_conhecida_com_um_ou_mais_arquivos_e_a_frase_antiga(self):
        for nomes in (FLUXO, f"{FLUXO}, .github/actions/a/action.yml", ".github"):
            with self.subTest(nomes):
                log = f"##[error]The agent changed {nomes}, which the factory does not push."
                achado = d.diagnosticar(d.Execucao("issues", "main", "failure", frozenset(), log))
                self.assertEqual((d.DECISAO, "fluxo-recusado"), achado[:2])


class Pergunta(Base):
    def test_issue_recebe_pergunta_com_diff_so_dos_fluxos_e_nao_bloqueia(self):
        for modo in ("ligada", "desligada"):
            with self.subTest(modo):
                api = GitHub(self.base)
                self.falhar(api, modo)
                self.assertEqual([estado.PESSOA], api.marcas)
                (comentario,) = api.comentarios
                corpo = comentario["body"]
                self.assertTrue(corpo.startswith(f"<!-- fabrica:fluxo-espera-sim {self.sha} {self.base} 55 -->"))
                for trecho in (
                    f"`{self.sha}`",
                    "https://github.com/dono/repo/actions/runs/55",
                    'python3 scripts/crew.py sim dono/repo#7 "<fala do dono>"',
                    "+on: push",
                ):
                    self.assertIn(trecho, corpo)
                self.assertNotIn("+dois", corpo)
                self.assertEqual("", self.no_remoto("agent/issue-7-55"))

    def test_pr_recebe_a_mesma_pergunta(self):
        api = self.esperando(fluxo="agent-implement-pr.yml", da_pr=True)
        self.assertEqual([estado.PESSOA], api.marcas)
        self.assertIn("+on: push", api.comentarios[0]["body"])

    def test_mesmo_sha_nao_repete_o_comentario(self):
        api = self.esperando()
        api.marcas = [estado.ATIVA]
        self.falhar(api)
        self.assertEqual((1, [estado.PESSOA]), (len(api.comentarios), api.marcas))

    def test_outro_fluxo_segue_o_caminho_de_antes(self):
        api = GitHub(self.base, fluxo="agent-review.yml")
        with self.assertRaises(SystemExit):
            self.falhar(api, "desligada")
        self.assertEqual(([], [estado.ATIVA]), (api.comentarios, api.marcas))


class Publicacao(Base):
    def test_sim_publica_o_mesmo_commit_e_abre_a_pr(self):
        api = self.esperando()
        feito = self.sim(api)
        self.assertEqual(self.sha, self.no_remoto("agent/issue-7-55"))
        self.assertEqual((self.sha, "https://github.com/dono/repo/pull/9"), (feito["head"], feito["url"]))
        self.assertIn("Entrega pronta.", self.corpos[0])
        self.assertIn("Refs https://github.com/dono/repo/issues/7", self.corpos[0])
        self.assertEqual([], api.marcas)
        self.assertIn("> pode publicar", api.comentarios[-1]["body"])
        self.assertNotIn("Sim do dono", api.comentarios[-1]["body"])
        self.assertFalse([rota for _, rota, _ in api.escritas if "reviews" in rota])

    def test_sim_atualiza_o_ramo_da_pr_existente(self):
        api = self.esperando(fluxo="agent-implement-pr.yml", da_pr=True)
        self.sim(api)
        self.assertEqual(self.sha, self.no_remoto("ramo"))
        self.assertEqual(([], []), (api.marcas, self.corpos))

    def test_sha_diferente_do_comentario_e_recusado(self):
        api = self.esperando()
        corpo = api.comentarios[0]["body"]
        api.comentarios[0]["body"] = corpo.replace(self.sha, "c" * 40)
        self.recusa(api, "não é o do comentário")

    def test_artefato_vencido_e_recusado(self):
        api = self.esperando()
        self.vencido = True
        self.recusa(api, "venceu ou não existe")

    def test_ramo_da_pr_que_andou_e_recusado(self):
        api = self.esperando(fluxo="agent-implement-pr.yml", da_pr=True)
        api.head = "d" * 40
        self.recusa(api, "o ramo da PR andou")

    def test_actions_e_recusado(self):
        api = self.esperando()
        with mock.patch.dict("os.environ", GITHUB_ACTIONS="true"):
            self.recusa(api, "Actions")

    def test_execucao_de_outro_fluxo_ou_de_outra_issue_e_recusada(self):
        for campo, valor in (("path", ".github/workflows/outro.yml"), ("display_title", "Implementar issue #8")):
            with self.subTest(campo):
                api = GitHub(self.base)
                self.falhar(api)
                api.execucao[campo] = valor
                self.recusa(api, "não é a entrega")

    def test_etiqueta_sozinha_ou_marca_de_outro_autor_nunca_publica(self):
        api = self.esperando()
        api.comentarios[0]["user"] = {"login": "alguem"}
        self.assertIsNone(espera_fluxo.esperando(api, 7))
        api.comentarios = []
        self.assertIsNone(espera_fluxo.esperando(api, 7))

    def test_sem_a_etiqueta_ou_ja_publicada_nao_ha_o_que_publicar(self):
        api = self.esperando()
        self.sim(api)
        api.marcas = [estado.PESSOA]
        self.assertIsNone(espera_fluxo.esperando(api, 7))
        api = self.esperando()
        api.marcas = []
        self.assertIsNone(espera_fluxo.esperando(api, 7))

    def test_worker_e_chefe_de_frente_sao_recusados(self):
        for nome, sou in (("worker", crew_sim.crew.module("crew_chefes").SUPERIOR), ("", "frente")):
            with (
                self.subTest(sou),
                mock.patch.dict("os.environ", CREW_AGENT_NAME=nome),
                mock.patch.object(crew.module("crew_chefes"), "quem_sou", mock.Mock(return_value=sou)),
                self.assertRaisesRegex(crew.Fail, "só o superior"),
            ):
                crew_sim.comando(Namespace(pr="7", fala="sim"))


if __name__ == "__main__":
    unittest.main()
