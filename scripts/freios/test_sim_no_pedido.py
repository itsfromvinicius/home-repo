import unittest
from pathlib import Path

from scripts.freios import sim_no_pedido as regra
from scripts.freios.github_api import ErroDoGitHub

HEAD = "a" * 40
REPO = "dono/repo"
PESSOA = {"login": "quem", "id": 1}
CORPO = "## Para decidir\n\n- **Desfazer:** reverter esta PR.\n- **Door:** two-way\n"
PROVA = "Primeiro caso real: a próxima PR.\nComo desfazer: reverter.\n"


def arquivo(nome, patch="+x = 1", **campos):
    return {"filename": nome, "patch": patch, "changes": 1, **campos}


def registro(linhas="Exige pessoa: não\n", head=HEAD):
    return f"Veredito: CLEAN\nHead: {head}\n{linhas}"


class Api:
    repositorio = REPO

    def __init__(self, **campos):
        self.pr = {
            "head": {"sha": HEAD, "ref": "agent/issue-7-1", "repo": {"full_name": REPO}},
            "user": PESSOA,
            "body": "",
        }
        self.issues = {"7": {"body": "", "user": PESSOA}}
        self.eventos = [{"event": "labeled", "label": {"name": "agent:implement"}, "actor": PESSOA}]
        self.permissao = "write"
        self.arquivos = [arquivo("docs/a.md")]
        self.__dict__.update(campos)

    def pedir(self, metodo, rota):
        if rota.startswith("collaborators/"):
            if self.permissao is None:
                raise ErroDoGitHub("sem resposta")
            return {"user": PESSOA, "permission": self.permissao}
        if rota.startswith("pulls/"):
            return self.pr
        return self.issues[rota.removeprefix("issues/")]

    def todas(self, rota):
        return self.arquivos if rota.startswith("pulls/") else self.eventos


def cobre(api=None, corpo=CORPO, registros=None, **campos):
    dados = {"head": HEAD, "corpo": corpo, "registros": [registro()] if registros is None else registros}
    return regra.cobre(api or Api(**campos), 12, dados)


class EntraSozinha(unittest.TestCase):
    def test_pedido_autorizado_com_volta_entra(self):
        self.assertTrue(cobre())

    def test_o_que_nao_decide_a_mescla_entra(self):
        for nome in (
            "AGENTS.md",
            ".agents/skills/x/SKILL.md",
            ".sandcastle/agent-workflows/implement/prompt.md",
            ".github/workflows/agent-implement.yml",
            ".claude/settings.json",
            ".githooks/pre-commit",
            "docs/agents/revisao-de-protegido.md",
            "scripts/freios/fronteiras.json",
            "scripts/freios/links.py",
            "scripts/mutar/ordem.py",
            "scripts/fabrica/tentativas.py",
            "scripts/fabrica/test_rigor.py",
        ):
            with self.subTest(nome):
                self.assertTrue(cobre(arquivos=[arquivo(nome)]))

    def test_cada_arquivo_da_lista_curta_existe_e_diz_por_que(self):
        raiz = Path(__file__).parents[2]
        nomes = {um.relative_to(raiz).as_posix().lower() for um in raiz.rglob("*") if um.is_file()}
        self.assertEqual(set(), set(regra.DECIDEM_A_MESCLA) - nomes)
        self.assertTrue(all(regra.DECIDEM_A_MESCLA.values()))

    def test_pedido_vem_da_etiqueta_da_tarefa_de_spec_ou_do_refs(self):
        conserto = [{"event": "labeled", "label": {"name": "fabrica:conserto"}, "actor": PESSOA}]
        self.assertTrue(cobre(eventos=conserto))
        tarefa = {"7": {"body": "x <!-- tarefa-da-spec:1:abc:2 -->", "user": PESSOA}}
        self.assertTrue(cobre(eventos=[], issues=tarefa))
        api = Api()
        api.pr["head"]["ref"] = "pi/x"
        api.pr["body"] = f"Refs https://github.com/{REPO}/issues/7"
        self.assertTrue(cobre(api))

    def test_a_duvida_de_um_head_antigo_nao_segura(self):
        velho = registro("Exige pessoa: dúvida\n", "b" * 40)
        self.assertTrue(cobre(registros=[velho, registro()]))


class ContinuaPedindoODono(unittest.TestCase):
    def test_o_que_o_revisor_marca(self):
        for linhas in ("Exige pessoa: sim\n", "Exige pessoa: dúvida\n", "Muda o produto: dúvida\n"):
            with self.subTest(linhas):
                self.assertFalse(cobre(registros=[registro(linhas)]))

    def test_sem_volta_escrita_ou_sem_porta_de_ida_e_volta(self):
        for corpo in (
            "- **Door:** two-way\n",
            "- **Desfazer:** nada.\n- **Door:** one-way\n",
            CORPO + "Door: one-way\n",
            "- **Desfazer:** reverter.\n",
        ):
            with self.subTest(corpo):
                self.assertFalse(cobre(corpo=corpo))

    def test_quem_aprova_ou_mescla_e_a_propria_regra(self):
        for nome in (*regra.DECIDEM_A_MESCLA, "scripts/Fabrica/Travas.py", "scripts/fabrica/./rigor.py"):
            with self.subTest(nome):
                self.assertFalse(cobre(arquivos=[arquivo(nome)]))

    def test_quem_le_o_parecer_os_checks_e_a_prova_tambem_decide(self):
        for nome in (
            "scripts/fabrica/laco.py",
            "scripts/fabrica/prova_do_revisor.py",
            "scripts/fabrica/atualiza_git.py",
            "scripts/freios/achados.py",
            "scripts/freios/registro_texto.py",
            "scripts/freios/execucao_da_pr.py",
        ):
            with self.subTest(nome):
                self.assertFalse(cobre(arquivos=[arquivo(nome)]))

    def test_quem_recebe_a_decisao_e_o_check_obrigatorio_decidem(self):
        revisao = ".sandcastle/agent-workflows/review/"
        for nome in (
            "scripts/fabrica/vermelho.py",
            "scripts/fabrica/escolha_do_passo.py",
            "scripts/freios/freios.py",
            f"{revisao}review.ts",
            f"{revisao}review-schema.ts",
        ):
            with self.subTest(nome):
                self.assertFalse(cobre(arquivos=[arquivo(nome)]))

    def test_mistura_e_renomeacao_pelos_dois_nomes(self):
        self.assertFalse(cobre(arquivos=[arquivo("AGENTS.md"), arquivo("scripts/fabrica/travas.py")]))
        for novo, antigo in (("x.py", "scripts/fabrica/travas.py"), ("scripts/freios/registrar_na_pr.py", "x.py")):
            with self.subTest(novo):
                self.assertFalse(cobre(arquivos=[arquivo(novo, previous_filename=antigo)]))

    def test_link_simbolico_para_arquivo_que_decide_a_mescla(self):
        self.assertFalse(cobre(arquivos=[arquivo("scripts/fabrica/passo.py", "+../../x")]))

    def test_segredo_ou_escrita_novos_no_github(self):
        nome = ".github/workflows/agent-implement.yml"
        for linha in (
            "+          X: ${{ secrets.NOVO }}",
            "+          X: ${{ secrets['NOVO'] }}",
            "+      secrets: inherit",
            "+      contents: write",
            "+permissions: write-all",
            '+    permissions: {issues: "write"}',
        ):
            with self.subTest(linha):
                self.assertFalse(cobre(arquivos=[arquivo(nome, linha)]))
        self.assertTrue(cobre(arquivos=[arquivo(nome, "-      contents: write\n+      contents: read")]))
        self.assertTrue(cobre(arquivos=[arquivo("scripts/x.py", "+secrets.token_hex()")]))

    def test_toda_citacao_a_segredo_no_github_pede_o_dono(self):
        nome = ".github/workflows/agent-implement.yml"
        for linha in ("+          X: ${{ toJSON(secrets) }}", "+          X: ${{ Secrets.NOVO }}"):
            with self.subTest(linha):
                self.assertFalse(cobre(arquivos=[arquivo(nome, linha)]))
        self.assertTrue(cobre(arquivos=[arquivo(nome, "+          X: ${{ vars.NOVO }}")]))

    def test_arquivo_que_muda_de_pasta_no_github_pede_o_dono(self):
        novo = ".github/workflows/x.yml"
        for antigo, entra in (("docs/x.yml", False), (".github/x.yml", False), (".github/workflows/y.yml", True)):
            with self.subTest(antigo):
                movido = {"filename": novo, "previous_filename": antigo, "changes": 0}
                self.assertEqual(entra, cobre(arquivos=[movido]))

    def test_diff_que_o_github_nao_entrega(self):
        sem_patch = {"filename": ".github/workflows/agent-implement.yml", "changes": 9000}
        self.assertTrue(regra.acrescenta_acesso(sem_patch))
        self.assertFalse(regra.acrescenta_acesso({**sem_patch, "changes": 0}))


class SemPedidoAutorizado(unittest.TestCase):
    def test_fork_de_fora_ou_sem_issue_autorizada(self):
        fork = Api()
        fork.pr["head"]["repo"] = {"full_name": "outro/repo"}
        sem_issue = Api()
        sem_issue.pr["head"]["ref"] = "pi/x"
        casos = {
            "fork": fork,
            "sem issue": sem_issue,
            "sem etiqueta": Api(eventos=[]),
            "sem escrita": Api(permissao="read"),
            "api muda": Api(permissao=None),
            "é PR": Api(issues={"7": {"pull_request": {}}}),
        }
        for nome, api in casos.items():
            with self.subTest(nome):
                self.assertFalse(cobre(api))

    def test_outro_head_nao_herda(self):
        api = Api()
        api.pr["head"]["sha"] = "b" * 40
        self.assertFalse(cobre(api))


class ProvaDepois(unittest.TestCase):
    def test_pede_o_primeiro_caso_a_volta_e_o_pedido(self):
        dados = {"head": HEAD, "corpo": CORPO + PROVA, "registros": [registro()]}
        self.assertTrue(regra.adia_prova(Api(), 12, dados))
        self.assertFalse(regra.adia_prova(Api(eventos=[]), 12, dados))
        sem_caso = {**dados, "corpo": dados["corpo"].replace("Primeiro caso real: a próxima PR.\n", "")}
        self.assertFalse(regra.adia_prova(Api(), 12, sem_caso))
        so_o_cartao = {**dados, "corpo": dados["corpo"].replace("Como desfazer: reverter.\n", "")}
        self.assertTrue(regra.adia_prova(Api(), 12, so_o_cartao))
        sem_volta = {**so_o_cartao, "corpo": so_o_cartao["corpo"].replace("- **Desfazer:** reverter esta PR.\n", "")}
        self.assertFalse(regra.adia_prova(Api(), 12, sem_volta))


if __name__ == "__main__":
    unittest.main()
