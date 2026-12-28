import io
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.contexto import Entrada
from scripts.freios.git import (
    caminhos_do_commit,
    commits_entre,
    entradas_do_indice,
    git,
    leitor_do_indice,
    montar_contexto,
    raiz_do_repositorio,
    ref_existe,
)


class TesteDoGit(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)

    def test_entradas_do_indice_trazem_modo_e_caminho_com_acento(self):
        self.repo.adicionar("pasta/ação.md", "oi\n")
        self.repo.adicionar_link("atalho", "pasta")
        entradas = {e.caminho: e.modo for e in entradas_do_indice(self.repo.raiz)}
        self.assertEqual(entradas, {"pasta/ação.md": "100644", "atalho": "120000"})

    def test_caminhos_do_commit_so_os_preparados(self):
        self.repo.adicionar("a.md", "a\n")
        self.repo.commitar("um")
        self.repo.adicionar("b.md", "b\n")
        self.repo.escrever("c.md", "c\n")
        self.repo.escrever("a.md", "mudou\n")
        self.assertEqual(caminhos_do_commit(self.repo.raiz), {"b.md"})

    def test_raiz_do_repositorio_a_partir_de_uma_subpasta(self):
        self.repo.adicionar("pasta/a.md", "a\n")
        self.assertEqual(raiz_do_repositorio(self.repo.raiz / "pasta").resolve(), self.repo.raiz.resolve())

    def test_ref_existe(self):
        self.repo.adicionar("a.md", "a\n")
        self.repo.commitar("um")
        self.assertTrue(ref_existe(self.repo.raiz, "HEAD"))
        self.assertFalse(ref_existe(self.repo.raiz, "origin/main"))

    def test_commits_entre_traz_autor_committer_assunto_e_mensagem(self):
        self.repo.adicionar("a.md", "a\n")
        self.repo.commitar("base")
        self.repo.git("branch", "base")
        self.repo.adicionar("b.md", "b\n")
        self.repo.commitar("assunto\n\ncorpo da mensagem", email="outra@example.com")
        [commit] = commits_entre(self.repo.raiz, "base", "HEAD")
        self.assertEqual(commit.autor, "outra@example.com")
        self.assertEqual(commit.committer, "dono@example.com")
        self.assertEqual(commit.assunto, "assunto")
        self.assertIn("corpo da mensagem", commit.mensagem)

    def test_no_modo_commit_le_o_conteudo_preparado_e_nao_o_do_disco(self):
        self.repo.adicionar("a.md", "preparado\n")
        self.repo.escrever("a.md", "depois do add\n")
        ctx = montar_contexto(self.repo.raiz, "commit", "origin/main")
        self.assertEqual(ctx.texto(ctx.arquivos["a.md"]), "preparado\n")

    def test_no_modo_tudo_le_o_indice_e_nao_o_disco(self):
        self.repo.adicionar("a.md", "no indice" + chr(10))
        self.repo.escrever("a.md", "so no disco" + chr(10))
        ctx = montar_contexto(self.repo.raiz, "tudo", "origin/main")
        self.assertEqual(ctx.texto(ctx.arquivos["a.md"]), "no indice" + chr(10))

    def test_no_modo_tudo_arquivo_nao_rastreado_fica_de_fora(self):
        self.repo.adicionar("a.md", "a" + chr(10))
        self.repo.escrever("rascunho.py", "# nota" + chr(10))
        ctx = montar_contexto(self.repo.raiz, "tudo", "origin/main")
        self.assertEqual(sorted(ctx.arquivos), ["a.md"])
        self.assertEqual([e.caminho for e in ctx.alvos], ["a.md"])

    def test_no_modo_commit_os_alvos_sao_so_os_preparados_e_o_universo_e_todo_o_indice(self):
        self.repo.adicionar("a.md", "a\n")
        self.repo.commitar("um")
        self.repo.adicionar("b.md", "b\n")
        ctx = montar_contexto(self.repo.raiz, "commit", "origin/main")
        self.assertEqual([e.caminho for e in ctx.alvos], ["b.md"])
        self.assertEqual(sorted(ctx.arquivos), ["a.md", "b.md"])

    def test_um_alvo_nao_abre_lote_nem_le_o_resto_do_indice(self):
        self.repo.adicionar("fora", "fora")
        self.repo.commitar("base")
        self.repo.adicionar("alvo", "novo")
        ctx = montar_contexto(self.repo.raiz, "commit", "main")
        with mock.patch("subprocess.Popen", wraps=subprocess.Popen) as abrir:
            self.assertEqual(ctx.ler(ctx.alvos[0]), b"novo")
        abrir.assert_called_once()
        self.assertEqual(abrir.call_args.args[0][-3:], ["cat-file", "blob", ctx.alvos[0].sha])

    def test_sem_alvos_o_link_do_indice_continua_com_leitura_individual(self):
        self.repo.adicionar_link("atalho", "pasta")
        self.repo.commitar("base")
        with mock.patch("subprocess.Popen", wraps=subprocess.Popen) as abrir:
            ctx = montar_contexto(self.repo.raiz, "commit", "main")
        self.assertEqual(ctx.alvos, [])
        self.assertEqual(ctx.links, {"atalho": "pasta"})
        self.assertEqual(abrir.call_args.args[0][-3:], ["cat-file", "blob", ctx.universo[0].sha])

    def test_lote_real_concorrente_sem_trocar_bytes_entre_arquivos(self):
        dados = [b"", b"\x00\xff\n" * 100000, b"sem quebra", b"\n\n", b"sem quebra"]
        for i, conteudo in enumerate(dados):
            self.repo.adicionar(str(i), conteudo)
        self.repo.escrever("2", "fora do indice")
        ctx = montar_contexto(self.repo.raiz, "commit", "main")
        with mock.patch("subprocess.Popen", wraps=subprocess.Popen) as abrir, ThreadPoolExecutor(4) as fila:
            lidos = fila.map(ctx.ler, reversed(ctx.alvos))
            for lido, esperado in zip(lidos, reversed(dados), strict=True):
                self.assertEqual(lido, esperado)
        abrir.assert_called_once()
        self.assertEqual(abrir.call_args.args[0][-2:], ["cat-file", "--batch"])

    def test_so_pede_o_que_leu_e_fecha_mesmo_sem_ler_o_resto(self):
        self.repo.adicionar("a", "um\n")
        self.repo.adicionar("b", "dois")
        ctx = montar_contexto(self.repo.raiz, "tudo", "main")
        a = ctx.arquivos["a"]
        with mock.patch("subprocess.Popen") as abrir:
            filho = abrir.return_value
            filho.stdin = io.BytesIO()
            filho.stdout = io.BytesIO(a.sha.encode() + b" blob 3\num\n\n")
            self.assertEqual(ctx.ler(a), b"um\n")
            self.assertEqual(filho.stdin.getvalue(), a.sha.encode() + b"\n")
            del ctx
            filho.communicate.assert_called_once()

    def test_objeto_ausente_ou_de_tipo_errado_da_o_mesmo_erro_e_nao_estraga_o_proximo(self):
        self.repo.adicionar("a", "ok")
        commit = self.repo.commitar("base")
        [a] = entradas_do_indice(self.repo.raiz)
        ler = leitor_do_indice(self.repo.raiz)
        for sha in ("0" * len(commit), commit):
            with self.assertRaises(RuntimeError) as original:
                git(self.repo.raiz, "cat-file", "blob", sha)
            with self.assertRaises(RuntimeError) as lote:
                ler(Entrada("ruim", sha=sha))
            self.assertEqual(str(lote.exception), str(original.exception))
            self.assertEqual(ler(a), b"ok")

    def test_resposta_invalida_refaz_a_leitura_individual_sem_entregar_bytes_errados(self):
        for resposta in (
            b"",
            b"outro blob 1\nx\n",
            b"0 blob 1\nx\n",
            b"a tree 1\nx\n",
            b"a bad 1\nx\n",
            b"a blob -1\nx\n",
            b"a blob 4\nx",
            b"a blob 1\nx!",
        ):
            with self.subTest(resposta=resposta), mock.patch("subprocess.Popen") as abrir:
                filho = abrir.return_value
                filho.stdout = io.BytesIO(resposta)
                with mock.patch("scripts.freios.git.git", return_value=b"original") as individual:
                    self.assertEqual(leitor_do_indice(self.repo.raiz)(Entrada("a", sha="a")), b"original")
                    individual.assert_called_once_with(self.repo.raiz, "cat-file", "blob", "a")
                filho.communicate.assert_called_once()


class TesteDeIsolamento(unittest.TestCase):
    def test_repositorio_temporario_ignora_git_dir_herdado_e_devolve_o_ambiente(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch.dict(os.environ, {"GIT_DIR": pasta}):
            repo = RepositorioTemporario()
            self.assertNotIn("GIT_DIR", os.environ)
            repo.adicionar("a.md", "a" + chr(10))
            repo.commitar("um")
            self.assertEqual(os.listdir(pasta), [])
            repo.limpar()
            self.assertEqual(os.environ["GIT_DIR"], pasta)


if __name__ == "__main__":
    unittest.main()
