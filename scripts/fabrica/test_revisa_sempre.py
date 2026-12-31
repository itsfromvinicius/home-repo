import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada
from scripts.fabrica.test_fluxos_dos_agentes import jobs

REPO = "dono/repo"
REAIS = {
    1195: (
        "docs/agents/sugestoes-x-neon.md",
        "scripts/coletor/rascunhos_x.py",
        "scripts/coletor/sugestoes_x.py",
        "scripts/coletor/sugestoes_x_checks.py",
        "scripts/coletor/test_leitor_vps_dados.py",
        "scripts/coletor/test_sugestoes_x.py",
        "scripts/coletor/test_teto_autor_x.py",
        "scripts/mutar/equivalentes.json",
    ),
    1189: (
        "docs/agents/responder-contribuicao.md",
        "scripts/posts_x/responder.py",
        "scripts/posts_x/responder_contribuicao.py",
        "scripts/posts_x/telas/responder-lista.mjs",
        "scripts/posts_x/telas/responder.mjs",
        "scripts/posts_x/telas/responder.test.cjs",
        "scripts/posts_x/test_responder_contribuicao.py",
        "scripts/posts_x/test_tela_responderam.py",
    ),
    1275: (
        "docs/agents/selecao-de-ideias.md",
        "scripts/mutar/equivalentes.json",
        "scripts/posts_x/ideias_hoje.py",
        "scripts/posts_x/resultado.py",
        "scripts/posts_x/telas/outras.css",
        "scripts/posts_x/telas/outras.mjs",
        "scripts/posts_x/telas/outras.test.cjs",
        "scripts/posts_x/test_resultado.py",
    ),
}
SINTETICA = (
    ".github/workflows/agent-review.yml",
    ".sandcastle/agent-workflows/review/prompt.md",
)


class RevisaSempre(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.git("init", "-qb", "main")
        for chave, valor in (
            ("user.name", "t"),
            ("user.email", "t@example.com"),
            ("core.hooksPath", "/dev/null"),
        ):
            self.git("config", chave, valor)
        self.escrever("README.md", ".github/workflows/agent-review.yml")
        self.base = self.gravar()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.pasta, text=True).strip()

    def escrever(self, *nomes, texto="base"):
        for nome in nomes:
            arquivo = self.pasta / nome
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text(texto, encoding="utf-8")

    def gravar(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def proposta(self, *nomes):
        self.git("checkout", "-qB", "proposta", "main")
        self.escrever(*nomes, texto="proposta")
        return self.pedir(nomes, self.gravar())

    def pedir(self, nomes, ponta, pedido="agent:review", **atual):
        self.git("checkout", "-q", "main")
        pr = {
            "number": 7,
            "user": {"login": "dono"},
            "base": {"sha": self.base},
            "head": {"sha": ponta, "ref": "pi/x", "repo": {"full_name": REPO}},
        }
        with (
            mock.patch.object(entrada, "gh", return_value={**pr, "changed_files": len(nomes), **atual}),
            mock.patch.object(entrada, "paginas", return_value=[{"filename": nome} for nome in nomes]),
            mock.patch.object(entrada, "revisada", return_value=False),
            mock.patch.object(entrada, "PASTA", self.pasta / ".github/workflows"),
        ):
            return entrada.resultado({"pull_request": pr, "label": {"name": pedido}}, REPO, None)

    def test_replay_das_prs_recusadas(self):
        for numero, nomes in {**REAIS, "sintética": SINTETICA}.items():
            with self.subTest(pr=numero):
                self.assertEqual("liberado=sim\nprotegida=sim", self.proposta(*nomes))

    def test_conserto_automatico_so_recusa_a_propria_fabrica(self):
        for numero, nomes in {**REAIS, "mutação": ["scripts/mutar/ordem.py"]}.items():
            with self.subTest(pr=numero):
                self.assertEqual("liberado=sim", self.pedir(nomes, self.base, "agent:implement"))
        for nome in (*SINTETICA, "scripts/fabrica/entrada.py"):
            with self.subTest(nome=nome):
                self.assertIn("motivo=", self.pedir([nome], self.base, "agent:implement"))

    def test_arquivo_comum_continua_podendo_ser_corrigido(self):
        self.assertEqual("liberado=sim", self.proposta("scripts/a.py", "docs/b.md"))

    def test_nome_antigo_link_e_nome_estranho_so_leitura(self):
        self.escrever("docs/agents/a.md", texto="igual\n" * 20)
        self.base = self.gravar()
        self.git("checkout", "-qb", "move")
        self.git("mv", "docs/agents/a.md", "docs/a.md")
        self.assertIn("protegida=sim", self.pedir(["docs/a.md"], self.gravar()))
        self.git("checkout", "-qb", "link", "main")
        (self.pasta / "scripts").mkdir()
        (self.pasta / "scripts/a.py").symlink_to("/proc/self/environ")
        self.assertIn("protegida=sim", self.pedir(["scripts/a.py"], self.gravar()))
        self.git("checkout", "-qb", "bytes", "main")
        Path(str(self.pasta) + "/\udcff.md").write_text("x", encoding="utf-8")
        self.assertEqual("liberado=sim\nprotegida=sim", self.pedir(["x"], self.gravar()))

    def test_link_em_qualquer_posicao_entre_varios_arquivos(self):
        nomes = [f"docs/{letra}.md" for letra in "abcd"]
        for nome in nomes:
            with self.subTest(link=nome):
                self.git("checkout", "-qB", "links", "main")
                self.escrever(*nomes)
                (self.pasta / nome).unlink()
                (self.pasta / nome).symlink_to("/proc/self/environ")
                self.assertEqual("liberado=sim\nprotegida=sim", self.pedir(nomes, self.gravar()))

    def test_nome_de_arquivo_nao_se_passa_por_modo_de_link(self):
        self.assertEqual("liberado=sim", self.proposta("docs/a 120000 b.md", "docs/c 120000 d.md"))

    def test_diff_sai_da_raiz_mesmo_com_caminho_relativo_no_git(self):
        self.git("config", "diff.relative", "true")
        self.assertEqual("liberado=sim", self.proposta("docs/a.md", "docs/b.md", "scripts/c.py"))

    def test_rascunho_e_implementacao_liberam_o_crew_cada_um_sozinho(self):
        self.git("checkout", "-qb", "crew", "main")
        self.escrever("scripts/crew.py")
        ponta = self.gravar()
        self.git("checkout", "-q", "main")
        corpo = f"Built unattended by [this run](https://github.com/{REPO}/actions/runs/99)."
        origem = {"path": ".github/workflows/agent-implement.yml", "event": "issues"}
        for rascunho, ramo, esperado in (
            (False, "pi/x", True),
            (True, "pi/x", False),
            (False, "agent/issue-7-99", False),
        ):
            head = {"sha": ponta, "ref": ramo, "repo": {"full_name": REPO}}
            with (
                self.subTest(rascunho=rascunho, ramo=ramo),
                mock.patch.object(entrada, "PASTA", self.pasta / ".github/workflows"),
                mock.patch.object(entrada, "gh", return_value=origem),
            ):
                self.assertIs(esperado, entrada.protegida(REPO, {"draft": rascunho, "body": corpo, "head": head}))

    def test_so_conserto_confere_arquivos_e_so_revisao_marca_protegida(self):
        self.git("checkout", "-qb", "fabrica", "main")
        self.escrever(*SINTETICA, texto="proposta")
        ponta = self.gravar()
        for pedido in ("agent:explore", "agent:spec"):
            with self.subTest(pedido=pedido):
                self.assertEqual("liberado=sim", self.pedir(SINTETICA, ponta, pedido))

    def test_pr_da_fabrica_que_o_revisor_pode_editar_tambem_e_medida(self):
        self.git("checkout", "-qb", "editavel", "main")
        self.escrever("scripts/fabrica/x.py")
        self.assertEqual("liberado=sim\nmedir=sim", self.pedir(["scripts/fabrica/x.py"], self.gravar()))

    def test_sem_diff_legivel_revisa_so_lendo(self):
        self.assertEqual("liberado=sim\nprotegida=sim", self.pedir(["scripts/a.py"], "f" * 40))

    def test_as_travas_que_nao_sao_de_arquivo_ficam(self):
        head = self.git("rev-parse", "HEAD")
        self.assertIn("mudou depois", self.pedir(["docs/a.md"], head, head={"sha": "outro"}))
        self.assertIn(
            "bloqueada",
            self.pedir(["docs/a.md"], head, labels=[{"name": "agent:blocked"}]),
        )

    def test_conserto_continua_recusando_a_fabrica(self):
        for nome in (*SINTETICA, "scripts/freios/x.py", "AGENTS.md"):
            with self.subTest(nome=nome):
                self.assertIn("motivo=", self.pedir([nome], self.base, "agent:implement"))


class SoLeitura(unittest.TestCase):
    def setUp(self):
        self.partes = jobs("review")[1]

    def test_o_aviso_chega_a_todos_os_jobs(self):
        self.assertIn("protegida: ${{ steps.liberar.outputs.protegida }}", self.partes["liberar"])
        for nome in ("review", "publish"):
            self.assertIn(
                "PROTEGIDA: ${{ needs.liberar.outputs.protegida || 'nao' }}",
                self.partes[nome],
            )

    def test_publicador_recusa_commit_em_pr_protegida(self):
        passo = self.partes["publish"].split("- name: Check the reviewer's work")[1].split("- name:")[0]
        codigo = "\n".join(linha.strip() for linha in passo.split("run: |\n")[1].splitlines())
        trava = codigo[codigo.index('if [ "$PROTEGIDA"') : codigo.index("status=0")]
        self.assertLess(codigo.index(trava), codigo.index("entrega receber"))
        with tempfile.TemporaryDirectory() as pasta:
            trava = trava.replace("/tmp/delivery", pasta)
            for tem_commit, protegida, saida in (
                (0, "sim", 0),
                (1, "nao", 0),
                (1, "sim", 1),
            ):
                if tem_commit:
                    (Path(pasta) / "commits.bundle").write_text("x", encoding="utf-8")
                feito = subprocess.run(
                    ["bash", "-ec", trava],
                    env={"PROTEGIDA": protegida},
                    capture_output=True,
                )
                self.assertEqual(saida, feito.returncode, (tem_commit, protegida))

    def test_parecer_da_pr_protegida_segue_para_o_laco_e_ela_e_medida(self):
        falhou = self.partes["finish"].split("FAILED:")[1].split("\n")[0]
        self.assertNotIn("protegida", falhou)
        for saida in ("protegida", "medir"):
            self.assertIn(f"needs.liberar.outputs.{saida} == 'sim'", self.partes["mutacao"])
            self.assertIn(f"steps.liberar.outputs.{saida} }}}}", self.partes["liberar"])
        self.assertIn("uses: ./.github/workflows/mutacao-protegida.yml", self.partes["mutacao"])
        parecer = self.partes["publish"].split("- name: Post the verdict")[1].split("- name:")[0]
        self.assertNotIn("**Falta:** o chief", parecer)


if __name__ == "__main__":
    unittest.main()
