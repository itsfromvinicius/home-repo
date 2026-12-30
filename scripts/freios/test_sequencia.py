import os
import re
import subprocess
import unittest
from itertools import product
from unittest import mock

from scripts.freios.test_ganchos import EMAIL_DO_DONO, SH, clone_novo

SEGREDO = "AKIA" + "ABCDEFGHIJKLMNOP"
PESSOAL = "fulano.silva@" + "provedor.com.br"
ESPIAO = """import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.freios import principal, segredo

original = segredo.verificar


def anotar(ctx):
    with open(Path(__file__).resolve().parents[2] / ".git" / "conferencias", "a") as registro:
        registro.write(f"{sys.argv[1]} {' '.join(sorted(e.caminho for e in ctx.alvos))}\\n")
    return original(ctx)


segredo.verificar = anotar
sys.exit(principal.main())
"""


class Clone:
    def __init__(self, teste):
        self.repo = clone_novo(teste)
        self.repo.escrever("scripts/freios/freios.py", ESPIAO)
        self.sem_ganchos("commit", "-qam", "espiao")
        self.repo.git("config", "core.hooksPath", ".githooks")
        self.repo.git("config", "core.editor", "true")

    def rodar(self, *args, **ambiente):
        feito = subprocess.run(
            ["git", *args],
            cwd=self.repo.raiz,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env={**os.environ, **ambiente},
        )
        return feito.returncode, feito.stdout + feito.stderr

    def sem_ganchos(self, *args):
        self.repo.git("-c", "core.hooksPath=/dev/null", *args)

    def commit(self, caminho, conteudo):
        self.repo.adicionar(caminho, conteudo)
        self.sem_ganchos("commit", "-qm", caminho)

    def ramos(self, ruim, conflito=False):
        meio = "linha\n" * 8
        self.commit("dado.txt", f"topo\n{meio}fim\n")
        self.repo.git("checkout", "-qb", "ramo")
        self.commit("antes.txt", "um\n")
        self.commit("dado.txt", f"{ruim}\n{meio}fim\n")
        self.commit("depois.txt", "tres\n")
        self.repo.git("checkout", "-q", "main")
        self.commit("main.txt", "da main\n")
        self.commit("dado.txt", f"outra coisa\n{meio}fim\n" if conflito else f"topo\n{meio}outro fim\n")
        self.repo.git("checkout", "-q", "ramo")

    def resolver(self, caminho, conteudo):
        self.repo.adicionar(caminho, conteudo)

    def foto(self):
        return self.repo.git("rev-parse", "HEAD"), self.repo.git("status", "--porcelain", "--untracked-files=no")

    def tem(self, trecho):
        return self.rodar("log", "-p", "--format=%s", "main..HEAD", "-S", trecho)[1] != ""

    def conferencias(self):
        registro = self.repo.raiz / ".git" / "conferencias"
        linhas = registro.read_text().splitlines() if registro.exists() else []
        registro.unlink(missing_ok=True)
        return linhas


def historia(clone, ate="HEAD"):
    return clone.repo.git("log", "--reverse", "--format=%an <%ae> %ad%n%B", f"main..{ate}")


def quatro_commits(clone, conflito=False):
    clone.repo.git("checkout", "-qb", "ramo")
    conteudos = [
        ("um.txt", "um\n"),
        ("dois.txt", "dois\n"),
        ("dado.txt", f"antes\n{SEGREDO}\ndepois\n"),
        ("quatro.txt", "quatro\n"),
    ]
    for numero, (caminho, conteudo) in enumerate(conteudos, start=1):
        clone.repo.adicionar(caminho, conteudo)
        clone.sem_ganchos(
            "commit", "-qm", f"commit {numero}\n\ncorpo {numero}", f"--author=Pessoa{numero} <{EMAIL_DO_DONO}>"
        )
    clone.repo.git("checkout", "-q", "main")
    clone.commit("dado.txt" if conflito else "main.txt", "da main\n")
    clone.repo.git("checkout", "-q", "ramo")


def operacao(clone, nome):
    if nome == "merge":
        clone.repo.git("checkout", "-q", "main")
        return clone.rodar("merge", "--no-edit", "ramo")
    if nome == "pull":
        clone.repo.git("checkout", "-q", "main")
        return clone.rodar("pull", "--no-rebase", "--no-edit", ".", "ramo")
    if nome == "cherry-pick":
        clone.repo.git("checkout", "-q", "main")
        return clone.rodar("cherry-pick", "ramo~1")
    if nome in ("squash", "fixup"):
        editor = f"sed -i.bak '2s/^pick/{nome}/'"
        return clone.rodar("rebase", "-i", "main", GIT_SEQUENCE_EDITOR=editor)
    return clone.rodar("rebase", *(["--apply"] if nome == "rebase --apply" else []), "main")


SEM_CONFLITO = ["merge", "pull", "rebase", "rebase --apply", "cherry-pick", "squash", "fixup"]


@unittest.skipUnless(SH, "sh é necessário")
class BarradoNaSequencia(unittest.TestCase):
    def test_cobertura_dos_nomes_na_sequencia(self):
        casos = ("ausente", "vazia", "bloqueio", "legitimo")
        for nome, caso in product(("merge", "rebase", "rebase --apply"), casos):
            with self.subTest(nome=nome, caso=caso):
                clone = Clone(self)
                clone.ramos("Zeta92" if caso == "bloqueio" else "Zeta920")
                lista = clone.repo.raiz / ".git" / "lista-local"
                if caso != "ausente":
                    lista.write_bytes(b"" if caso == "vazia" else "Zeta92".encode("utf-8-sig"))
                with mock.patch.dict(os.environ, {"FREIOS_NOMES": str(lista)}):
                    codigo, saida = operacao(clone, nome)
                self.assertEqual("cobertura parcial" in saida, caso in ("ausente", "vazia"), saida)
                self.assertNotIn(str(lista), saida)
                self.assertNotIn("Zeta92", saida)
                if caso == "bloqueio":
                    self.assertNotEqual(codigo, 0, saida)
                    self.assertIn("dado.txt:1", saida)
                else:
                    self.assertEqual(codigo, 0, saida)

    def test_segredo_e_dado_pessoal_sao_barrados_sem_conflito(self):
        for nome in SEM_CONFLITO:
            for ruim in (SEGREDO, PESSOAL):
                with self.subTest(nome=nome, ruim=ruim[:4]):
                    clone = Clone(self)
                    clone.ramos(ruim)
                    codigo, saida = operacao(clone, nome)
                    self.assertNotEqual(codigo, 0, saida)
                    self.assertIn("dado.txt:1", saida)
                    self.assertNotIn(ruim, saida)
                    self.assertIn("--abort", saida)
                    self.assertFalse(clone.tem(ruim) and nome in ("merge", "pull", "cherry-pick"))

    def test_conteudo_limpo_passa_sem_conflito(self):
        for nome in SEM_CONFLITO:
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos("limpo")
                codigo, saida = operacao(clone, nome)
                self.assertEqual(codigo, 0, saida)

    def test_com_conflito_a_resolucao_ruim_e_barrada_e_a_limpa_passa(self):
        continuar = {
            "merge": ("commit", "--no-edit"),
            "rebase": ("rebase", "--continue"),
            "rebase --apply": ("rebase", "--continue"),
            "cherry-pick": ("cherry-pick", "--continue"),
        }
        for nome, comando in continuar.items():
            for ruim in (SEGREDO, PESSOAL):
                with self.subTest(nome=nome, ruim=ruim[:4]):
                    clone = Clone(self)
                    clone.ramos("limpo", conflito=True)
                    self.assertNotEqual(operacao(clone, nome)[0], 0)
                    clone.resolver("dado.txt", f"{ruim}\n")
                    codigo, saida = clone.rodar(*comando)
                    self.assertNotEqual(codigo, 0, saida)
                    self.assertIn("dado.txt:1", saida)
                    clone.resolver("dado.txt", "resolvido\n")
                    codigo, saida = clone.rodar(*comando)
                    self.assertEqual(codigo, 0, saida)

    def test_merge_squash_seguido_de_commit(self):
        for ruim in (SEGREDO, PESSOAL):
            clone = Clone(self)
            clone.ramos(ruim)
            clone.repo.git("checkout", "-q", "main")
            clone.rodar("merge", "--squash", "ramo")
            codigo, saida = clone.rodar("commit", "--no-edit")
            self.assertNotEqual(codigo, 0, saida)
            self.assertIn("dado.txt:1", saida)
            self.assertEqual(len(clone.conferencias()), 1)


@unittest.skipUnless(SH, "sh é necessário")
class SeguirDepoisDeBarrado(unittest.TestCase):
    def seguir_a_mensagem(self, clone, saida):
        self.assertLess(saida.index("--abort"), saida.index("Para continuar"))
        comandos = re.findall(r"^    (\S.*)$", saida.split("Para continuar")[1], re.M)
        for comando in comandos:
            feito = subprocess.run(
                comando.replace("<arquivo>", "dado.txt"),
                shell=True,
                cwd=clone.repo.raiz,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(feito.returncode, 0, comando + feito.stderr)

    def assert_tudo_entrou(self, clone, quantos):
        self.assertEqual(int(clone.repo.git("rev-list", "--count", "main..HEAD")), quantos)
        self.assertEqual((clone.repo.raiz / "dado.txt").read_text(), "consertado\n")
        for nome in ("antes.txt", "depois.txt", "main.txt"):
            self.assertTrue((clone.repo.raiz / nome).exists(), nome)
        self.assertEqual(clone.foto()[1], "")
        self.assertFalse(clone.tem(SEGREDO))

    def test_rebase_reagendado_segue_com_os_comandos_da_mensagem(self):
        for nome, quantos in (("rebase", 3), ("fixup", 2)):
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos(SEGREDO)
                saida = operacao(clone, nome)[1]
                clone.resolver("dado.txt", "consertado\n")
                self.seguir_a_mensagem(clone, saida)
                self.assert_tudo_entrou(clone, quantos)

    def test_ultimo_commit_reagendado_tambem_segue(self):
        clone = Clone(self)
        clone.repo.git("checkout", "-qb", "ramo")
        clone.commit("antes.txt", "um\n")
        clone.commit("depois.txt", "tres\n")
        clone.commit("dado.txt", f"{SEGREDO}\n")
        clone.repo.git("checkout", "-q", "main")
        clone.commit("main.txt", "da main\n")
        clone.repo.git("checkout", "-q", "ramo")
        saida = clone.rodar("rebase", "main")[1]
        clone.resolver("dado.txt", "consertado\n")
        self.seguir_a_mensagem(clone, saida)
        self.assert_tudo_entrou(clone, 3)

    def test_squash_e_rebase_apply_seguem_com_continue(self):
        for nome, quantos in (("squash", 2), ("rebase --apply", 3)):
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos(SEGREDO)
                operacao(clone, nome)
                clone.resolver("dado.txt", "consertado\n")
                codigo, saida = clone.rodar("rebase", "--continue")
                self.assertEqual(codigo, 0, saida)
                self.assert_tudo_entrou(clone, quantos)

    def test_abort_volta_exatamente_ao_que_era(self):
        for nome in SEM_CONFLITO:
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos(SEGREDO)
                if nome in ("merge", "pull", "cherry-pick"):
                    clone.repo.git("checkout", "-q", "main")
                antes = clone.foto()
                ramo = clone.repo.git("rev-parse", "ramo")
                operacao(clone, nome)
                base = {"merge": "merge", "pull": "merge", "cherry-pick": "cherry-pick"}.get(nome, "rebase")
                self.assertEqual(clone.rodar(base, "--abort")[0], 0)
                self.assertEqual(clone.foto(), antes)
                self.assertEqual(clone.repo.git("rev-parse", "ramo"), ramo)

    def test_merge_e_cherry_pick_dizem_como_continuar(self):
        for nome, comando in (("merge", ("commit", "--no-edit")), ("cherry-pick", ("cherry-pick", "--continue"))):
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos(SEGREDO)
                saida = operacao(clone, nome)[1]
                self.assertIn(f"git {nome} --abort", saida)
                self.assertIn(f"git {nome} --continue", saida)
                clone.resolver("dado.txt", "consertado\n")
                codigo, saida = clone.rodar(*comando)
                self.assertEqual(codigo, 0, saida)


@unittest.skipUnless(SH, "sh é necessário")
class QuatroCommitsComOBarradoNoMeio(unittest.TestCase):
    def assert_so_o_segredo_saiu(self, clone, antes):
        self.assertEqual(historia(clone), antes)
        self.assertEqual((clone.repo.raiz / "dado.txt").read_text(), "antes\ndepois\n")
        for nome in ("um.txt", "dois.txt", "quatro.txt"):
            self.assertTrue((clone.repo.raiz / nome).exists(), nome)
        self.assertFalse(clone.tem(SEGREDO))
        self.assertEqual(clone.foto()[1], "")

    def test_pick_sem_conflito(self):
        clone = Clone(self)
        quatro_commits(clone)
        antes = historia(clone, "ramo")
        saida = clone.rodar("rebase", "main")[1]
        clone.resolver("dado.txt", "antes\ndepois\n")
        SeguirDepoisDeBarrado.seguir_a_mensagem(self, clone, saida)
        self.assert_so_o_segredo_saiu(clone, antes)

    def test_fixup_sem_conflito(self):
        clone = Clone(self)
        quatro_commits(clone)
        sem_o_fixup = re.sub(r"Pessoa3 .*\ncommit 3\n\ncorpo 3\n\n", "", historia(clone, "ramo"))
        saida = clone.rodar("rebase", "-i", "main", GIT_SEQUENCE_EDITOR="sed -i.bak '3s/^pick/fixup/'")[1]
        clone.resolver("dado.txt", "antes\ndepois\n")
        SeguirDepoisDeBarrado.seguir_a_mensagem(self, clone, saida)
        self.assert_so_o_segredo_saiu(clone, sem_o_fixup)

    def test_conflito_nao_manda_apagar_linha_da_lista(self):
        clone = Clone(self)
        quatro_commits(clone, conflito=True)
        antes = historia(clone, "ramo")
        clone.rodar("rebase", "main")
        clone.resolver("dado.txt", f"{SEGREDO}\n")
        saida = clone.rodar("rebase", "--continue")[1]
        self.assertNotIn("sed ", saida)
        self.assertLess(saida.index("git rebase --abort"), saida.index("git rebase --continue"))
        clone.resolver("dado.txt", "antes\ndepois\n")
        codigo, saida = clone.rodar("rebase", "--continue")
        self.assertEqual(codigo, 0, saida)
        self.assert_so_o_segredo_saiu(clone, antes)

    def test_git_am_puro_nao_e_conferido(self):
        clone = Clone(self)
        quatro_commits(clone)
        remendos = str(clone.repo.raiz / ".git" / "remendos")
        clone.repo.git("format-patch", "-q", "main..ramo", "-o", remendos)
        clone.repo.git("checkout", "-q", "main")
        codigo, saida = clone.rodar("am", *sorted(str(p) for p in (clone.repo.raiz / ".git" / "remendos").iterdir()))
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(clone.conferencias(), [])


@unittest.skipUnless(SH, "sh é necessário")
class SemConferirDuasVezes(unittest.TestCase):
    def test_commit_comum_amend_e_com_arquivo_conferem_uma_vez(self):
        clone = Clone(self)
        clone.repo.adicionar("a.txt", "1\n")
        for argumentos in (("-qm", "a"), ("-q", "--amend", "--no-edit"), ("-qm", "b", "a.txt")):
            clone.repo.escrever("a.txt", f"{argumentos}\n")
            clone.repo.git("add", "a.txt")
            self.assertEqual(clone.rodar("commit", *argumentos)[0], 0)
            self.assertEqual([linha.split()[0] for linha in clone.conferencias()], ["--commit"])

    def test_quem_passou_pelo_pre_commit_nao_repete(self):
        continuar = {"merge": ("commit", "--no-edit"), "cherry-pick": ("cherry-pick", "--continue")}
        for nome, comando in continuar.items():
            with self.subTest(nome=nome):
                clone = Clone(self)
                clone.ramos("limpo", conflito=True)
                operacao(clone, nome)
                clone.conferencias()
                clone.resolver("dado.txt", "resolvido\n")
                self.assertEqual(clone.rodar(*comando)[0], 0)
                self.assertEqual([linha.split()[0] for linha in clone.conferencias()], ["--commit"])

    def test_no_merge_o_que_e_igual_a_um_lado_nao_e_conferido(self):
        clone = Clone(self)
        clone.ramos("limpo")
        clone.repo.git("checkout", "-q", "main")
        for numero in range(20):
            clone.repo.adicionar(f"da_main_{numero}.txt", f"{numero}\n")
        clone.sem_ganchos("commit", "-qm", "muita coisa")
        clone.repo.git("checkout", "-q", "ramo")
        codigo, saida = clone.rodar("merge", "--no-edit", "main")
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(clone.conferencias(), ["--sequencia dado.txt"])


if __name__ == "__main__":
    unittest.main()
