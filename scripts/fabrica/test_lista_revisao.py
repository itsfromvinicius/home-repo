import re
import unittest

from scripts.fabrica import porteiro
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs

PROGRAMA = "scripts/fabrica/registro_do_revisor.py"
PROMPT = ".sandcastle/agent-workflows/review/prompt.md"


class Lista(unittest.TestCase):
    def test_programa_so_na_revisao(self):
        arquivos = [{"filename": PROGRAMA}]
        self.assertIsNone(porteiro.dos_arquivos(arquivos))
        self.assertIn("manual", porteiro.dos_arquivos(arquivos, conserto=True) or "")
        partes = jobs("review")[1]
        for nome in ("liberar", "review", "publish"):
            self.assertEqual(
                ["${{ github.event.repository.default_branch }}"],
                re.findall(r"(?m)^ +ref: (.+)$", partes[nome]),
            )
        self.assertNotIn("working-directory:", partes["publish"])
        self.assertIn("python3 -m scripts.fabrica.registro_do_revisor", partes["publish"])
        self.assertEqual(["CLAUDE_CODE_OAUTH_TOKEN"], re.findall(r"secrets\.(\w+)", partes["review"]))

    def test_segunda_revisao_olha_so_a_correcao(self):
        prompt = " ".join((RAIZ / PROMPT).read_text(encoding="utf-8").split())
        for regra in (
            "this is a follow-up: review only the correction",
            "do not reopen code the last review already read",
            "In a follow-up, the diff to prove is the correction",
            "There is no third review",
            "Otherwise review the whole pull request",
        ):
            with self.subTest(regra=regra):
                self.assertIn(regra, prompt)

    def test_imagens_de_guia_da_pr_1097(self):
        telas = (
            "app.css app.mjs base.css cheia.mjs folhas.mjs gestos.mjs index.html lista.mjs manifest.webmanifest "
            "mesa.mjs nucleo.mjs outras.css pc.css pc.mjs post.mjs recados.mjs responder.css selecao.mjs"
        )
        testes = (
            "espera_cota notas_no_aparelho sugestao tela_anotar tela_cheia tela_desfazer tela_estados "
            "tela_pagina tela_pc tela_responder tela_sem_internet video_na_tela"
        )
        nomes = [
            "docs/agents/tela-x-629/antes.webp",
            "docs/agents/tela-x-629/depois.webp",
            "scripts/posts_x/tela_falsa.mjs",
            *(f"scripts/posts_x/telas/{nome}" for nome in telas.split()),
            *(f"scripts/posts_x/test_{nome}.py" for nome in testes.split()),
        ]
        self.assertIsNone(porteiro.dos_arquivos([{"filename": nome} for nome in nomes]))
        for nome in ("docs/agents/a.png", "docs/agents/sub/a.JPG"):
            with self.subTest(nome=nome):
                self.assertIsNone(porteiro.dos_arquivos([{"filename": nome}]))

    def test_so_a_imagem_de_guia_sai_das_instrucoes(self):
        textos = ("docs/agents/a.md", "docs/agents/a.svg", "docs/agents/a.png.md")
        for nome in (*textos, ".github/a.png", "scripts/freios/a.png"):
            with self.subTest(nome=nome):
                self.assertIn("manual", porteiro.dos_arquivos([{"filename": nome}]) or "")
        imagem, texto = "docs/agents/a.png", "docs/agents/a.md"
        for atual, antigo in ((imagem, texto), (texto, imagem)):
            with self.subTest(atual=atual):
                arquivos = [{"filename": atual, "previous_filename": antigo}]
                self.assertIn("manual", porteiro.dos_arquivos(arquivos) or "")

    def test_crew_de_ramo_do_repositorio_so_na_revisao(self):
        arquivos = [{"filename": "scripts/crew_filtro.py"}]
        self.assertIsNone(porteiro.dos_arquivos(arquivos, ramo_do_repo=True))
        self.assertIn("manual", porteiro.dos_arquivos(arquivos) or "")
        self.assertIn("manual", porteiro.dos_arquivos(arquivos, ramo_do_repo=True, conserto=True) or "")
        for nome in (*porteiro.CREW_MANUAL, "scripts/crew.py"):
            with self.subTest(nome=nome):
                self.assertIn("manual", porteiro.dos_arquivos([{"filename": nome}], ramo_do_repo=True) or "")
        cheia = arquivos * porteiro.LISTA_CHEIA
        self.assertIn("manual", porteiro.dos_arquivos(cheia, ramo_do_repo=True) or "")

    def test_dois_nomes(self):
        for nome in (
            ".github/actions/x",
            ".pi/x",
            ".githooks/x",
            ".claude/x",
            PROMPT,
            ".agents/x",
            "outro/x",
            "scripts/sub/AGENTS.md",
            "scripts/CLAUDE.md",
            "docs/SkiLL.md",
            "scripts/freios/x",
            "scripts/__init__.py",
            "scripts/mutar/x",
            "docs/agents/x",
            "docs/freios.md",
            "scripts/pessoal.py",
        ):
            for atual, antigo in ((nome, PROGRAMA), (PROGRAMA, nome)):
                with self.subTest(atual=atual, antigo=antigo):
                    arquivos = [{"filename": atual, "previous_filename": antigo}]
                    self.assertIn("manual", porteiro.dos_arquivos(arquivos) or "")

    def test_regras_citadas_ficam_fora(self):
        prompt = (RAIZ / PROMPT).read_text(encoding="utf-8")
        self.assertIn("git show refs/remotes/origin/{{BASE_REF}}:<path>", prompt)
        for nome in (
            PROMPT,
            ".agents/skills/code-review/SKILL.md",
            "CODING_STANDARDS.md",
            "AGENTS.md",
        ):
            texto = (RAIZ / nome).read_text(encoding="utf-8")
            for caminho in re.findall(r"\b(?:docs|scripts)/[\w./-]+", texto):
                with self.subTest(nome=nome, caminho=caminho):
                    self.assertIsNotNone(porteiro.dos_arquivos([{"filename": caminho.rstrip(".")}]))
