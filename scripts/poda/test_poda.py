import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.poda import __main__ as cli
from scripts.poda import caminhos

PROTECAO = "Never log the token, not even while debugging the login flow."
TESTES = "Rode os testes afetados antes de dizer que a tarefa terminou."
TABELA = "| Comando que se usa | O que ele faz de verdade no repo |\n|---|---|\n"
BASE = {
    ".gitignore": "docs/agents/local.md\n",
    "docs/agents/real.md": "# Real\n",
    "docs/a.md": f"# Guia de referência da frente inteira\n{PROTECAO}\n{TABELA}",
    "docs/b.md": f"# Guia de referência da frente inteira\n{TABELA}",
    "docs/velho.md": "Leia `docs/agents/sumiu.md` e [isto](nada.md).\n",
}


class Frente(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q")
        self.escrever(BASE)
        self.commitar()

    def git(self, *args):
        comando = ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        return subprocess.run([*comando, *args], cwd=self.raiz, capture_output=True, check=True).stdout

    def commitar(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "frente")

    def escrever(self, arquivos):
        for nome, texto in arquivos.items():
            alvo = self.raiz / nome
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text(texto, encoding="utf-8")

    def rodar(self, *arquivos, ref="HEAD", tarefa="mudar o guia"):
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = cli.main([*arquivos, "--tarefa", tarefa, "--ref", ref, "--raiz", str(self.raiz)])
        return codigo, saida.getvalue(), erro.getvalue()

    def laudo(self, *arquivos):
        codigo, saida, erro = self.rodar(*arquivos)
        self.assertEqual((0, ""), (codigo, erro))
        return saida


class CaminhoQuebrado(Frente):
    def test_renomear_guia_preserva_quebras_antigas(self):
        self.escrever({"docs/a.md": "Veja `docs/agents/falta.md` e [b](nada.md).\n"})
        self.commitar()
        self.git("mv", "docs/a.md", "docs/c.md")
        saida = self.laudo("docs/a.md", "docs/c.md")
        self.assertIn("docs/c.md:1: docs/agents/falta.md [já na referência]", saida)
        self.assertIn("docs/c.md:1: nada.md [já na referência]", saida)

    def test_prefixo_de_outra_citacao_nao_e_caminho_antigo(self):
        self.escrever({"docs/a.md": "`docs/agents/nao.md.txt` e [b](nada.md.txt)\n"})
        self.commitar()
        self.escrever({"docs/a.md": "`docs/agents/nao.md` e [b](nada.md)\n"})
        saida = self.laudo("docs/a.md")
        self.assertIn("docs/a.md:1: docs/agents/nao.md [novo]", saida)
        self.assertIn("docs/a.md:1: nada.md [novo]", saida)

    def test_cerca_interna_nao_libera_link_nem_crases(self):
        bloco = "````md\n```\n`docs/agents/falta.md` e [b](nada.md)\n````\n"
        self.escrever({"docs/a.md": bloco + "[fora](outro.md)\n"})
        saida = self.laudo("docs/a.md")
        self.assertIn("Caminho quebrado (candidatos): 1", saida)
        self.assertIn("docs/a.md:5: outro.md [novo]", saida)

    def test_aponta_crases_e_link_novos(self):
        self.escrever({"docs/a.md": "Leia `docs/agents/decisions.md:9`.\n\nVeja [x](agents/outro.md#parte).\n"})
        saida = self.laudo("docs/a.md")
        self.assertIn("Caminho quebrado (candidatos): 2", saida)
        self.assertIn("docs/a.md:1: docs/agents/decisions.md [novo]", saida)
        self.assertIn("docs/a.md:3: agents/outro.md#parte [novo]", saida)

    def test_separa_o_que_ja_estava_na_referencia(self):
        saida = self.laudo("docs/velho.md")
        self.assertIn("docs/velho.md:1: docs/agents/sumiu.md [já na referência]", saida)
        self.assertIn("docs/velho.md:1: nada.md [já na referência]", saida)

    def test_apagar_o_alvo_na_frente_conta_como_novo(self):
        self.escrever({"docs/a.md": "Leia `docs/agents/real.md`.\n"})
        self.commitar()
        (self.raiz / "docs/agents/real.md").unlink()
        saida = self.laudo("docs/a.md", "docs/agents/real.md")
        self.assertIn("docs/a.md:1: docs/agents/real.md [novo]", saida)
        self.assertIn("não analisado: docs/agents/real.md (apagado", saida)

    def test_alvo_fora_do_git_ou_apagado_do_disco_e_acusado(self):
        self.escrever({"docs/a.md": "Leia `docs/solto.md` e `docs/agents/real.md`.\n", "docs/solto.md": "x\n"})
        (self.raiz / "docs/agents/real.md").unlink()
        saida = self.laudo("docs/a.md")
        self.assertIn("docs/a.md:1: docs/solto.md [novo]", saida)
        self.assertIn("docs/a.md:1: docs/agents/real.md [novo]", saida)

    def test_bloco_so_fecha_com_a_mesma_cerca(self):
        self.escrever({"docs/a.md": "````\n```\n`docs/agents/exemplo.md`\n````\n`docs/agents/nao.md`\n"})
        saida = self.laudo("docs/a.md")
        self.assertIn("Caminho quebrado (candidatos): 1", saida)
        self.assertIn("docs/a.md:5: docs/agents/nao.md", saida)

    def test_controle_legitimo_nao_e_acusado(self):
        linhas = [
            "`docs/agents/real.md`, `agents/real.md`, `docs/agents/` e `./b.md`.",
            "`origin/main`, `dono/repo`, `docs/<nome>.md`, `docs/*.md`, `/tmp/x.md` e `~/x.md`.",
            "`docs/agents/local.md` é ignorado pelo git; `https://example.com/a.md` é de fora.",
            "`docs/novo.md` ainda não foi para o git.",
            "```",
            "`docs/agents/exemplo.md`",
            "```",
        ]
        self.escrever({"docs/a.md": "\n".join(linhas), "docs/novo.md": "x\n"})
        self.assertIn("Caminho quebrado (candidatos): 0", self.laudo("docs/a.md", "docs/novo.md"))

    def test_nome_de_pasta_solto_e_link_simbolico_nao_sao_acusados(self):
        (self.raiz / "atalho").symlink_to("docs/agents")
        self.git("add", "atalho")
        self.escrever({"docs/a.md": "Grave em `specs/`; leia `atalho/real.md`.\n"})
        self.assertIn("Caminho quebrado (candidatos): 0", self.laudo("docs/a.md"))

    def test_nao_toca_no_indice_nem_nos_objetos_do_git(self):
        self.escrever({"docs/a.md": "Veja [x](nada.md).\n", "docs/novo.md": "conteúdo novo\n"})
        antes = self.git("status", "--porcelain"), self.git("count-objects")
        self.assertIn("(candidatos): 1", self.laudo("docs/a.md", "docs/novo.md"))
        self.assertEqual(antes, (self.git("status", "--porcelain"), self.git("count-objects")))

    def test_link_quebrado_fora_da_frente_nao_entra(self):
        self.assertIn("Caminho quebrado (candidatos): 0", self.laudo("docs/b.md"))

    def test_freio_que_nao_termina_nao_vira_zero_achados(self):
        with patch.object(caminhos, "FREIOS", self.raiz / "nao_existe.py"):
            codigo, saida, erro = self.rodar("docs/a.md")
        self.assertEqual((2, ""), (codigo, saida))
        self.assertIn("o freio links não terminou", erro)


class AfirmacaoRepetida(Frente):
    def test_lista_linha_igual_nova_e_depois_antiga(self):
        self.escrever({"docs/a.md": f"- {TESTES}\n{PROTECAO}\n", "docs/b.md": f"{TESTES}\n"})
        saida = self.laudo("docs/a.md", "docs/b.md")
        self.assertIn("Afirmação repetida (só linha igual, para conferir): 1", saida)
        self.assertIn(f"«{TESTES}» [nova]\n    docs/a.md:1, docs/b.md:1", saida)
        self.commitar()
        self.assertIn(f"«{TESTES}» [já na referência]", self.laudo("docs/a.md", "docs/b.md"))

    def test_titulo_cabecalho_de_tabela_e_bloco_de_codigo_nao_contam(self):
        bloco = f"```\n{TESTES}\n```\n"
        self.escrever({nome: BASE[nome] + bloco for nome in ("docs/a.md", "docs/b.md")})
        self.assertIn("(só linha igual, para conferir): 0", self.laudo("docs/a.md", "docs/b.md"))

    def test_arquivo_pedido_duas_vezes_nao_se_repete(self):
        self.assertIn("para conferir): 0", self.laudo("docs/a.md", "./docs/a.md"))


class SemProva(Frente):
    def test_julgamento_fica_inconclusivo_e_nada_muda(self):
        saida = self.laudo("docs/a.md")
        self.assertIn("sem efeito (comando cujo script não existe): 0\n  O resto é inconclusivo", saida)
        self.assertIn("Comportamento e proteção: inconclusivo", saida)
        self.assertIn("Candidato não é permissão para apagar", saida)
        self.assertNotIn("Never log", saida)
        self.assertEqual(b"", self.git("status", "--porcelain"))

    def test_arquivo_que_nao_e_guia_nao_sai_como_limpo(self):
        self.escrever({"x.py": "pass\n"})
        saida = self.laudo("x.py", "x.py")
        self.assertEqual(1, saida.count("não analisado: x.py (não é .md)"))
        self.assertIn("Caminho quebrado: inconclusivo", saida)

    def test_recusa_arquivo_inexistente_ref_invalida_e_fora_do_repo(self):
        casos = [("docs/nao.md", "HEAD"), ("docs/a.md", "ref-que-nao-ha"), ("../x.md", "HEAD")]
        for arquivo, ref in casos:
            with self.subTest(arquivo=arquivo, ref=ref):
                codigo, saida, erro = self.rodar(arquivo, ref=ref)
                self.assertEqual((2, ""), (codigo, saida))
                self.assertIn("recusado:", erro)


if __name__ == "__main__":
    unittest.main()
