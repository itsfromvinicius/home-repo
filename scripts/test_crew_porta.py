import os
import subprocess
import unittest
from unittest import mock

from scripts import crew, crew_pasta
from scripts.fabrica.test_agente import LISTAS_RUINS
from scripts.freios import github_api
from scripts.freios.caminhos_do_repo import ler_lista

SHA = "c48322ea675c5b02f3ab1cc59467dc8a67de1c9b"
SLUG = "itsfromvinicius/home-repo"
CORPO = "**Door:** two-way\n\n- **Atenção:** MÉDIA\n- **Categoria:** recurso\n\nVoltar: git revert.\n\nSem issue\n"
REGISTRO = "Veredito: CLEAN\nHead: %s\nAutor: home-a\nRevisor: home-b\nRisco: BAIXA\nPorta: two-way\n" % SHA


def bruto(*caminhos, modo="100644"):
    return "".join(":100644 %s %s %s M\0%s\0" % (modo, "a" * 40, "b" * 40, caminho) for caminho in caminhos)


def pr(porta=None, **troca):
    base = dict(
        corpo=CORPO,
        registros=[REGISTRO],
        head=SHA,
        arquivos=["scripts/coletor/temas.py"],
        autor="dono",
        criada="2026-12-26T10:00:00Z",
        base="main",
    )
    if porta is not None:
        base["corpo"] = CORPO.replace("**Door:** two-way", porta)
    return dict(base, **troca)


class Porta(unittest.TestCase):
    def setUp(self):
        self.porta = crew.module("crew_porta")

    def motivos(self, dados, slug=SLUG, head=SHA, cru=None):
        return self.porta.motivos(
            dict(slug=slug, head=head), dados, bruto("scripts/coletor/temas.py") if cru is None else cru
        )

    def test_ida_e_volta_confirmada_pelo_revisor_passa(self):
        for linha in (
            "**Door:** two-way",
            "**Door:** two-way\n**Door:** two-way",
            "- **Door:** Two-way",
            "Door: ida e volta",
            "**Door:** two-way: git revert basta",
        ):
            with self.subTest(linha):
                self.assertEqual(self.motivos(pr(linha)), [])

    def test_cada_falta_sozinha_segura_a_pr(self):
        casos = {
            "one-way": (pr("**Door:** one-way"), "sem volta"),
            "explicação que nega": (pr("**Door:** two-way: post publicado não dá para desfazer"), "tem ressalva"),
            "nega em outra linha": (pr(corpo=CORPO + "\nIsto é sem volta.\n"), "em outra linha"),
            "sem Door": (pr(""), "preencha a linha Door:"),
            "portas diferentes": (pr("**Door:** two-way\n**Door:** one-way"), "use o mesmo valor"),
            "Door só em citação": (pr("> **Door:** two-way"), "preencha a linha Door:"),
            "revisor calado": (pr(registros=[REGISTRO.replace("Porta: two-way\n", "")]), "revisor não confirmou"),
            "um revisor discorda": (
                pr(registros=[REGISTRO, REGISTRO.replace("Porta: two-way", "Porta: one-way")]),
                "revisor não confirmou",
            ),
            "revisor com ressalva": (
                pr(registros=[REGISTRO.replace("Porta: two-way", "Porta: two-way, menos o envio")]),
                "revisor não confirmou",
            ),
            "lista vazia": (pr(), "vazia ou cortada", ""),
            "link simbólico": (pr(), "link simbólico", bruto("a.md", modo="120000")),
            "outra base": (pr(base="pi/outra"), "direto na main"),
            "registro reprovado": (pr(corpo=CORPO.replace("Sem issue", "")), "não vale para o head"),
        }
        for nome, (dados, motivo, *cru) in casos.items():
            with self.subTest(nome):
                achados = self.motivos(dados, cru=cru[0] if cru else None)
                self.assertIn(motivo, "; ".join(achados))
                self.assertLessEqual(len(achados), 2 if nome == "link simbólico" else 1, achados)

    def test_trava_segredo_licenca_e_codigo_que_publica_sobem(self):
        for caminho in (
            "scripts/freios/x.py",
            "scripts/fabrica/porta.py",
            ".github/workflows/x.yml",
            "scripts/crew_porta.py",
            "scripts/crew_chefes_sono.py",
            "scripts/crew.py",
            ".pi/extensions/crew-trava.ts",
            "repos.json",
            "AGENTS.md",
            "scripts/coletor/x_conta.py",
            "scripts/crew_mesclar.py",
            ".env",
            "scripts/posts_x/api.py",
            "scripts/video/publicar/envio.py",
            ".sandcastle/x",
            "LICENSE",
        ):
            with self.subTest(caminho):
                self.assertIn(caminho, "; ".join(self.porta.travas(SLUG, bruto("a.py", caminho))))
        self.assertEqual(self.porta.travas(SLUG, bruto("docs/video/roteiro.md", "scripts/coletor/temas.py")), [])

    def test_a_lista_do_repo_segura_a_pr_que_o_minimo_deixaria_passar(self):
        do_repo = ("scripts/coletor/temas.py",)
        dados = dict(pr(), sensiveis_do_repo=do_repo)
        self.assertIn("mexe em arquivo protegido: scripts/coletor/temas.py", self.motivos(dados))

    def test_lista_do_repo_ilegivel_segura_a_pr_e_diz_por_que(self):
        travas = self.porta.travas(SLUG, bruto("docs/a.md"), ler_lista("{"))
        self.assertEqual(len(travas), 1, travas)
        self.assertIn(
            "mexe em arquivo protegido: docs/a.md (.github/caminhos-sensiveis.json da base não se lê", travas[0]
        )

    def test_lista_vazia_ou_cortada_nao_entra_na_fila(self):
        for nome, ruim in LISTAS_RUINS.items():
            with self.subTest(nome):
                self.assertEqual(self.motivos(pr(), cru=ruim), ["a lista de mudanças veio vazia ou cortada"])
                self.assertEqual(len(self.porta.travas("outro/repo", ruim)), 2)

    def test_link_e_submodulo_em_qualquer_lado_dao_os_dois_motivos(self):
        for modo in ("120000", "160000"):
            novo = bruto("docs/a", modo=modo)
            for cru in (novo, novo.replace(":100644 %s" % modo, ":%s 100644" % modo)):
                with self.subTest(cru[:14]):
                    self.assertEqual(
                        self.porta.travas(SLUG, cru),
                        ["mexe em link simbólico ou submódulo: docs/a", "mexe em arquivo protegido: docs/a"],
                    )

    def test_a_fila_le_a_lista_uma_vez_so(self):
        agente = self.porta.fabrica()[0]
        with mock.patch.object(agente, "CABECALHO", wraps=agente.CABECALHO) as cabecalho:
            self.porta.travas(SLUG, bruto("docs/a.md"))
        self.assertEqual(cabecalho.fullmatch.call_count, 1)

    def test_commit_diferente_do_conferido_nao_passa(self):
        self.assertIn("não é o commit", self.motivos(pr(), head="a" * 40)[0])

    def test_repo_que_publica_da_main_nunca_passa(self):
        for slug in ("itsfromvinicius/PerpetualMiner", "itsfromvinicius/perpetualminer-site", "outro/home-repo"):
            with self.subTest(slug):
                self.assertIn("não publicam", "; ".join(self.motivos(pr(), slug=slug)))

    def test_a_recusa_diz_o_que_faltou_e_nao_ler_e_diferente_de_recusar(self):
        ficha = dict(pr=SLUG + "#7", slug=SLUG, numero=7, head=SHA)
        with mock.patch.object(self.porta, "mudancas_cruas", return_value=bruto("a.py")):
            with mock.patch.object(github_api, "ler_pr", return_value=pr()):
                self.assertIsNone(self.porta.recusa(ficha))
                self.porta.conferir(ficha)
            with mock.patch.object(github_api, "ler_pr", return_value=pr("**Door:** one-way")):
                self.assertIn("SEM VOLTA %s#7" % SLUG, self.porta.recusa(ficha))
                self.assertRaisesRegex(crew.Fail, "sem volta", self.porta.conferir, ficha)
            with mock.patch.object(github_api, "ler_pr", side_effect=github_api.ErroDoGitHub("503")):
                self.assertRaisesRegex(crew.Fail, "não li a PR", self.porta.recusa, ficha)
        with (
            mock.patch.object(github_api, "ler_pr", return_value=pr()),
            mock.patch.object(self.porta, "mudancas_cruas", side_effect=OSError("git fetch")),
        ):
            self.assertRaisesRegex(crew.Fail, "não li a PR", self.porta.recusa, ficha)


class MudancasCruas(unittest.TestCase):
    def setUp(self):
        self.porta = crew.module("crew_porta")
        pasta = crew_pasta.pasta_temporaria(self, "crew-porta-")
        crew_pasta.ambiente_isolado(self)
        crew_pasta.sem_manutencao_do_git(pasta)
        self.origem, self.copia = os.path.join(pasta, "origem"), os.path.join(pasta, "copia")
        self.git(pasta, "init", "-q", "-b", "main", self.origem)
        self.git(self.origem, "config", "uploadpack.allowAnySHA1InWant", "true")
        self.commit("scripts/freios/x.py", "a = 1\n" * 20)
        self.git(pasta, "clone", "-q", self.origem, self.copia)

    def git(self, pasta, *args):
        quem = dict(
            os.environ, **{"GIT_%s_%s" % (q, c): "a@b.c" for q in ("AUTHOR", "COMMITTER") for c in ("NAME", "EMAIL")}
        )
        return subprocess.run(
            ["git", "-C", pasta, *args], check=True, capture_output=True, text=True, env=quem
        ).stdout.strip()

    def commit(self, caminho, texto):
        inteiro = os.path.join(self.origem, caminho)
        os.makedirs(os.path.dirname(inteiro), exist_ok=True)
        crew.write_text(inteiro, texto)
        self.git(self.origem, "add", "-A")
        self.git(self.origem, "commit", "-qm", "x", "--no-verify")
        return self.git(self.origem, "rev-parse", "HEAD")

    def test_le_do_git_so_o_que_a_pr_muda_com_o_nome_antigo_do_arquivo_movido(self):
        self.git(self.origem, "checkout", "-qb", "pr")
        os.rename(os.path.join(self.origem, "scripts/freios/x.py"), os.path.join(self.origem, "scripts/solto.py"))
        head = self.commit("docs/a.md", "a\n")
        self.git(self.origem, "checkout", "-q", "main")
        self.commit("docs/da-main.md", "b\n")
        with mock.patch.object(crew, "ROOT", self.copia):
            cru = self.porta.mudancas_cruas(head)
            self.assertRaises(OSError, self.porta.mudancas_cruas, "f" * 40)
        self.assertEqual(sorted(cru.split("\0")[1::2]), ["docs/a.md", "scripts/freios/x.py", "scripts/solto.py"])
        self.assertIn("scripts/freios/x.py", "; ".join(self.porta.travas(SLUG, cru)))
