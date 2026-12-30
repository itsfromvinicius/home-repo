import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.fabrica import porta
from scripts.fabrica.test_agente import LISTAS_RUINS

REPO = "itsfromvinicius/home-repo"
CORPO = "## Merge Danger\n\n**Door:** Two-way.\n\nReverter o commit desfaz.\n\n**Atenção:** BAIXA\n"
CONFIRMA = {
    "qual": "ida_e_volta",
    "motivo": "reverter basta",
    "muda_dado_gravado": False,
    "efeito_para_fora": False,
    "publica_ou_apaga_na_conta": False,
    "mexe_em_segredo_ou_login": False,
    "afrouxa_trava_ou_freio": False,
    "revert_basta": True,
}


def bruto(*mudancas, modo="100644"):
    return "".join(f":100644 {modo} {'a' * 40} {'b' * 40} {estado}\0{caminho}\0" for estado, caminho in mudancas)


BOA = bruto(("M", "scripts/video/cor.py"))


class Porta(unittest.TestCase):
    def decidir(self, mudou=BOA, corpo=CORPO, revisor=CONFIRMA, **resto):
        return porta.decidir(porta.Pedido(resto.get("repo", REPO), mudou, corpo, revisor, resto.get("base", "main")))

    def presa(self, **args):
        saida, motivos = self.decidir(**args)
        self.assertEqual(saida, porta.SEM_VOLTA)
        return " | ".join(motivos)

    def test_autor_e_revisor_dizem_ida_e_volta(self):
        for caminho in (
            "scripts/video/cor.py",
            "scripts/crew_prs.py",
            "docs/adr/a.md",
            "package.json",
            "scripts/coletor/__main__.py",
            "scripts/video/tokenizar.py",
        ):
            for estado in "AMD":
                self.assertEqual(self.decidir(bruto((estado, caminho))), (porta.IDA_E_VOLTA, []))

    def test_o_revisor_que_discorda_ou_nao_sabe_prende(self):
        for qual in ("sem_volta", "nao_sei"):
            self.assertIn("não confirma", self.presa(revisor={**CONFIRMA, "qual": qual}))

    def test_o_revisor_que_se_contradiz_prende(self):
        for campo in porta.SIM_OU_NAO:
            with self.subTest(campo=campo):
                self.assertIn("mas aponta", self.presa(revisor={**CONFIRMA, campo: not CONFIRMA[campo]}))

    def test_one_way_vai_ao_dono(self):
        for dita in ("one-way", "One-way: mexe em x", "sem volta"):
            self.assertIn("o autor diz", self.presa(corpo=f"**Door:** {dita}"))

    def test_sem_linha_limpa_pede_ao_autor_e_nao_ao_dono(self):
        for corpo in (
            "",
            "nada",
            "Door:",
            "Door: two-way ou one-way",
            "Door: one-way, não two-way",
            "Door: two-wayish",
            "Door: não é two-way",
            "Door: duas vias",
            "Door: `git revert`",
            "Door: two-way\nDoor:",
            "Door: two-way\nDoor: TWO-WAY",
            "Door: two-way\nDoor: one-way",
            "Door: twо-way",
            "    Door: two-way",
            "\tDoor: two-way",
            "> Door: two-way",
            "```\nDoor: two-way\n```",
            "<!-- Door: two-way -->",
            "Door: two-way\nPorta: sem volta",
            "Door: two-way\n\nO envio é one-way.",
            "Door: two-way\n\n| Door | one-way |",
        ):
            with self.subTest(corpo=corpo):
                saida, motivos = self.decidir(corpo=corpo)
                self.assertEqual(saida, porta.SEM_LINHA)
                self.assertEqual(len(motivos), 1)

    def test_a_linha_da_skill_vale_com_a_explicacao_na_linha_ou_embaixo(self):
        for corpo in (
            "**Door:** two-way\n\nReverter basta.",
            "- **Door:** two-way",
            "- **Door:** two-way\n**Door:** two-way",
            "Door: ida e volta",
            "Door: `two-way`",
            "**Door:** two-way.",
            "**Door:** two-way: git revert basta",
            "Door: two-way\n\nO post é irreversível.",
            "**Door:** two-way: um revert basta.",
            "**Door:** two-way. `git revert` basta.",
            "Door: two-way: reverter o commit desfaz tudo",
            "Door: ida e volta: desligar basta",
            "**Door:** two-way: um revert basta. Sem dado migrado nem efeito fora do repo.",
            "**Door:** two-way: um revert basta. Só arquivos novos, sem dado migrado nem efeito fora do repo.",
            "Door: two-way: a git revert is enough",
            "Door: two-way: git revert undoes everything",
        ):
            with self.subTest(corpo=corpo):
                self.assertEqual(self.decidir(corpo=corpo), (porta.IDA_E_VOLTA, []))

    def test_explicacao_fora_da_forma_conhecida_pede_a_linha_ao_autor(self):
        for resto in (
            ": reverter volta à #498",
            ": git revert e recarregar a sessão",
            ": reverter o commit desfaz tudo; as marcas ficam",
            ": revert basta, o envio segue",
            ": dá para reverter",
            ": o revert ajuda",
            ": revert basta. O resto vai embaixo",
            ": quem reverter que se vire",
            "? pode ser",
            " (git revert)",
            ", git revert",
            ": qualquer coisa",
            ". O merge só mostra; publicar é à parte.",
            " git revert",
        ):
            with self.subTest(resto=resto):
                saida, motivos = self.decidir(corpo=f"**Door:** two-way{resto}")
                self.assertEqual(saida, porta.SEM_LINHA)
                self.assertIn("só vale o fim da linha", motivos[0])

    def test_traco_parecido_conta_como_hifen(self):
        for traco in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
            with self.subTest(traco=traco):
                self.assertIn("o autor diz", self.presa(corpo=f"**Door:** one{traco}way"))
                self.assertEqual(self.decidir(corpo=f"Door: two-way\n\nO envio é one{traco}way.")[0], porta.SEM_LINHA)

    def test_ressalva_com_a_forma_conhecida_espera_o_dono(self):
        for resto in (
            "sem como reverter",
            "difícil reverter",
            "revert, fora o envio",
            "revert won\u2019t undo the post",
            "revert can\u2019t undo it",
            "sem jeito de reverter",
            "revert is hard",
            "without a revert",
            "no way to revert",
            "reverter custoso",
            "revert basta, tirando o post",
            "revert só se ninguém leu",
            "revert basta quase sempre",
            "depende do revert",
            "git revert, but posts go out",
            "git revert, posts stay",
            "revert, o post não é desfeito",
            "revert, except the data",
            "revert unless it was sent",
            "a post can't be reverted",
            "do not revert",
            "revert is partial",
            "reverter, embora o envio fique",
            "revert basta, apesar do dado gravado",
            "revert, com exceção do envio",
            "reverter, no entanto o token muda",
            "não é possível reverter o post",
            "não há como desfazer; reverter",
            "não pode ser desfeito com revert",
            "impossível reverter o envio",
            "revert; irreversíveis os posts",
            "revert, sem retorno para o post",
            "reverter apaga os dados antigos",
        ):
            with self.subTest(resto=resto):
                self.assertIn("ressalva", self.presa(corpo=f"**Door:** two-way: {resto}"))

    def test_ressalva_na_explicacao_espera_o_dono(self):
        for resto in (
            ", menos o envio",
            ": reverte, mas o dado fica",
            ", exceto o banco",
            ". O post não volta",
            ": não dá para desfazer o envio",
            ", salvo a fila",
            ": irreversível no X",
            ": NÃO TEM VOLTA",
        ):
            with self.subTest(resto=resto):
                self.assertIn("ressalva", self.presa(corpo=f"**Door:** two-way{resto}"))

    def presos_e_livres(self, nome, presos, livres):
        for caminho, estado in ((c, e) for c in presos for e in "AMD"):
            with self.subTest(caminho=caminho, estado=estado):
                self.assertIn(nome, self.presa(mudou=bruto(("M", "docs/a.md"), (estado, caminho))))
        for caminho in livres:
            with self.subTest(livre=caminho):
                self.assertEqual(self.decidir(bruto(("M", caminho))), (porta.IDA_E_VOLTA, []))

    def test_publica_e_so_o_arquivo_que_faz_a_chamada(self):
        self.presos_e_livres(
            "publica ou apaga",
            porta.PUBLICAM,
            (
                "scripts/posts_x/telas/app.css",
                "scripts/posts_x/fila.py",
                "scripts/posts_x/test_api.py",
                "docs/video/publicar.md",
                "scripts/video/publicar/pacotes.py",
                "scripts/posts_x/api.py.md",
                "x/scripts/posts_x/api.py",
                "scripts/hostinger/notas.py",
            ),
        )

    def test_trava_e_so_a_fabrica_os_freios_e_a_extensao_da_trava(self):
        self.presos_e_livres(
            "a Fábrica",
            (
                ".github/workflows/x.yml",
                ".github/dependabot.yml",
                ".GitHub/workflows/x.yml",
                "scripts/fabrica/porta.py",
                "scripts/freios/test_x.py",
                ".githooks/pre-push",
                ".sandcastle/agent-workflows/review/prompt.md",
                ".pi/extensions/crew-trava.ts",
                ".pi/extensions/lib/chief-trava.ts",
                ".pi/extensions/crew-aprovacao.ts",
                "scripts/crew_mesclar.py",
            ),
            (
                ".pi/extensions/crew-aviso.ts",
                ".pi/extensions/lib/chief-falas.ts",
                "scripts/crew.py",
                "scripts/crew_mesclar_outra.py",
                ".agents/skills/x/SKILL.md",
                "AGENTS.md",
                "docs/fabrica.md",
            ),
        )

    def test_segredo_e_so_onde_ele_e_lido_ou_gravado(self):
        self.presos_e_livres(
            "segredo e login",
            (*porta.GUARDAM_SEGREDO, "scripts/agy_preso.py", "scripts/pods/servidor.sh", ".env", "x/.env.local"),
            (
                "scripts/logins.py",
                "scripts/coletor/segredo.py",
                "config/logins.json",
                "scripts/test_logins_freio.py",
                "x/acesso.py",
                "scripts/video/tokenizar.py",
            ),
        )

    def test_segredo_do_buy_domain_vale_nos_nomes_da_main_e_nos_novos(self):
        nomes = ("hostinger_token.py", "ligar_hostinger.py", "chaves.py", "ligar.py")
        self.presos_e_livres("segredo e login", [f".agents/skills/buy-domain/scripts/{n}" for n in nomes], ())

    def test_licenca(self):
        self.presos_e_livres("licença", ("LICENSE", "docs/COPYING", "x/LICENSE-kenney.txt", "licença.md"), ())

    def test_base_fora_da_main_espera_a_base_e_nao_o_dono(self):
        for base in ("pi/outra", "", None, "Main"):
            for corpo in (CORPO, "Door: one-way", ""):
                saida, motivos = self.decidir(bruto(("M", ".github/x.yml")), corpo, base=base)
                self.assertEqual((saida, len(motivos)), (porta.OUTRA_BASE, 1))

    def test_repositorio_que_publica_da_main_ou_desconhecido(self):
        self.assertIn("publicam a partir da main", self.presa(repo="itsfromvinicius/PerpetualMiner"))

    def test_ligacao_e_submodulo(self):
        for modo in ("120000", "160000"):
            novo = bruto(("A", "docs/a"), modo=modo)
            for mudou in (novo, novo.replace(f":100644 {modo}", f":{modo} 100644")):
                self.assertEqual(self.presa(mudou=mudou), "mexe em link simbólico ou submódulo: docs/a")

    def test_lista_vazia_ou_cortada_nao_passa(self):
        for nome, ruim in LISTAS_RUINS.items():
            with self.subTest(nome):
                self.assertEqual(self.presa(mudou=ruim), "a lista de mudanças veio vazia ou cortada")
                self.assertEqual(len(porta.vetos("outro/repo", ruim)), 2)

    def test_resposta_fora_do_formato_prende(self):
        trocas = [{campo: ruim} for campo in porta.SIM_OU_NAO for ruim in ("false", "nao", "", None, 0, 1)]
        trocas += [{"qual": "sim"}, {"qual": None}, {"qual": []}, {"motivo": " "}, {"motivo": None}, {"a_mais": False}]
        faltando = [{k: v for k, v in CONFIRMA.items() if k != campo} for campo in CONFIRMA]
        for ruim in [{**CONFIRMA, **troca} for troca in trocas] + faltando + [None, "ida_e_volta", [], {}]:
            with self.subTest(resposta=ruim):
                self.assertIn("fora do formato", self.presa(revisor=ruim))

    def test_o_revisor_nao_ve_a_porta_do_autor(self):
        visto = porta.sem_a_porta(
            "Muda a cor.\n**Door:** two-way\nA porta é de ida e volta\nImporta o módulo.\nÉ ONE WAY"
        )
        self.assertEqual(visto, "Muda a cor.\nImporta o módulo.")

    def test_lista_longa_mostra_so_o_comeco(self):
        self.assertIn("e mais 2", self.presa(mudou=bruto(*(("A", f"scripts/fabrica/x{n}") for n in range(7)))))


class ComGitDeVerdade(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.git("init", "-q")
        (self.pasta / "docs/adr").mkdir(parents=True)
        (self.pasta / "docs/adr/a.md").write_text("x\n", encoding="utf-8")
        self.commit()

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.pasta,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def decisao(self):
        self.commit()
        return porta.decidir(
            porta.Pedido(
                REPO,
                self.git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", "HEAD~1", "HEAD"),
                CORPO,
                CONFIRMA,
                "main",
            )
        )[0]

    def test_texto_com_acento_no_nome(self):
        (self.pasta / "docs/adr/decisão nova.md").write_text("y\n", encoding="utf-8")
        self.assertEqual(self.decisao(), porta.IDA_E_VOLTA)

    def test_mover_da_fabrica_para_fora_e_visto_como_apagar(self):
        (self.pasta / "scripts/fabrica").mkdir(parents=True)
        (self.pasta / "scripts/fabrica/x.py").write_text("x = 1\n", encoding="utf-8")
        self.commit()
        (self.pasta / "scripts/fabrica/x.py").rename(self.pasta / "x.py")
        self.assertEqual(self.decisao(), porta.SEM_VOLTA)

    def test_link_simbolico(self):
        (self.pasta / "docs/adr/b.md").symlink_to("/etc/passwd")
        self.assertEqual(self.decisao(), porta.SEM_VOLTA)


if __name__ == "__main__":
    unittest.main()
