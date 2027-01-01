import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import skills
from scripts.freios.apoio_de_teste import RepositorioTemporario, contexto_de_memoria
from scripts.freios.git import montar_contexto

VALIDADOR_REAL = Path(__file__).resolve().parents[2] / skills.VALIDADOR
SKILL_VALIDA = "---\nname: ola\ndescription: Diz ola. Use quando o usuario cumprimentar.\n---\n\nCorpo.\n"
LINK = "../../.agents/skills/"


def memoria(arquivos=(), links=None):
    conteudo = {f".agents/skills/{nome}/SKILL.md": SKILL_VALIDA for nome in arquivos}
    return contexto_de_memoria(conteudo, links=links)


class TesteDosLinksDosSkills(unittest.TestCase):
    def test_skill_com_link_certo_passa(self):
        ctx = memoria(["ola"], {".claude/skills/ola": LINK + "ola"})
        self.assertEqual(skills.verificar(ctx), [])

    def test_skill_sem_link_falha(self):
        achados = skills.verificar(memoria(["ola"]))
        self.assertEqual([a.arquivo for a in achados], [".claude/skills/ola"])

    def test_link_sem_skill_falha(self):
        achados = skills.verificar(memoria([], {".claude/skills/fantasma": LINK + "fantasma"}))
        self.assertEqual([a.arquivo for a in achados], [".claude/skills/fantasma"])
        self.assertIn("não existe", achados[0].detalhe)

    def test_link_que_aponta_para_outro_skill_falha(self):
        ctx = memoria(["ola", "tchau"], {".claude/skills/ola": LINK + "tchau", ".claude/skills/tchau": LINK + "tchau"})
        achados = skills.verificar(ctx)
        self.assertEqual([a.arquivo for a in achados], [".claude/skills/ola"])

    def test_arquivo_comum_dentro_de_claude_skills_falha(self):
        ctx = contexto_de_memoria({".claude/skills/x/SKILL.md": SKILL_VALIDA})
        self.assertEqual(len(skills.verificar(ctx)), 1)

    def test_pasta_sem_skill_md_nao_conta_como_skill(self):
        ctx = contexto_de_memoria({".agents/skills/ola/notas.md": "x"})
        self.assertEqual(skills.verificar(ctx), [])


@unittest.skipUnless(VALIDADOR_REAL.exists(), "sem validate.py")
class TesteDoValidador(unittest.TestCase):
    def montar(self, conteudo_do_skill):
        repo = RepositorioTemporario()
        self.addCleanup(repo.limpar)
        validador = repo.raiz / skills.VALIDADOR
        validador.parent.mkdir(parents=True)
        shutil.copy(VALIDADOR_REAL, validador)
        repo.git("add", skills.VALIDADOR)
        repo.adicionar(".agents/skills/ola/SKILL.md", conteudo_do_skill)
        repo.adicionar_link(".claude/skills/ola", LINK + "ola")
        repo.adicionar_link(".claude/skills/writing-for-agents", LINK + "writing-for-agents")
        repo.adicionar(".agents/skills/writing-for-agents/SKILL.md", SKILL_VALIDA.replace("ola", "writing-for-agents"))
        return montar_contexto(repo.raiz, "tudo", "origin/main")

    def montar_sem_copia(self, conteudo_do_skill):
        repo = RepositorioTemporario()
        self.addCleanup(repo.limpar)
        repo.adicionar(".agents/skills/ola/SKILL.md", conteudo_do_skill)
        repo.adicionar_link(".claude/skills/ola", LINK + "ola")
        return montar_contexto(repo.raiz, "tudo", "origin/main")

    def test_links_de_exemplos_markdown_nao_sao_arquivos_da_skill(self):
        for linguagem in ("md", "markdown"):
            exemplo = f"\n```{linguagem}\n[exemplo](link)\n```\n"
            self.assertEqual(skills.verificar(self.montar(SKILL_VALIDA + exemplo)), [])
            real = exemplo + "[real](ausente.md)\n" + exemplo
            self.assertIn("ausente.md", skills.verificar(self.montar(SKILL_VALIDA + real))[0].detalhe)

    def test_skill_valido_passa(self):
        self.assertEqual(skills.verificar(self.montar(SKILL_VALIDA)), [])

    def test_skill_invalido_falha_com_a_mensagem_do_validador(self):
        achados = skills.verificar(self.montar("sem frontmatter\n"))
        self.assertEqual([a.arquivo for a in achados], [".agents/skills/ola/SKILL.md"])
        self.assertIn("frontmatter", achados[0].detalhe)

    def test_skill_valido_passa_com_o_validador_da_fabrica(self):
        self.assertEqual(skills.verificar(self.montar_sem_copia(SKILL_VALIDA)), [])

    def test_skill_invalido_falha_com_o_validador_da_fabrica(self):
        achados = skills.verificar(self.montar_sem_copia("sem frontmatter\n"))
        self.assertEqual([a.arquivo for a in achados], [".agents/skills/ola/SKILL.md"])
        self.assertIn("frontmatter", achados[0].detalhe)

    def test_a_copia_do_repositorio_vale_mais_que_a_da_fabrica(self):
        ctx = self.montar("sem frontmatter\n")
        with mock.patch.object(skills, "RAIZ_PADRAO", Path("/nao-existe")):
            self.assertEqual([a.arquivo for a in skills.verificar(ctx)], [".agents/skills/ola/SKILL.md"])

    def test_sem_validador_em_lugar_nenhum_falha(self):
        ctx = self.montar_sem_copia(SKILL_VALIDA)
        with mock.patch.object(skills, "RAIZ_PADRAO", Path("/nao-existe")):
            self.assertEqual([a.arquivo for a in skills.verificar(ctx)], [skills.VALIDADOR])

    def test_a_propria_fabrica_nao_passa_com_o_validador_fora_do_git(self):
        ctx = self.montar_sem_copia(SKILL_VALIDA)
        solto = ctx.raiz / skills.VALIDADOR
        solto.parent.mkdir(parents=True)
        shutil.copy(VALIDADOR_REAL, solto)
        with mock.patch.object(skills, "RAIZ_PADRAO", ctx.raiz):
            self.assertEqual([a.arquivo for a in skills.verificar(ctx)], [skills.VALIDADOR])


class ContratoDoValidador(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.casa = self.raiz / "casa"
        self.casa.mkdir()

    def gravar(self, caminho, texto):
        arquivo = self.raiz / caminho
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")

    def conferir(self, *pastas, erros=None, avisos=()):
        erros = erros or {}
        resultado = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", VALIDADOR_REAL, *pastas],
            cwd=self.raiz,
            env={**os.environ, "HOME": str(self.casa)},
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(resultado.returncode, int(bool(erros)), resultado.stderr or resultado.stdout)
        self.assertEqual(resultado.stderr, "")
        self.assertCountEqual(
            resultado.stdout.splitlines(),
            [f"{p}: FAIL" if p in erros else f"{p}: ok" for p in pastas]
            + [f"  error: {e}" for mensagens in erros.values() for e in mensagens]
            + [f"  warning: {a}" for a in avisos],
        )

    def test_carregar_como_biblioteca_nao_dispara_a_cli(self):
        with mock.patch.object(sys, "argv", [str(VALIDADOR_REAL)]):
            runpy.run_path(str(VALIDADOR_REAL))
            runpy.run_path(str(VALIDADOR_REAL), run_name="validate")

    def test_documento_ausente_vazio_ou_sem_fechamento(self):
        self.gravar("aberto/SKILL.md", "---\nname: aberto\n")
        self.gravar("adjacente/SKILL.md", "---\n---\n")
        self.gravar("vazio/SKILL.md", "---\n\n---\nname: ignorado\n")
        self.conferir(
            "ausente",
            "aberto",
            "adjacente",
            "vazio",
            erros={
                "ausente": [f"no SKILL.md in {self.raiz / 'ausente'}"],
                "aberto": ["frontmatter is not closed"],
                "adjacente": ["frontmatter is not closed"],
                "vazio": ["frontmatter has no name", "frontmatter has no description"],
            },
        )

    def test_nome_pasta_e_limites_inclusivos(self):
        limite, longo = "a" * 64, "a" * 65
        for nome in (limite, longo, "Invalido"):
            self.gravar(f"{nome}/SKILL.md", SKILL_VALIDA.replace("ola", nome))
        self.gravar("outra/SKILL.md", SKILL_VALIDA)
        self.gravar("ola/SKILL.md", SKILL_VALIDA.replace("description:", "disable-model-invocation: sim\ndescription:"))
        self.conferir(
            limite,
            longo,
            "Invalido",
            "outra",
            "ola",
            erros={
                longo: [f"name '{longo}' must be kebab-case and at most 64 characters"],
                "Invalido": ["name 'Invalido' must be kebab-case and at most 64 characters"],
                "outra": ["name 'ola' differs from the folder 'outra'"],
                "ola": ["disable-model-invocation must be true or false"],
            },
        )

    def test_descricao_multilinha_e_aspas_antes_do_limite(self):
        for marcador in (">-", "|-"):
            with self.subTest(marcador=marcador):
                texto = f"---\nname: 'ola'\ndescription: {marcador}\n  Leia\n  {'x' * 1019}\n---"
                self.gravar("ola/SKILL.md", texto)
                self.conferir("ola")
                self.gravar("ola/SKILL.md", texto.replace("Leia", "Leiam"))
                self.conferir("ola", erros={"ola": ["description is 1025 characters (limit 1024)"]})

    def test_so_aspas_em_par_delimitam_o_valor(self):
        for valor in ('""', "''", "|", ">-"):
            with self.subTest(valor=valor):
                self.gravar("ola/SKILL.md", f"---\nname: ola\ndescription: {valor}\n---")
                self.conferir("ola", erros={"ola": ["frontmatter has no description"]})
        for nome in ("'ola", "ola'", "'!", "'"):
            with self.subTest(nome=nome):
                self.gravar("ola/SKILL.md", SKILL_VALIDA.replace("name: ola", f"name: {nome}"))
                self.conferir("ola", erros={"ola": [f"name {nome!r} must be kebab-case and at most 64 characters"]})

    def test_arquivo_relativo_ao_documento_e_script_relativo_a_skill(self):
        self.gravar("ola/SKILL.md", SKILL_VALIDA)
        self.gravar("ola/references/detalhe.md", "[guia](guia.md#uso) e `scripts/ler.py`")
        self.gravar("ola/scripts/ler.py", "")
        self.conferir("ola", erros={"ola": ["references/detalhe.md points at guia.md, which does not exist"]})
        self.gravar("ola/references/guia.md", "[voltar](../SKILL.md)")
        self.conferir("ola")

    def test_citacao_distingue_skill_ausente_de_arquivo_ausente_e_respeita_precedencia(self):
        self.gravar("casa/.agents/skills/base/SKILL.md", "")
        self.gravar(".agents/skills/base/guia.md", "")
        self.gravar("casa/.pi/agent/skills/extra/uso.md", "")
        citacoes = "~/.agents/skills/base/guia.md e $HOME/.pi/agent/skills/extra/uso.md"
        self.gravar("ola/SKILL.md", SKILL_VALIDA + citacoes + " e ~/.agents/skills/falta")
        self.conferir(
            "ola",
            erros={
                "ola": [
                    "SKILL.md cites skill 'falta', which is not installed",
                    "SKILL.md cites base/guia.md, which does not exist",
                ]
            },
        )
        self.gravar("casa/.agents/skills/base/guia.md", "")
        self.gravar("ola/SKILL.md", SKILL_VALIDA + citacoes)
        self.conferir("ola")

    def test_tamanho_da_skill_e_sumario_apenas_para_referencias_longas(self):
        self.gravar("ola/references/curta.md", "linha\n")
        self.gravar("ola/references/limite.md", "linha\n" * 300)
        self.gravar("ola/references/longa.md", "linha\n" * 301)
        self.gravar("ola/references/indice.md", "## Table of Contents\n" + "linha\n" * 300)
        aviso = "references/longa.md has 301 lines and no table of contents"
        texto = SKILL_VALIDA + "\n" * (499 - SKILL_VALIDA.count("\n"))
        self.gravar("ola/SKILL.md", texto)
        self.conferir("ola", avisos=[aviso])
        self.gravar("ola/SKILL.md", texto + "\n")
        self.conferir(
            "ola", avisos=[aviso, "SKILL.md has 501 lines (aim under 500; move branch material to a reference file)"]
        )

    def test_ferramentas_ausentes_avisam_sem_reprovar_e_ignoram_scripts(self):
        self.gravar("ola/SKILL.md", SKILL_VALIDA + "Task tool")
        for extensao in ("py", "sh", "txt"):
            self.gravar(f"ola/scripts/exemplo.{extensao}", "AskQuestion")
        self.conferir(
            "ola",
            avisos=[
                'SKILL.md: "Task tool": the Task tool does not exist in Pi',
                'scripts/exemplo.txt: "AskQuestion": AskQuestion does not exist in Pi; ask in chat',
            ],
        )


if __name__ == "__main__":
    unittest.main()
