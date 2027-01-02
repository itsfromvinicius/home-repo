import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import sim_no_pedido as regra
from scripts.freios import test_registrar_na_pr as registrar
from scripts.freios.github_api import ErroDoGitHub, Registro
from scripts.freios.graves import sim_registrado

HEAD = "a" * 40
REPO = "dono/repo"
PESSOA = {"login": "quem", "id": 1}
CORPO = (
    "## Para decidir\n\n- **Desfazer:** reverter esta PR.\n"
    "- **Door:** two-way\n- **Blast Radius:** pequeno, só a tela.\n"
)
SEM_VOLTA = CORPO.replace("two-way", "one-way")
SEM_VOLTA_GRANDE = SEM_VOLTA.replace("pequeno", "grande")
PROVA = "Primeiro caso real: a próxima PR.\nComo desfazer: reverter.\n"


def arquivo(nome, patch="+x = 1", **campos):
    return {"filename": nome, "patch": patch, "changes": 1, **campos}


def registro(linhas="Exige pessoa: não\n", head=HEAD, porta="two-way", alcance="pequeno"):
    ditas = f"Door: {porta}\n" if porta else ""
    ditas += f"Blast Radius: {alcance}\n" if alcance else ""
    return f"Veredito: CLEAN\nHead: {head}\n{ditas}{linhas}"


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

    def test_porta_com_volta_entra_com_qualquer_alcance_e_sem_olhar_o_nome(self):
        grande = CORPO.replace("pequeno", "grande")
        for nome in (*regra.DECIDEM_A_MESCLA, "AGENTS.md"):
            with self.subTest(nome):
                self.assertTrue(cobre(corpo=grande, arquivos=[arquivo(nome)]))

    def test_porta_sem_volta_de_alcance_pequeno_entra(self):
        self.assertTrue(cobre(corpo=SEM_VOLTA, registros=[registro(porta="one-way")]))

    def test_o_que_o_revisor_marca_em_porta_com_volta_nao_chama_o_dono(self):
        for linhas in ("Exige pessoa: sim\n", "Exige pessoa: dúvida\n", "Muda o produto: dúvida\n"):
            with self.subTest(linhas):
                self.assertTrue(cobre(registros=[registro(linhas)]))

    def test_cada_arquivo_da_lista_curta_e_cada_teste_das_travas_existe(self):
        raiz = Path(__file__).parents[2]
        nomes = {um.relative_to(raiz).as_posix().lower() for um in raiz.rglob("*") if um.is_file()}
        self.assertEqual(set(), set(regra.DECIDEM_A_MESCLA) - nomes)
        self.assertEqual(set(), set(regra.PROVAM_AS_TRAVAS) - nomes)
        self.assertTrue(all(regra.DECIDEM_A_MESCLA.values()))

    def test_apagar_teste_das_travas_junto_de_arquivo_que_decide_pede_o_dono(self):
        decide = arquivo("scripts/fabrica/travas.py")
        for prova in ("scripts/freios/test_sim_no_pedido.py", "scripts/freios/test_graves.py"):
            with self.subTest(prova):
                movida = arquivo("docs/x.py", previous_filename=prova, status="renamed")
                self.assertFalse(cobre(arquivos=[decide, arquivo(prova, status="removed")]))
                self.assertFalse(cobre(arquivos=[decide, movida]))
                self.assertTrue(cobre(arquivos=[decide, arquivo(prova, status="modified")]))

    def test_fluxo_que_confere_depois_da_mescla_decide(self):
        apagado = arquivo("scripts/freios/test_graves.py", status="removed")
        self.assertFalse(cobre(arquivos=[arquivo(".github/workflows/agent-conferir.yml"), apagado]))
        self.assertTrue(cobre(arquivos=[arquivo(".github/workflows/agent-etapa.yml"), apagado]))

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
    def test_porta_sem_volta_de_alcance_grande(self):
        registros = [registro(porta="one-way", alcance="grande")]
        self.assertFalse(cobre(corpo=SEM_VOLTA_GRANDE, registros=registros))

    def test_discordancia_ou_falta_de_declaracao_conta_como_a_mais_grave(self):
        grave = registro(porta="one-way", alcance="grande")
        casos = {
            "revisor diz sem volta e grande": (CORPO, [grave]),
            "autor diz sem volta e grande": (SEM_VOLTA_GRANDE, [registro()]),
            "revisor calado": (CORPO, [registro(porta=None, alcance=None)]),
            "autor calado": ("- **Desfazer:** reverter.\n", [registro()]),
            "autor diz as duas portas": (SEM_VOLTA_GRANDE + "Door: two-way\n", [registro()]),
            "sem volta escrita e sem alcance": ("- **Door:** two-way\n", [registro()]),
            "um de dois revisores": (CORPO, [registro(), grave]),
            "sem parecer": (CORPO, []),
        }
        for nome, (corpo, registros) in casos.items():
            with self.subTest(nome):
                self.assertFalse(cobre(corpo=corpo, registros=registros))

    def test_o_modelo_nao_derruba_a_marca_de_apagar_dado(self):
        for linha in (
            '+    db.execute("DELETE FROM contas")',
            "+DROP TABLE pedidos;",
            "+    shutil.rmtree(pasta_do_dono)",
            "+        rm -rf /srv/dados",
            "+git push origin --delete ramo",
            "+    rmtree(pasta_do_dono)",
            "+ALTER TABLE contas DROP saldo;",
            "+rm --recursive /srv/dados",
            "+find /srv/dados -name '*.db' -delete",
        ):
            with self.subTest(linha):
                self.assertFalse(cobre(arquivos=[arquivo("scripts/x.py", linha)]))
        self.assertTrue(cobre(arquivos=[arquivo("scripts/test_x.py", "+    shutil.rmtree(pasta)")]))
        self.assertTrue(cobre(arquivos=[arquivo("docs/a.md", "+DROP TABLE pedidos;")]))
        self.assertTrue(cobre(arquivos=[arquivo("scripts/x.py", "-    shutil.rmtree(pasta)")]))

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
        for campos, entra in (
            (dict(changes=9000), False),
            (dict(changes=9000, additions=1), False),
            (dict(changes=9000, additions=0), True),
            (dict(changes=0), True),
        ):
            with self.subTest(campos):
                self.assertEqual(entra, cobre(arquivos=[{"filename": "db/x.sql", **campos}]))
        self.assertTrue(cobre(arquivos=[{"filename": "scripts/test_x.py", "changes": 9000}]))

    def test_alcance_que_diz_pequeno_e_grande_conta_como_grande(self):
        sem_volta = [registro(porta="one-way")]
        self.assertFalse(cobre(corpo=SEM_VOLTA.replace("pequeno,", "pequeno ou grande,"), registros=sem_volta))
        self.assertTrue(cobre(corpo=SEM_VOLTA.replace("só a tela", "atinge a grandeza medida"), registros=sem_volta))


class MotivoDaChamada(unittest.TestCase):
    def motivo(self, api=None, corpo=CORPO, registros=None):
        dados = {"head": HEAD, "corpo": corpo, "registros": registros or [registro()]}
        return regra.motivo_da_chamada(api or Api(), 12, dados)

    def test_so_a_volta_que_falta_tem_motivo_proprio(self):
        so_a_porta = "- **Door:** two-way\n"
        self.assertEqual(regra.SEM_VOLTA, self.motivo(corpo=so_a_porta))
        self.assertIn("porta sem volta", self.motivo(corpo=so_a_porta, registros=[registro(porta="one-way")]))
        fluxo = arquivo(".github/workflows/x.yml", "+  contents: write")
        self.assertIn("permissão de escrita", self.motivo(Api(arquivos=[fluxo]), so_a_porta))

    def test_pedido_coberto_nao_tem_motivo_e_o_de_fora_diz_que_nao_ha_pedido(self):
        self.assertIsNone(self.motivo())
        self.assertEqual(regra.SEM_PEDIDO, self.motivo(Api(eventos=[])))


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


class NoRegistro(unittest.TestCase):
    def test_porta_e_alcance_so_entram_quando_ditos_e_nao_estragam_o_sim(self):
        cliente = registrar.ClienteFalso()
        self.assertNotIn("Blast Radius", registrar.rodar(cliente, *registrar.REVISAO_ARGS)[1])
        self.assertIn("Door: two-way", registrar.rodar(cliente, *registrar.REVISAO_ARGS, "--porta", "two-way")[1])
        porta = ("--porta", "one-way", "--alcance", "grande")
        com_sim = ("--publicar", "--exige-pessoa", "sim", "--sim-do-dono", "pode")
        with mock.patch.dict("os.environ", GITHUB_ACTIONS=""):
            registrar.rodar(cliente, *registrar.REVISAO_ARGS, *porta, *com_sim)
        oficial = Registro(cliente.escritas[0][2]["body"])
        self.assertIn("Door: one-way\nBlast Radius: grande\nExige pessoa: sim\n", oficial)
        oficial.revisao_do_dono = registrar.HEAD
        self.assertTrue(sim_registrado(oficial, registrar.HEAD))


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
