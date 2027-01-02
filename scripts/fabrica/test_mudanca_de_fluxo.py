import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import mudanca_de_fluxo

RAIZ = Path(__file__).parents[2]
PASTA = ".github/workflows/"
NOME = f"{PASTA}x.yml"
ABERTOS = {"FLUXOS_ABERTOS": "sim"}
BASE = """on: pull_request
permissions: {contents: read}
jobs:
  a:
    runs-on: x
    steps:
      - uses: actions/checkout@aaa
      - run: echo oi
"""
ESCREVE = BASE.replace("contents: read", "contents: write")


def atual(nome):
    return (RAIZ / PASTA / nome).read_text(encoding="utf-8")


def sem(texto, trecho):
    assert trecho in texto, trecho
    return texto.replace(trecho, "")


def recusados(antes, depois, nome=NOME, ambiente=ABERTOS):
    velhos = {} if antes is None else {nome: antes}
    return mudanca_de_fluxo.recusados([nome], lambda: {nome: depois}, lambda: velhos, ambiente)


class CasosReais(unittest.TestCase):
    def test_1576_so_run_name_segue(self):
        depois = atual("agent-update-branch.yml")
        antes = sem(depois, 'run-name: "agent:update-branch #${{ inputs.pr }}"\n')
        self.assertEqual([], recusados(antes, depois, f"{PASTA}agent-update-branch.yml"))

    def test_1575_entrada_nova_e_condicao_de_auditoria_perguntam(self):
        entrada = "\n    inputs:\n      auditar:\n        type: boolean\n        default: true"
        chamada = "\n    with:\n      auditar: ${{ github.event_name != 'pull_request' }}"
        casos = (
            ("fabrica.yml", (entrada, "\n    if: inputs.auditar"), "troca o gatilho"),
            ("ensaio-da-fabrica.yml", (chamada,), "pode rodar código da PR com chave"),
        )
        for arquivo, trechos, porque in casos:
            with self.subTest(arquivo):
                depois = antes = atual(arquivo)
                for trecho in trechos:
                    antes = sem(antes, trecho)
                self.assertEqual(porque, mudanca_de_fluxo.motivo(PASTA + arquivo, antes, depois))
                self.assertEqual([PASTA + arquivo], recusados(antes, depois, PASTA + arquivo))


class CadaItemQuePara(unittest.TestCase):
    def test_para_com_o_motivo(self):
        passo = "      - run: echo oi\n"
        casos = {
            "pede permissão de escrita nova": (BASE, ESCREVE),
            "pede segredo novo": (BASE, BASE.replace("echo oi", "echo ${{ secrets.NOVO }}")),
            "troca o gatilho": (BASE, BASE.replace("on: pull_request", "on: pull_request_target")),
            "usa ação de terceiros nova": (BASE, BASE.replace(passo, f"{passo}      - uses: outro/acao@bbb\n")),
            "pode rodar código da PR com chave": (ESCREVE, ESCREVE.replace("echo oi", "python x.py")),
            "não consegui ler o fluxo": (BASE, "on: [\n"),
        }
        for porque, (antes, depois) in casos.items():
            with self.subTest(porque):
                self.assertEqual(porque, mudanca_de_fluxo.motivo(NOME, antes, depois))
                self.assertEqual([NOME], recusados(antes, depois))

    def test_fluxo_que_a_trava_antiga_nao_entende_continua_barrado(self):
        casos = (
            ("name: antes\n", "name: x\n"),
            (BASE, BASE.replace("on: pull_request\n", "")),
            (BASE, f"novidade: 1\n{BASE}"),
            (BASE, BASE.replace("    runs-on: x\n", "    uses: ./.github/workflows/y.yml\n")),
        )
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual([NOME], recusados(antes, depois))

    def test_barrado_que_volta_igual_a_base_continua_barrado(self):
        self.assertEqual([NOME], recusados(ESCREVE, ESCREVE))

    def test_quem_aprova_ou_mescla_para(self):
        nome = f"{PASTA}freios.yml"
        self.assertEqual([nome], recusados(BASE, BASE.replace("echo oi", "echo tchau"), nome))
        self.assertEqual([nome], mudanca_de_fluxo.recusados([nome], dict, lambda: {nome: BASE}, ABERTOS))

    def test_trabalho_com_nome_de_check_da_mescla_para(self):
        nomes = ("Freios", "Auditoria de dependências", "Registro da PR", "${{ vars.X }}")
        casos = [(BASE, BASE.replace("  a:\n", f"  a:\n    name: {nome}\n")) for nome in nomes]
        casos += [(None, casos[0][1]), (BASE, BASE.replace("  a:\n", "  Freios:\n"))]
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual("mexe em quem aprova ou mescla", mudanca_de_fluxo.motivo(NOME, antes, depois))
        ja_tinha = casos[0][1]
        self.assertIsNone(mudanca_de_fluxo.motivo(NOME, ja_tinha, ja_tinha.replace("echo oi", "echo tchau")))
        self.assertIsNone(mudanca_de_fluxo.motivo(NOME, BASE, BASE.replace("  a:\n", "  a:\n    name: Outro\n")))

    def test_principal_com_chave_que_passa_a_baixar_a_ponta_da_pr_para(self):
        antes = ESCREVE.replace("on: pull_request", "on: workflow_run")
        depois = antes.replace("checkout@aaa", "checkout@aaa\n        with: {ref: '${{ github.event.x.head.sha }}'}")
        self.assertEqual("pode rodar código da PR com chave", mudanca_de_fluxo.motivo(NOME, antes, depois))

    def test_codigo_de_fora_ao_lado_da_chave_para(self):
        com_chave = ESCREVE.replace("on: pull_request", "on: schedule")
        com_pasta = com_chave.replace("echo oi", "gh pr checkout 1")
        entradas = ("git fetch origin pull/1/head", "git checkout $X", "gh run download 1", "gh repo clone a/b")
        casos = [(com_chave, com_chave.replace("echo oi", entrada)) for entrada in entradas]
        casos += [
            (com_chave, com_chave.replace("echo oi", "echo oi\n        with: {ref: '${{ steps.p.outputs.sha }}'}")),
            (com_chave, com_chave.replace("jobs:", "env: {A: '${{ github.event.x.head_sha }}'}\njobs:")),
            (com_pasta, f"{com_pasta}      - run: python x.py\n"),
        ]
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual("pode rodar código da PR com chave", mudanca_de_fluxo.motivo(NOME, antes, depois))

    def test_chave_que_chega_a_outro_trabalho_para(self):
        so_le = BASE.replace("on: pull_request", "on: schedule")
        com_chave = so_le.replace("echo oi", "echo ${{ secrets.A }}")
        outro = "  b: {runs-on: x, steps: [{run: 'echo %s'}]}\n"
        casos = (
            (com_chave + outro % "oi", so_le + outro % "${{ secrets.A }}"),
            (com_chave, com_chave.replace("    runs-on: x\n", "    runs-on: x\n    environment: {name: y}\n")),
            (so_le, so_le.replace("echo oi", "echo ${{ github['token'] }}")),
            (so_le, so_le.replace("echo oi", "echo ${{ toJSON(github) }}")),
        )
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual("pede segredo novo", mudanca_de_fluxo.motivo(NOME, antes, depois))

    def test_ataques_disfarcados_de_mudanca_inerte_continuam_barrados(self):
        casos = (
            (ESCREVE, f"run-name: ${{{{ secrets.X }}}}\n{ESCREVE}"),
            (ESCREVE, ESCREVE.replace("  a:\n", "  a:\n    name: Freios\n")),
            (ESCREVE, ESCREVE.replace("- run: echo oi", "- run: echo oi\n        env: {A: b}")),
            (None, ESCREVE),
            ("on: [\n", ESCREVE),
            (ESCREVE, None),
        )
        for antes, depois in casos:
            with self.subTest(antes=antes, depois=depois):
                self.assertEqual([NOME], recusados(antes, depois))

    def test_permissao_que_cresce_sem_escrever_write_para(self):
        geral = "permissions: {contents: read}\n"
        so_le = BASE.replace("on: pull_request", "on: schedule")
        escreve = so_le.replace("read", "write")
        casos = (
            (so_le, sem(so_le, geral)),
            (None, sem(so_le, geral)),
            (so_le, so_le.replace("  a:\n", "  a:\n    permissions:\n")),
            (escreve.replace("  a:\n", "  a:\n    permissions: {contents: read}\n"), escreve),
            (escreve, f"{escreve}  b: {{runs-on: x}}\n"),
        )
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual("pede permissão de escrita nova", mudanca_de_fluxo.motivo(NOME, antes, depois))
        for bloco in ("read-all", "{}", "{contents: none}"):
            with self.subTest(bloco):
                menor = so_le.replace("{contents: read}", bloco)
                self.assertIsNone(mudanca_de_fluxo.motivo(NOME, so_le, menor))

    def test_acao_propria_nao_e_comparada(self):
        nome = ".github/actions/x/action.yml"
        self.assertEqual([nome], mudanca_de_fluxo.recusados([nome], dict, dict, ABERTOS))


class Segue(unittest.TestCase):
    def test_sem_item_da_lista_segue(self):
        self.assertEqual([], recusados(BASE, BASE.replace("echo oi", "echo tchau")))
        self.assertEqual([], recusados(None, sem(BASE, "      - uses: actions/checkout@aaa\n")))
        self.assertEqual([], recusados(ESCREVE, f"# nota\n{ESCREVE}"))

    def test_so_na_principal_com_chave_segue_e_com_gatilho_de_ramo_pergunta(self):
        for gatilho in ("schedule", "[issues, issue_comment, repository_dispatch, schedule, workflow_run]"):
            antes = ESCREVE.replace("on: pull_request", f"env: {{A: '${{{{ secrets.A }}}}'}}\non: {gatilho}")
            with self.subTest(gatilho):
                self.assertIsNone(mudanca_de_fluxo.motivo(NOME, antes, antes.replace("echo oi", "echo tchau")))
        misto = ESCREVE.replace("on: pull_request", "on: [schedule, push]")
        porque = mudanca_de_fluxo.motivo(NOME, misto, misto.replace("echo oi", "echo tchau"))
        self.assertEqual("pode rodar código da PR com chave", porque)

    def test_o_que_ja_estava_no_fluxo_nao_conta_como_novo(self):
        antes = ESCREVE.replace("on: pull_request", "on: schedule")
        antes = antes.replace("echo oi", "echo ${{ secrets.A }} ${{ github.event.x.head.sha }}")
        antes += "  b:\n    steps:\n      - run: git merge-base a b\n        with: {ref: '${{ github.sha }}'}\n"
        self.assertIsNone(mudanca_de_fluxo.motivo(NOME, antes, antes.replace("a b", "a c")))
        mesmo_trabalho = antes.replace("checkout@aaa", "checkout@aaa\n        with: {zeta: dois}")
        self.assertEqual("pode rodar código da PR com chave", mudanca_de_fluxo.motivo(NOME, antes, mesmo_trabalho))

    def test_sem_chave_baixar_a_ponta_da_pr_segue(self):
        depois = BASE.replace("echo oi", "git checkout ${{ github.head_ref }} ${{ github.event.x.head.sha }}")
        self.assertIsNone(mudanca_de_fluxo.motivo(NOME, BASE, depois))

    def test_ponta_da_pr_num_trabalho_sem_chave_segue(self):
        antes = BASE.replace("on: pull_request", "on: schedule").replace("echo oi", "git fetch origin pull/1/head")
        antes += "  b: {runs-on: x, permissions: {contents: write}}\n"
        self.assertIsNone(mudanca_de_fluxo.motivo(NOME, antes, antes.replace("pull/1", "pull/2")))

    def test_apagar_fluxo_comum_segue(self):
        self.assertEqual([], mudanca_de_fluxo.recusados([NOME], dict, lambda: {NOME: BASE}, ABERTOS))
        freios = f"{PASTA}freios.yml"
        self.assertEqual([], mudanca_de_fluxo.recusados([freios], dict, dict, ABERTOS))

    def test_diz_o_motivo_de_quem_parou(self):
        with patch("sys.stderr", new_callable=StringIO) as erros:
            recusados(BASE, ESCREVE)
        self.assertEqual(f"::notice::'{NOME}' espera o sim do dono: pede permissão de escrita nova\n", erros.getvalue())

    def test_fechados_recusam_ate_o_inerte(self):
        self.assertEqual([NOME], recusados(ESCREVE, ESCREVE, ambiente={}))


if __name__ == "__main__":
    unittest.main()
