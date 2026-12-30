import contextlib
import os
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

from scripts.freios import registro_da_pr
from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.cartao_da_pr import CAMPOS, LIMITE, faltas_do_cartao
from scripts.freios.registro_da_pr import conferir
from scripts.freios.test_registro_da_pr import HEAD, pr, revisao

CARTAO = """## Para decidir

- **Muda:** o leitor para mesmo com um só relógio instalado.
- **Blast Radius:** o leitor pode continuar ligado.
- **Desfazer:** retire a alteração.
- **Provado:** simulação com um relógio.
- **Falta provar:** parada real.
- **Decisão:** só o merge, sem decisão de produto.
- **Recomendo:** esperar o encaixe.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** BAIXA

## Summary

Categoria: conserto
Sem issue
"""


class Cartao(unittest.TestCase):
    def test_so_a_partir_da_entrada_na_base(self):
        antiga = "Atenção: BAIXA\nCategoria: conserto\nSem issue"
        desde = "2026-01-01T00:00:00Z"
        for criada, corpo, vale in (
            ("2025-12-31T23:59:59Z", antiga, True),
            (desde, antiga, False),
            (desde, CARTAO, True),
        ):
            ok, motivo = conferir(pr(corpo, categoria="", criada=criada, cartao_desde=desde))
            self.assertEqual(ok, vale, motivo)

    def test_actions_le_o_historico_no_checkout_e_nao_no_arquivo_extraido(self):
        repo = RepositorioTemporario()
        self.addCleanup(repo.limpar)
        repo.adicionar("scripts/freios/cartao_da_pr.py", "")
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE="2026-01-01T00:00:00Z"):
            repo.commitar("cartão")
        repo.git("update-ref", "refs/remotes/origin/main", "main")
        repo.git("archive", "--format=zip", "-o", "base.zip", "origin/main", "scripts/freios")
        dados = dict(
            corpo="Atenção: BAIXA\nCategoria: freio\nSem issue", head=HEAD, registros=[revisao(HEAD)], base="main"
        )
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(registro_da_pr, "ler_pr", return_value=dados):
            with ZipFile(repo.raiz / "base.zip") as base:
                base.extractall(pasta)
            with contextlib.chdir(pasta):
                env = dict(GITHUB_ACTIONS="true", PR="7", GITHUB_REPOSITORY="x/y", GITHUB_TOKEN="teste")
                for criada, esperado in (("2025-12-31T23:59:59Z", True), ("2026-01-01T00:00:00Z", False)):
                    dados["criada"] = criada
                    lida = registro_da_pr.ler_da_api(dict(env, GITHUB_WORKSPACE=str(repo.raiz)))
                    self.assertEqual(conferir(lida)[0], esperado)
                with self.assertRaisesRegex(registro_da_pr.ErroDoGitHub, "histórico"):
                    registro_da_pr.ler_da_api(dict(env, GITHUB_WORKSPACE=pasta))
                with self.assertRaisesRegex(registro_da_pr.ErroDoGitHub, "histórico"):
                    registro_da_pr.ler_da_api(env)

    def test_cada_campo_precisa_estar_visivel_e_preenchido(self):
        for campo in CAMPOS:
            linha = next(l for l in CARTAO.splitlines() if l.startswith(f"- **{campo}:"))
            self.assertEqual(faltas_do_cartao(CARTAO.replace(linha, linha + "\n" + linha)), [])
            for troca in (
                "",
                f"- **{campo}:**",
                f"<!--{linha}-->",
                "> " + linha,
                "    " + linha,
                linha + " diferença\n" + linha,
            ):
                self.assertIn(campo, " ".join(faltas_do_cartao(CARTAO.replace(linha, troca))), troca)

    def test_no_topo_com_tamanho_limitado(self):
        self.assertTrue(faltas_do_cartao("## Summary\n" + CARTAO))
        self.assertTrue(faltas_do_cartao(CARTAO.replace("## Para decidir", "## Para decidir\n> extra")))
        self.assertTrue(faltas_do_cartao(CARTAO.replace("## Para decidir", "## Para decidir\nextra")))
        tamanho = len("\n".join(CARTAO.splitlines()[2:12]))
        no_limite = CARTAO.replace("leitor", "x" * (LIMITE - tamanho) + "leitor", 1)
        self.assertEqual(faltas_do_cartao(no_limite), [])
        self.assertIn("800", " ".join(faltas_do_cartao(no_limite.replace("leitor", "xleitor", 1))))

    def test_porta_e_atencao_invalidas(self):
        self.assertIn("Door", faltas_do_cartao(CARTAO.replace("two-way", "talvez"))[0])
        self.assertIn("Atenção", faltas_do_cartao(CARTAO.replace("BAIXA", "pouca"))[0])

    def test_tela_pede_as_duas_imagens(self):
        tela = CARTAO.replace("não muda", "mostra aviso") + "\n## Evidence\n![antes](url)\n"
        self.assertIn("depois", faltas_do_cartao(tela)[0])
        self.assertEqual(faltas_do_cartao(tela + "![depois](url2)"), [])
