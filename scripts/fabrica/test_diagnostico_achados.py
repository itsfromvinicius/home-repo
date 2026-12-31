import unittest

from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_diagnostico import diagnosticar

TOPO = "Traceback (most recent call last):"
QUADRO = '  File "/r/scripts/fabrica/reserva_pr.py", line 146, in confirmar'
LEITURA = '    alvo = os.environ["{0}"]'
CADEIA = "The above exception was the direct cause of the following exception:"
FALHA_DO_COMANDO = "subprocess.CalledProcessError: Command '['{0}', 'x']' returned non-zero exit status 1."


def variavel(nome, quadro=QUADRO):
    return (TOPO, quadro, LEITURA.format(nome), f"KeyError: '{nome}'")


def recusa(codigo, motivo=""):
    fim = f"scripts.freios.github_api.ErroDoGitHub: o GitHub respondeu {codigo} a actions/runs/1{motivo}"
    return (TOPO, f"urllib.error.HTTPError: HTTP Error {codigo}: Forbidden", CADEIA, TOPO, QUADRO, fim)


def do_gh(mensagem, comando="gh"):
    return (mensagem, TOPO, QUADRO, FALHA_DO_COMANDO.format(comando))


class RecusaDoGitHub(unittest.TestCase):
    def test_recusa_sem_motivo_no_log_fica_desconhecida(self):
        esperado = (d.DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo")
        for codigo in (401, 403, 500):
            with self.subTest(codigo):
                self.assertEqual(esperado, diagnosticar(*recusa(codigo)))
        direta = (TOPO, QUADRO, "urllib.error.HTTPError: HTTP Error 403: Forbidden")
        self.assertEqual(esperado, diagnosticar(*direta))
        self.assertEqual(esperado, diagnosticar(*do_gh("gh: Forbidden (HTTP 403)")))

    def test_o_motivo_escrito_no_log_escolhe_o_destino(self):
        limite, permissao = (d.PASSAGEIRA, "limite-do-github"), (d.DECISAO, "permissao-no-github")
        for esperado, linhas in (
            (limite, recusa(403, ": limite de uso")),
            (permissao, recusa(403, ": sem permissão")),
            (limite, do_gh("gh: API rate limit exceeded for installation (HTTP 403)")),
            (permissao, do_gh("gh: Resource not accessible by integration (HTTP 403)")),
        ):
            with self.subTest(linhas[-1]):
                self.assertEqual(esperado, diagnosticar(*linhas))

    def test_recusa_antiga_nao_explica_a_falha_de_outro_comando(self):
        self.assertEqual(d.DEFEITO, diagnosticar(*do_gh("gh: Forbidden (HTTP 403)", "node"))[0])

    def test_pedido_errado_continua_defeito_da_fabrica(self):
        for codigo in (404, 422):
            with self.subTest(codigo):
                self.assertEqual(d.DEFEITO, diagnosticar(*recusa(codigo))[0])


class VariavelAusente(unittest.TestCase):
    def test_teste_da_pr_que_quebra_por_variavel_e_reprovado_na_pr(self):
        for fim in ("FAILED (errors=1)", "REPROVADO: 1 sobreviventes sem motivo"):
            for nome in ("NOVA", "NOVA_TOKEN"):
                with self.subTest(fim=fim, nome=nome):
                    self.assertEqual(d.REPROVADO, diagnosticar(*variavel(nome), fim)[0])

    def test_variavel_ausente_fora_da_fabrica_nao_pede_atualizacao(self):
        fora = '  File "/r/scripts/outro.py", line 3'
        self.assertEqual(d.DESCONHECIDA, diagnosticar(*variavel("NOVA", fora))[0])

    def test_segredo_ausente_para_e_pergunta(self):
        for nome in ("CLAUDE_CODE_OAUTH_TOKEN", "API_KEY", "APP_SECRET", "FACTORY_PAT"):
            for evento in ("pull_request", "issues"):
                with self.subTest(nome=nome, evento=evento):
                    achado = diagnosticar(*variavel(nome), evento=evento)
                    self.assertEqual((d.DECISAO, "regra-ou-segredo"), achado)

    def test_nome_que_so_contem_token_nao_e_segredo(self):
        self.assertEqual(d.RAMO_ATRASADO, diagnosticar(*variavel("TOKENS_MAX"))[0])


class RedeRecuperada(unittest.TestCase):
    def test_rede_so_explica_a_falha_de_git_ou_gh(self):
        rede = "fatal: unable to access 'u': Could not resolve host: h"
        for comando, causa in (("git", d.PASSAGEIRA), ("gh", d.PASSAGEIRA), ("node", d.DEFEITO), ("ghx", d.DEFEITO)):
            with self.subTest(comando):
                self.assertEqual(causa, diagnosticar(*do_gh(rede, comando))[0])


if __name__ == "__main__":
    unittest.main()
