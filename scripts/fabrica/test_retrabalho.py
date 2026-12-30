import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import __main__ as comando
from scripts.fabrica import medicao

PERIODO = ["retrabalho", "--desde", "2026-12-28", "--ate", "2026-12-30"]


def git(pasta, *argumentos, quando="2026-12-01T00:00:00+00:00"):
    ambiente = {
        **os.environ,
        "GIT_AUTHOR_DATE": quando,
        "GIT_COMMITTER_DATE": quando,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    comando_git = ["git", "-C", str(pasta), *argumentos]
    return subprocess.run(comando_git, check=True, capture_output=True, text=True, env=ambiente).stdout.strip()


def linhas(prefixo, total):
    return "".join(f"{prefixo}{n} = {n}\n" for n in range(total))


class Repositorio:
    def __init__(self, pasta):
        self.pasta = Path(pasta)
        self.prs = {}
        self.devolvidas = {}
        git(self.pasta, "init", "-q", "-b", "main")
        self.commit({"scripts/video/antigo.py": linhas("antigo", 5)}, "2026-12-01T00:00:00+00:00")

    def commit(self, arquivos, quando):
        for nome, conteudo in arquivos.items():
            caminho = self.pasta / nome
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(conteudo, encoding="utf-8")
        git(self.pasta, "add", "-A")
        git(self.pasta, "commit", "-q", "-m", "muda", quando=quando)

    def pr(self, numero, arquivos, dia, categoria="conserto"):
        quando = f"2026-12-{dia}T12:00:00+00:00"
        git(self.pasta, "checkout", "-q", "-b", f"r{numero}")
        self.commit(arquivos, quando)
        git(self.pasta, "checkout", "-q", "main")
        mensagem = f"Merge pull request #{numero} from x/r{numero}"
        git(self.pasta, "merge", "-q", "--no-ff", "-m", mensagem, f"r{numero}", quando=quando)
        self.prs[numero] = {
            "number": numero,
            "body": f"## Merge Danger\n\n**Categoria:** {categoria}\n",
            "merged_at": quando,
            "updated_at": quando,
            "merge_commit_sha": git(self.pasta, "rev-parse", "HEAD"),
        }

    def ler(self, caminho):
        partes = urlsplit(caminho)
        pagina = int(parse_qs(partes.query).get("page", ["1"])[0])
        if partes.path.endswith("/events"):
            vezes = self.devolvidas.get(int(partes.path.split("/")[-2]), 0)
            etiqueta = {"event": "labeled", "label": {"name": "agent:implement"}}
            outra = {"event": "labeled", "label": {"name": "agent:review"}}
            return [etiqueta] * vezes + [outra] if pagina == 1 else []
        if partes.path.endswith("/pulls"):
            return list(self.prs.values()) if pagina == 1 else []
        return {"default_branch": "main"}


class Retrabalho(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.repo = Repositorio(pasta.name)

    def rodar(self, argumentos=PERIODO):
        saida, erro = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(medicao, "ler_do_github", self.repo.ler),
            mock.patch("scripts.fabrica.retrabalho.RAIZ", self.repo.pasta),
            contextlib.redirect_stdout(saida),
            contextlib.redirect_stderr(erro),
        ):
            codigo = comando.main(argumentos)
        return codigo, saida.getvalue(), erro.getvalue()

    def historia(self):
        repo = self.repo
        repo.pr(1, {"scripts/fabrica/a.py": linhas("a", 6)}, 28, "recurso")
        repo.pr(2, {"scripts/fabrica/a.py": linhas("b", 4) + "a4 = 4\na5 = 5\n"}, 29)
        repo.pr(3, {"scripts/posts_x/novo.py": linhas("n", 3)}, 29)
        repo.pr(4, {"scripts/video/antigo.py": "outro = 0\n" + linhas("antigo", 5)[12:]}, 29)
        repo.devolvidas = {2: 2}

    def test_separa_consertos_idade_origem_devolucoes_e_frentes(self):
        self.historia()
        antes = git(self.repo.pasta, "status", "--porcelain"), git(self.repo.pasta, "rev-parse", "HEAD")
        codigo, saida, _ = self.rodar()
        self.assertEqual(codigo, 0)
        self.assertIn("PRs mescladas: 4", saida)
        self.assertIn("Consertos pela linha Categoria: 3 de 4 (75%)", saida)
        self.assertIn("consertos: 4 de 5 (80%); maioria recente em 1 de 2 PRs; 1 sem linha trocada", saida)
        self.assertIn("todas as PRs: 4 de 5 (80%); maioria recente em 1 de 2 PRs; 2 sem linha trocada", saida)
        self.assertIn("#2: provável #1 (4 de 4 linhas)", saida)
        self.assertIn("#3: incerta, sem linha elegível", saida)
        self.assertIn("#4: incerta, linha sem PR (1 de 1 linhas)", saida)
        self.assertIn("Conserto de código recente: 1 PRs", saida)
        self.assertIn("PR devolvida ao implementador: pelo menos 1 PRs (2 vezes)", saida)
        self.assertIn("Fábrica: 1 consertos em 2 PRs; devolvidas 1", saida)
        self.assertIn("Posts e X: 1 consertos em 1 PRs; devolvidas 0", saida)
        for classe in ("CI vermelho por defeito", "Falha de ambiente", "Causa do conserto"):
            self.assertIn(f"{classe}: sem leitura", saida)
        depois = git(self.repo.pasta, "status", "--porcelain"), git(self.repo.pasta, "rev-parse", "HEAD")
        self.assertEqual(antes, depois)

    def test_teste_e_lockfile_ficam_fora_das_linhas_e_poucas_linhas_e_incerta(self):
        arquivos = {"scripts/x/test_a.py": linhas("t", 9), "package-lock.json": linhas("l", 9)}
        self.repo.pr(1, {**arquivos, "scripts/x/a b.py": "-- um\nb = 1\n"}, 28, "recurso")
        self.repo.pr(2, {**{nome: "novo\n" for nome in arquivos}, "scripts/x/a b.py": "c = 1\nd = 1\n"}, 29)
        saida = self.rodar()[1]
        self.assertIn("consertos: 2 de 2 (100%)", saida)
        self.assertIn("#2: incerta, poucas linhas (2 de 2 linhas)", saida)

    def test_desfazer_indentacao_atribui_as_linhas_a_pr_que_as_indentou(self):
        arquivo = "scripts/x/a.py"
        inicio = "def executar(ativo):\n    if ativo:\n        iniciar()\n"
        fora = inicio + "    abrir()\n    salvar()\n    fechar()\n"
        dentro = inicio + "        abrir()\n        salvar()\n        fechar()\n"
        self.repo.pr(1, {arquivo: fora}, 10)
        self.repo.pr(2, {arquivo: dentro}, 27)
        self.repo.pr(3, {arquivo: fora}, 29)
        saida = self.rodar()[1]
        self.assertIn("consertos: 3 de 3 (100%)", saida)
        self.assertIn("#3: provável #2 (3 de 3 linhas)", saida)

    def test_reformatacao_pura_conta_como_ultima_alteracao(self):
        arquivo = "scripts/x/a.py"
        formatado = linhas("a", 3)
        self.repo.pr(1, {arquivo: formatado.replace(" ", "")}, 10)
        self.repo.pr(2, {arquivo: formatado}, 27)
        self.repo.pr(3, {arquivo: linhas("b", 3)}, 29)
        saida = self.rodar()[1]
        self.assertIn("consertos: 3 de 3 (100%)", saida)
        self.assertIn("#3: provável #2 (3 de 3 linhas)", saida)

    def test_nada_a_medir_nao_vira_sem_leitura(self):
        self.repo.pr(1, {"scripts/x/a.py": "a = 1\n"}, 28, "recurso")
        self.assertIn("linhas recentes nos consertos: nenhum conserto", self.rodar()[1])
        self.repo.pr(2, {"scripts/x/b.py": "b = 1\n"}, 29)
        self.assertIn("consertos: nenhuma linha trocada", self.rodar()[1])

    def test_empate_de_poucas_linhas_e_dito_como_poucas(self):
        self.repo.pr(1, {"scripts/x/a.py": "a = 1\n"}, 28, "recurso")
        self.repo.pr(2, {"scripts/x/a.py": "a = 1\nb = 1\n"}, 28, "recurso")
        self.repo.pr(3, {"scripts/x/a.py": "fim = 1\n"}, 29)
        self.assertIn("#3: incerta, poucas linhas (1 de 2 linhas)", self.rodar()[1])

    def test_origem_empatada_entre_duas_prs_e_incerta(self):
        self.repo.pr(1, {"scripts/x/a.py": linhas("a", 3)}, 28, "recurso")
        self.repo.pr(2, {"scripts/x/a.py": linhas("a", 3) + linhas("b", 3)}, 28, "recurso")
        self.repo.pr(3, {"scripts/x/a.py": "fim = 1\n"}, 29)
        self.assertIn("#3: incerta, dividida (3 de 6 linhas)", self.rodar()[1])

    def test_categoria_ilegivel_e_commit_ausente_ficam_sem_leitura(self):
        self.repo.pr(1, {"scripts/x/a.py": "a = 1\n"}, 28, "<!-- conserto -->")
        self.repo.pr(2, {"scripts/x/a.py": "a = 2\n"}, 29)
        self.repo.prs[2]["merge_commit_sha"] = "0" * 40
        saida = self.rodar()[1]
        self.assertIn("Categoria sem leitura: 1 PRs (#1)", saida)
        self.assertIn("Sem o commit da mescla na principal deste clone, linhas e frente sem leitura: #2", saida)
        self.assertIn("#2: incerta, sem leitura do Git", saida)
        self.assertIn("consertos: sem leitura", saida)

    def test_clone_raso_recusa_em_vez_de_errar_a_origem(self):
        self.historia()
        raso = tempfile.TemporaryDirectory()
        self.addCleanup(raso.cleanup)
        git(self.repo.pasta, "clone", "-q", "--depth", "1", self.repo.pasta.as_uri(), raso.name)
        self.repo.pasta = Path(raso.name)
        codigo, saida, erro = self.rodar()
        self.assertEqual((codigo, saida), (1, ""))
        self.assertIn("raso", erro)

    def test_mesclas_internas_nao_repetem_a_entrada_na_principal(self):
        repo = self.repo
        nome = "scripts/fabrica/a.py"
        repo.pr(1, {nome: linhas("a", 8)}, 27, "recurso")
        repo.pr(2, {nome: linhas("b", 8)}, 28)
        repo.prs[3] = dict(repo.prs[2], number=3, body="Categoria: recurso")
        repo.devolvidas[2] = 1
        git(repo.pasta, "branch", "pilha")
        git(repo.pasta, "reset", "--hard", "HEAD^1")
        quando = "2026-12-29T12:00:00+00:00"
        git(repo.pasta, "merge", "--no-ff", "-m", "Merge pull request #4 from x/pilha", "pilha", quando=quando)
        repo.prs[4] = dict(
            repo.prs[2], number=4, merged_at=quando, merge_commit_sha=git(repo.pasta, "rev-parse", "HEAD")
        )
        codigo, saida, _ = self.rodar()
        self.assertEqual(0, codigo)
        self.assertIn("Consertos pela linha Categoria: 2 de 3", saida)
        self.assertIn("todas as PRs: 8 de 8 (100%); maioria recente em 1 de 1 PRs", saida)
        self.assertIn("#2: incerta, mescla indireta", saida)
        self.assertIn("Mescla indireta, sem medição própria de linhas e frente: #2, #3", saida)
        self.assertIn("#4: provável #1 (8 de 8 linhas)", saida)
        self.assertIn("pelo menos 1 PRs (1 vezes)", saida)

    def test_duas_prs_com_o_sha_da_entrada_so_contam_o_diff_da_identificada(self):
        repo = self.repo
        repo.pr(1, {"scripts/video/antigo.py": linhas("b", 5)}, 28)
        repo.prs[2] = dict(repo.prs[1], number=2)
        git(repo.pasta, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(repo.pasta, "reset", "--hard", "HEAD^1")
        saida = self.rodar()[1]
        self.assertIn("todas as PRs: 0 de 5 (0%); maioria recente em 0 de 1 PRs", saida)
        self.assertIn("#1: incerta, linha sem PR (5 de 5 linhas)", saida)
        self.assertIn("#2: incerta, mescla indireta", saida)

    def test_a_ordem_dos_pais_desempata_mesclas_no_mesmo_segundo(self):
        for n in range(1, 4):
            self.repo.pr(n, {"scripts/x/a.py": linhas(f"a{n}", 4)}, 28)
        self.assertIn("#3: provável #2 (4 de 4 linhas)", self.rodar()[1])

    def test_arquivo_com_aspas_renomeado_editado_e_apagado(self):
        antigo, novo = 'scripts/video/a"b.py', 'scripts/video/novo "c".py'
        self.repo.pr(1, {antigo: linhas("a", 12)}, 27, "recurso")
        (self.repo.pasta / antigo).unlink()
        self.repo.pr(2, {novo: linhas("a", 9) + linhas("b", 3)}, 28)
        (self.repo.pasta / novo).unlink()
        self.repo.pr(3, {}, 29)
        saida = self.rodar()[1]
        self.assertIn("#2: provável #1 (3 de 3 linhas)", saida)
        self.assertIn("#3: provável #1 (9 de 12 linhas)", saida)
        self.assertIn("Vídeo: 2 consertos em 2 PRs", saida)

    def test_rename_puro_nao_e_acrescimo(self):
        repo = self.repo
        (repo.pasta / "scripts/video/antigo.py").unlink()
        repo.pr(1, {"scripts/video/novo.py": linhas("antigo", 5)}, 28)
        saida = self.rodar()[1]
        self.assertIn("#1: incerta, sem linha elegível", saida)
        self.assertIn("consertos: nenhuma linha trocada", saida)

    def test_periodo_invertido_e_recusado(self):
        codigo, _, erro = self.rodar(["retrabalho", "--desde", "2026-12-30", "--ate", "2026-12-28"])
        self.assertEqual(codigo, 1)
        self.assertIn("fim do período", erro)


if __name__ == "__main__":
    unittest.main()
