import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.projeto_novo import gerador

SHA = "0123456789abcdef0123456789abcdef01234567"
CENTRAL = "itsfromvinicius/home-repo/.github/workflows/fabrica.yml"
ARQUIVOS = [
    ".github/workflows/fabrica.yml",
    "AGENTS.md",
    "wiki/contrato.json",
    "wiki/index.md",
    "wiki/primeira-tarefa.md",
]


class Base(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.raiz = Path(temporaria.name)
        self.projeto = self.raiz / "projeto"

    def gerar(self, sha=SHA, **troca):
        pedido = {"intencao": "Somar dois números", "limites": ["sem rede"], "verificacao": "make check"}
        return gerador.gerar(self.projeto, sha, {**pedido, **troca})

    def ler(self, nome):
        return (self.projeto / nome).read_text(encoding="utf-8")


class GerarTest(Base):
    def test_escreve_so_os_cinco_arquivos_na_pasta_indicada(self):
        self.assertEqual(self.gerar(), ARQUIVOS)
        escritos = sorted(c.relative_to(self.raiz).as_posix() for c in self.raiz.rglob("*") if c.is_file())
        self.assertEqual(escritos, [f"projeto/{nome}" for nome in ARQUIVOS])

    def test_ponteiro_so_le_fixa_o_sha_e_nao_leva_segredo_nem_agente(self):
        self.gerar()
        ponteiro = self.ler(gerador.PONTEIRO)
        self.assertIn(f"    uses: {CENTRAL}@{SHA}\n", ponteiro)
        self.assertIn("permissions:\n  contents: read\n", ponteiro)
        for proibido in ("@v0", "secrets", "write", "agente", "run:", "self-hosted"):
            self.assertNotIn(proibido, ponteiro)

    def test_contrato_guarda_o_que_o_projeto_declarou(self):
        declarado = {"intencao": "Intenção própria", "limites": ["sem rede", "sem gasto"], "verificacao": "a && b"}
        self.gerar(**declarado)
        self.assertEqual(json.loads(self.ler(gerador.CONTRATO)), declarado)

    def test_wiki_local_leva_ao_contrato_e_a_primeira_tarefa(self):
        self.gerar()
        for destino in ("](contrato.json)", "](primeira-tarefa.md)"):
            self.assertIn(destino, self.ler("wiki/index.md"))
        self.assertIn("wiki/index.md", self.ler("AGENTS.md"))

    def test_aceita_pasta_vazia_que_ja_existe(self):
        self.projeto.mkdir()
        self.assertEqual(self.gerar(), ARQUIVOS)

    def test_recusa_pedido_ruim_sem_escrever_nada(self):
        ruins = [
            {"sha": "v0"},
            {"sha": "main"},
            {"sha": SHA[:12]},
            {"sha": SHA + "0"},
            {"sha": SHA.upper()},
            {"intencao": "  "},
            {"limites": []},
            {"limites": ["sem rede", " "]},
            {"verificacao": " "},
            {"verificacao": "make a\nmake b"},
        ]
        for ruim in ruins:
            with self.subTest(ruim), self.assertRaises(gerador.Recusa):
                self.gerar(**ruim)
            self.assertFalse(self.projeto.exists())

    def test_recusa_chamada_central_sem_uma_referencia_unica(self):
        modelo = self.raiz / "chamada.yml"
        for texto in ("uses: x@v1\n", "uses: x@v0\nuses: y@v0\n"):
            modelo.write_text(texto, encoding="utf-8")
            with self.subTest(texto), mock.patch.object(gerador, "CHAMADA", modelo), self.assertRaises(gerador.Recusa):
                self.gerar()
            self.assertFalse(self.projeto.exists())

    def test_nao_escreve_por_cima_de_projeto_existente(self):
        self.projeto.mkdir()
        (self.projeto / "AGENTS.md").write_text("meu", encoding="utf-8")
        with self.assertRaises(gerador.Recusa):
            self.gerar()
        self.assertEqual([c.name for c in self.projeto.iterdir()], ["AGENTS.md"])
        self.assertEqual(self.ler("AGENTS.md"), "meu")

    def test_destino_que_e_arquivo_e_recusado(self):
        self.projeto.write_text("meu", encoding="utf-8")
        with self.assertRaises(gerador.Recusa):
            self.gerar()


class ReciboTest(Base):
    def git(self, *comando):
        fixo = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid"]
        fixo += ["-c", "core.hooksPath=nenhum", "-c", "commit.gpgsign=false"]
        feito = subprocess.run([*fixo, *comando], cwd=self.projeto, capture_output=True, text=True, check=True)
        return feito.stdout.strip()

    def test_primeira_tarefa_em_repo_temporario_com_comando_falso(self):
        falso = self.raiz / "falso.py"
        falso.write_text("raise SystemExit(3)\n", encoding="utf-8")
        self.gerar(verificacao="python falso.py")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        base = self.git("rev-parse", "HEAD")
        (self.projeto / "soma.txt").write_text("1 + 1\n", encoding="utf-8")
        self.git("add", ".")
        mudados = self.git("diff", "--cached", "--name-only").splitlines()
        codigo = subprocess.run([sys.executable, "-I", str(falso)], check=False).returncode
        self.assertEqual(
            gerador.recibo(self.projeto, base, mudados, codigo),
            f"# Recibo\n- Base: {base}\n- Ponteiro: {CENTRAL}@{SHA}\n- Comando: python falso.py\n"
            "- Código de saída: 3\n- Arquivos: soma.txt\n- Workflow central: não executado externamente\n",
        )

    def test_codigo_zero_aparece_como_zero(self):
        self.gerar()
        self.assertIn("- Código de saída: 0\n", gerador.recibo(self.projeto, "b", [], 0))

    def test_recusa_ponteiro_que_virou_etiqueta(self):
        self.gerar()
        caminho = self.projeto / gerador.PONTEIRO
        caminho.write_text(self.ler(gerador.PONTEIRO).replace(SHA, "v0"), encoding="utf-8")
        with self.assertRaises(gerador.Recusa):
            gerador.recibo(self.projeto, "b", [], 0)


class ComandoTest(Base):
    def rodar(self, sha):
        saida = io.StringIO()
        marca = self.raiz / "executou"
        argv = [str(self.projeto), "--sha", sha, "--intencao", "i", "--limite", "a", "--limite", "b"]
        codigo = gerador.main([*argv, "--verificacao", f"touch {marca}"], saida)
        self.assertFalse(marca.exists())
        return codigo, saida.getvalue()

    def test_mostra_tarefa_e_recibo_sem_executar_o_comando_declarado(self):
        codigo, texto = self.rodar(SHA)
        self.assertEqual(codigo, 0)
        self.assertIn("# Primeira tarefa\n", texto)
        self.assertIn("- Base: sem commit (pasta recém-gerada)\n", texto)
        self.assertIn("- Código de saída: não executado\n", texto)
        self.assertIn(f"- Arquivos: {', '.join(ARQUIVOS)}\n", texto)
        self.assertEqual(json.loads(self.ler(gerador.CONTRATO))["limites"], ["a", "b"])

    def test_recusa_sai_com_erro_e_explica(self):
        codigo, texto = self.rodar("v0")
        self.assertEqual(codigo, 1)
        self.assertIn("✗ «v0» não é um SHA inteiro", texto)


if __name__ == "__main__":
    unittest.main()
