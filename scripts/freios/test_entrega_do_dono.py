import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.freios.entrega_do_dono import faltas_da_entrega
from scripts.freios.registro_da_pr import conferir, pr_lida

CAMPOS = ("Frase: «pode colocar»", "Origem: mac:~/Downloads/nova", "Quando: 2026-12-26T20:30:00+01:00")
SKILL = ".agents/skills/nova/SKILL.md"
LINK = ".claude/skills/nova"
CERTO = {SKILL: "# Nova\n", LINK: Path("../../.agents/skills/nova")}


class Entrega(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.raiz = Path(temporaria.name)
        self.git("init", "-q", "-b", "main")
        self.base = self.guardar({"docs/velho.md": "velho\n", "docs/outro.md": "outro\n"})
        self.git("update-ref", "refs/remotes/origin/main", self.base)

    def git(self, *comando):
        identidade = ("-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "core.hooksPath=/dev/null")
        return subprocess.run(["git", *identidade, *comando], cwd=self.raiz, capture_output=True, text=True, check=True).stdout.strip()

    def guardar(self, arquivos):
        for caminho, conteudo in arquivos.items():
            alvo = self.raiz / caminho
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(conteudo, Path):
                os.symlink(conteudo, alvo)
            elif conteudo is None:
                alvo.unlink()
            else:
                alvo.write_text(conteudo, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def corpo(self, arquivos, campos=CAMPOS):
        somas = {c: hashlib.sha256(t.encode()).hexdigest() for c, t in arquivos.items() if isinstance(t, str)}
        tabela = [f"| `{caminho}` | `{'0' * 64}` | `{soma}` | nada |" for caminho, soma in somas.items()]
        return "\n".join(["## Entrega do dono", "", *campos, "", *tabela, "", "## Merge Danger", "", "Atenção: ALTA", "", "Categoria: recurso", "", "Sem issue", ""])

    def faltas(self, arquivos, corpo=None):
        return faltas_da_entrega(self.corpo(arquivos) if corpo is None else corpo, "main", self.guardar(arquivos), str(self.raiz))

    def test_skill_nova_com_o_atalho_passa(self):
        self.assertEqual(self.faltas(CERTO), [])

    def test_sem_a_secao_vale_o_caminho_normal(self):
        self.assertIsNone(self.faltas(CERTO, "## Summary\n\nEntrega do dono\n"))
        self.assertIsNone(faltas_da_entrega("```\n## Entrega do dono\n```\n", "main", self.git("rev-parse", "HEAD"), str(self.raiz)))

    def test_falta_de_cada_campo_reprova(self):
        head = self.guardar(CERTO)
        for campo in CAMPOS:
            corpo = self.corpo(CERTO, [c for c in CAMPOS if c != campo])
            with self.subTest(campo):
                self.assertIn(campo.split(":")[0], faltas_da_entrega(corpo, "main", head, str(self.raiz))[0])

    def test_arquivo_alterado_depois_do_rastro_reprova(self):
        self.assertIn("sha256", self.faltas({**CERTO, SKILL: "# Outra\n"}, self.corpo(CERTO))[0])

    def test_arquivo_a_mais_reprova(self):
        self.assertIn("docs/extra.md", self.faltas({**CERTO, "docs/extra.md": "x\n"}, self.corpo(CERTO))[0])

    def test_mudar_apagar_ou_renomear_o_que_ja_existe_reprova(self):
        for mudanca in ({"docs/velho.md": "novo\n"}, {"docs/velho.md": None, "docs/renomeado.md": "velho\n"}):
            with self.subTest(mudanca):
                self.git("switch", "-q", "--detach", self.base)
                self.assertIn("já existia", " ".join(self.faltas(mudanca)))

    def test_pasta_fora_da_lista_e_regra_de_agente_reprovam(self):
        for caminho in ("scripts/x.py", ".github/workflows/x.yml", ".pi/x.ts", "docs/video/AGENTS.md", "docs/CLAUDE.local.md", "docs/x.py", ".claude/skills/x/SKILL.md", ".githooks/x"):
            with self.subTest(caminho):
                self.git("switch", "-q", "--detach", self.base)
                self.assertIn(caminho, " ".join(self.faltas({caminho: "x\n"})))

    def test_atalho_para_outro_lugar_reprova(self):
        self.assertIn("atalho", self.faltas({**CERTO, LINK: Path("/etc")})[0])
        self.git("switch", "-q", "--detach", self.base)
        self.assertIn("docs/a.md", " ".join(self.faltas({"docs/a.md": Path("/etc/passwd")})))

    def test_historia_cruzada_que_desfaz_a_main_reprova(self):
        self.guardar({"scripts/trava.py": "FRACA = 1\n"})
        self.git("switch", "-q", "-c", "ramo")
        lado = self.guardar({"docs/lado.md": "lado\n"})
        self.git("switch", "-q", "main")
        forte = self.guardar({"scripts/trava.py": "FORTE = 1\n"})
        self.git("merge", "-q", "--no-ff", "-m", "m", lado)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("switch", "-q", "ramo")
        self.git("merge", "-q", "-s", "ours", "-m", "m", forte)
        self.assertEqual(len(self.git("merge-base", "--all", "origin/main", "HEAD").split()), 2)
        self.assertIn("um commit só", " ".join(self.faltas({"docs/novo.md": "novo\n"})))

    def test_dois_commits_ou_merge_no_head_reprovam(self):
        self.guardar({"scripts/x.py": "x\n"})
        self.assertIn("um commit só", " ".join(self.faltas(CERTO)))
        self.git("switch", "-q", "--detach", self.base)
        self.git("merge", "-q", "--no-ff", "-m", "m", "main")
        self.assertIn("um commit só", " ".join(faltas_da_entrega(self.corpo(CERTO), "main", self.git("rev-parse", "HEAD"), str(self.raiz))))

    def test_a_main_que_andou_depois_nao_atrapalha(self):
        head = self.guardar(CERTO)
        self.git("switch", "-q", "--detach", self.base)
        self.git("update-ref", "refs/remotes/origin/main", self.guardar({"docs/velho.md": "andou\n"}))
        self.assertEqual(faltas_da_entrega(self.corpo(CERTO), "main", head, str(self.raiz)), [])

    def lida(self, arquivos, registros=()):
        head = self.guardar(arquivos)
        return pr_lida({"corpo": self.corpo(CERTO), "head": head, "base": "main", "registros": list(registros), "arquivos": list(arquivos)}, "dono/repo", str(self.raiz))

    def test_o_registro_dispensa_o_revisor_so_na_entrega_certa(self):
        self.assertEqual(conferir(self.lida(CERTO))[0], True)
        self.git("switch", "-q", "--detach", self.base)
        self.assertEqual(conferir(self.lida({"scripts/x.py": "x\n"}))[0], False)

    def test_revisor_que_reprova_o_head_vence_a_entrega(self):
        pr = self.lida(CERTO)
        pr.registros = [f"Veredito: FINDINGS\n\nHead: {pr.head}\n"]
        ok, mensagem = conferir(pr)
        self.assertFalse(ok)
        self.assertIn("reprovou este head", mensagem)


if __name__ == "__main__":
    unittest.main()
