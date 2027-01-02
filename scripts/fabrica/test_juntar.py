import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import entrega
from scripts.fabrica import juntar
from scripts.fabrica.apoio_atualiza_pr import AtualizaLocal
from scripts.fabrica.entrega import Segredo, conferir_commits

FLUXO = Path(__file__).parents[2] / ".github/workflows/agent-implement.yml"
FALSA_CHAVE = "ghp_" + "a1B2c3D4e5" * 4


class RamoDoAgente(AtualizaLocal):
    def setUp(self):
        super().setUp()
        arvore.git("remote", "add", "origin", self.url)

    def agente(self, arquivo="compartilhado.txt", texto="do agente"):
        arvore.git("checkout", "-qb", "agente", self.raiz)
        return self.commit(arquivo, texto)

    def andar(self, arquivo="compartilhado.txt", texto="da main"):
        base = self.principal(arquivo, texto)
        arvore.git("checkout", "-q", "agente")
        return base

    def abrir(self):
        return juntar.abrir(self.raiz, "main")

    def resolver(self, texto="do agente\nda main"):
        return self.commit("compartilhado.txt", texto)

    def ponta(self):
        return arvore.git("rev-parse", "HEAD")

    def publicar(self, head):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            arvore.publicar_ramo((self.url, "agent/issue-1-2"), head, "main", "sintetica")
        return arvore.remoto(self.url, "agent/issue-1-2")


class JuncaoDoImplement(RamoDoAgente):
    def test_mesma_linha_resolvida_sobe_sem_conflito_e_com_as_duas_mudancas(self):
        self.agente()
        base = self.andar()
        plano = self.abrir()
        self.assertEqual(plano["arquivos"], ["compartilhado.txt"])
        self.resolver()
        self.assertIsNone(juntar.fechar(plano))
        enviado = self.publicar(self.ponta())
        self.assertEqual(arvore.git("show", f"{enviado}:compartilhado.txt"), "do agente\nda main")
        self.assertEqual(arvore.rodar("merge-base", "--is-ancestor", base, enviado).returncode, 0)
        self.assertEqual(arvore.juncao_automatica(enviado, base)[2], [])

    def test_main_que_anda_de_novo_e_juntada_no_envio(self):
        self.agente()
        self.andar()
        plano = self.abrir()
        self.resolver()
        juntar.fechar(plano)
        head = self.ponta()
        base = self.andar("outro.txt")
        enviado = self.publicar(head)
        self.assertEqual(arvore.git("show", "-s", "--format=%P", enviado).split(), [head, base])

    def test_junta_a_main_que_andou_depois_do_checkout(self):
        self.agente()
        base = self.andar()
        arvore.git("update-ref", "refs/remotes/origin/main", self.raiz)
        self.assertEqual(self.abrir()["principal"], base)

    def test_desiste_guardando_o_commit_do_agente(self):
        casos = {
            "a junção ficou sem commit": lambda: None,
            "ficaram marcadores de conflito": self.commitar_marcadores,
            "ficaram mudanças fora do commit": self.resolver_e_sujar,
            "o resultado não junta o trabalho com a principal": self.abandonar_a_juncao,
        }
        head = self.agente()
        self.andar()
        for motivo, tentativa in casos.items():
            with self.subTest(motivo=motivo):
                plano = self.abrir()
                tentativa()
                self.assertEqual(juntar.fechar(plano), motivo)
                self.assertEqual(arvore.git("rev-parse", "HEAD"), head)
                self.assertEqual(arvore.git("status", "--porcelain"), "")
                self.assertNotEqual(arvore.rodar("rev-parse", "--verify", "MERGE_HEAD").returncode, 0)

    def commitar_marcadores(self):
        arvore.git("add", "compartilhado.txt")
        arvore.git("commit", "-qm", "marcadores")

    def resolver_e_sujar(self):
        self.resolver()
        Path("solto.txt").write_text("resto\n", encoding="utf-8")

    def abandonar_a_juncao(self):
        arvore.git("merge", "--abort")

    def test_sem_conflito_nao_mexe_no_ramo(self):
        casos = {"main parada": None, "main em outro arquivo": "principal.txt"}
        head = self.agente()
        for nome, arquivo in casos.items():
            with self.subTest(caso=nome):
                if arquivo:
                    self.andar(arquivo)
                self.assertIsNone(self.abrir())
                self.assertEqual(arvore.git("rev-parse", "HEAD"), head)

    def test_sem_commit_ou_com_sobra_nao_junta(self):
        self.andar_sem_agente()
        arvore.git("checkout", "-qb", "agente", self.raiz)
        self.assertIsNone(self.abrir())
        self.commit("compartilhado.txt", "do agente")
        Path("solto.txt").write_text("resto\n", encoding="utf-8")
        self.assertIsNone(self.abrir())

    def andar_sem_agente(self):
        self.principal("compartilhado.txt", "da main")

    def test_conflito_dentro_de_github_nao_vai_para_o_modelo(self):
        head = self.agente(".github/x.yml")
        self.andar(".github/x.yml")
        self.assertIn(".github/x.yml", self.abrir()["motivo"])
        self.assertEqual(arvore.git("rev-parse", "HEAD"), head)

    def test_trava_do_git_cortado_no_prazo_nao_perde_o_commit(self):
        head = self.agente()
        self.andar()
        plano = self.abrir()
        Path(".git/index.lock").touch()
        with contextlib.suppress(arvore.Recusa):
            juntar.fechar(plano)
        self.assertEqual(arvore.git("status", "--porcelain"), "")
        self.assertEqual(self.ponta(), head)

    def test_resolucao_que_muda_fluxo_fechado_e_desfeita(self):
        head = self.agente()
        self.andar()
        plano = self.abrir()
        self.resolver()
        self.commit(".github/workflows/x.yml", "on: push")
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": ""}):
            self.assertIn(".github/workflows/x.yml, que a Fábrica não envia", juntar.fechar(plano) or "")
        self.assertEqual(self.ponta(), head)

    def test_segredo_que_ja_esta_na_main_nao_derruba_a_entrega(self):
        self.agente()
        self.andar("compartilhado.txt", FALSA_CHAVE)
        arvore.git("fetch", "-q", "origin")
        self.abrir()
        self.resolver(f"do agente\n{FALSA_CHAVE}")
        conferir_commits(self.raiz, "HEAD")

    def test_segredo_posto_na_resolucao_ainda_derruba_a_entrega(self):
        self.agente()
        self.andar()
        self.abrir()
        self.resolver(f"do agente\n{FALSA_CHAVE}")
        with self.assertRaises(Segredo):
            conferir_commits(self.raiz, "HEAD")


class LinhaDeComando(RamoDoAgente):
    def rodar(self, *args, entrada=""):
        ambiente = {"GITHUB_SHA": self.raiz, "BASE_REF": "main"}
        with (
            patch.dict(os.environ, ambiente),
            patch.object(sys, "stdin", io.StringIO(entrada)),
            contextlib.redirect_stdout(io.StringIO()) as saida,
        ):
            juntar.main(*args)
        return saida.getvalue()

    def test_abrir_e_fechar_conversam_por_json(self):
        self.agente()
        self.andar()
        plano = self.rodar("abrir")
        self.assertEqual(json.loads(plano)["arquivos"], ["compartilhado.txt"])
        self.resolver()
        self.assertIsNone(json.loads(self.rodar("fechar", entrada=plano)))

    def test_pedir_leva_o_endereco_da_pr(self):
        with patch.object(juntar, "pedir") as pedir:
            self.rodar("pede", "url")
        pedir.assert_called_once_with("url")

    def test_acao_desconhecida_e_recusada(self):
        for acao in ("a", "z"):
            with self.subTest(acao=acao), self.assertRaisesRegex(ValueError, f"^{acao}$"):
                self.rodar(acao)

    def programa(self, acao, entrada=""):
        ambiente = {"PYTHONPATH": str(Path(__file__).parents[2]), "GITHUB_SHA": self.raiz, "BASE_REF": "main"}
        return subprocess.run(
            [sys.executable, "-P", "-m", "scripts.fabrica.juntar", acao],
            input=entrada,
            env={**os.environ, **ambiente},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_o_programa_le_a_acao_dos_argumentos(self):
        self.assertIn("ValueError: outra", self.programa("outra").stderr)

    def test_o_programa_abre_e_fecha_a_juncao_como_o_implementador_chama(self):
        self.agente()
        self.andar()
        aberto = self.programa("abrir")
        self.assertEqual(aberto.returncode, 0, aberto.stderr)
        self.assertEqual(json.loads(aberto.stdout)["arquivos"], ["compartilhado.txt"])
        self.resolver()
        fechado = self.programa("fechar", aberto.stdout)
        self.assertEqual((fechado.returncode, fechado.stdout), (0, "null\n"), fechado.stderr)

    def test_marcador_que_ja_estava_na_main_e_saiu_nao_desfaz_a_juncao(self):
        self.agente()
        self.andar(texto="<<<<<<< velho")
        plano = self.abrir()
        self.resolver()
        self.assertIsNone(juntar.fechar(plano))


class PedidoDeAtualizacao(unittest.TestCase):
    def setUp(self):
        self.gh = self.enterContext(patch.object(juntar.estado, "gh", return_value=""))
        self.aviso = Path(self.enterContext(tempfile.TemporaryDirectory())) / "conflito.md"

    def test_escreve_o_motivo_e_pede_a_atualizacao(self):
        self.aviso.write_text("motivo\n", encoding="utf-8")
        juntar.pedir("url", self.aviso)
        chamadas = [c.args for c in self.gh.call_args_list]
        self.assertEqual(chamadas[-2], ("pr", "edit", "url", "--add-label", "agent:update-branch"))
        self.assertEqual(chamadas[-1], ("pr", "comment", "url", "--body-file", str(self.aviso)))

    def test_comentario_que_falha_nao_impede_o_pedido(self):
        self.aviso.write_text("motivo\n", encoding="utf-8")
        self.gh.side_effect = self.recusar_comentario
        with contextlib.redirect_stdout(io.StringIO()):
            juntar.pedir("url", self.aviso)
        self.assertIn(
            ("pr", "edit", "url", "--add-label", "agent:update-branch"), [c.args for c in self.gh.call_args_list]
        )

    def recusar_comentario(self, *args):
        if args[1] == "comment":
            raise subprocess.CalledProcessError(1, "gh")
        return ""

    def test_sem_aviso_nao_pede_nada(self):
        juntar.pedir("url", self.aviso)
        self.gh.assert_not_called()

    def test_falha_ao_pedir_nao_derruba_a_pr_aberta(self):
        self.aviso.write_text("motivo\n", encoding="utf-8")
        self.gh.side_effect = subprocess.CalledProcessError(1, "gh")
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            juntar.pedir("url", self.aviso)
        self.assertIn("::warning::", saida.getvalue())


class Entrega(RamoDoAgente):
    def test_o_aviso_vai_com_os_textos_da_entrega(self):
        self.agente()
        temporaria = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (temporaria / "conflito.md").write_text("motivo\n", encoding="utf-8")
        with patch.dict(os.environ, {"RUNNER_TEMP": str(temporaria)}), patch.object(entrega, "exigir_nada_escondido"):
            entrega.guardar(temporaria / "pacote", self.raiz)
        self.assertEqual((temporaria / "pacote/conflito.md").read_text(encoding="utf-8"), "motivo\n")

    def test_publicador_com_a_main_atual_aceita_o_que_ja_entrou_nela(self):
        self.agente()
        self.principal(".github/workflows/x.yml", "on: push")
        self.principal("velho.txt", FALSA_CHAVE)
        self.andar()
        plano = self.abrir()
        self.resolver()
        self.assertIsNone(juntar.fechar(plano))
        self.receber()

    def test_publicador_ainda_recusa_o_fluxo_mudado_na_resolucao(self):
        self.agente()
        self.andar()
        self.abrir()
        arvore.git("add", "compartilhado.txt")
        self.commit(".github/workflows/x.yml", "on: push")
        with self.assertRaisesRegex(entrega.Recusa, "x.yml"):
            self.receber()

    def receber(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": ""}), patch.object(entrega, "exigir_nada_escondido"):
            entrega.guardar(pasta / "pacote", self.raiz)
            entrega.receber(pasta / "pacote", self.raiz, pasta / "saida")
        self.assertIn(f"head={self.ponta()}\n", (pasta / "saida").read_text(encoding="utf-8"))


class Fluxo(unittest.TestCase):
    def test_o_prazo_mata_o_processo_da_resolucao(self):
        texto = (FLUXO.parents[2] / ".sandcastle/agent-workflows/implement/implement.ts").read_text(encoding="utf-8")
        resolucao = texto[texto.index("async function resolveConflict") : texto.index("async function joinMain")]
        self.assertIn("agent: stoppedAfter(time)", resolucao)
        self.assertIn("timeout -k 10s ${Math.floor(time / 1000)}s", texto)

    def test_publicador_le_a_main_atual_e_nao_a_do_disparo(self):
        texto = FLUXO.read_text(encoding="utf-8")
        publicar = texto[texto.index("\n  publish:\n") : texto.index("- name: Take the agent's work")]
        self.assertIn("ref: ${{ github.ref_name }}\n", publicar)

    def test_o_aviso_e_pedido_depois_de_abrir_a_pr(self):
        texto = FLUXO.read_text(encoding="utf-8")
        abrir = texto[texto.index("- name: Open the pull request") :]
        self.assertLess(abrir.index("gh pr create"), abrir.index('juntar pede "$url"'))


if __name__ == "__main__":
    unittest.main()
