import contextlib
import io
import os
import subprocess
import tempfile
import traceback
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import diagnostico as d
from scripts.fabrica import entrada, etapa
from scripts.fabrica.test_diagnostico import diagnosticar, execucao
from scripts.freios.github_api import Cliente, ErroDoGitHub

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
    return (*mensagem.splitlines(), TOPO, QUADRO, FALHA_DO_COMANDO.format(comando))


class RecusaDoGitHub(unittest.TestCase):
    def test_recusa_sem_motivo_no_log_fica_desconhecida(self):
        esperado = (d.DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo")
        for codigo in (401, 403, 500):
            with self.subTest(codigo):
                self.assertEqual(esperado, diagnosticar(*recusa(codigo)))
        direta = (TOPO, QUADRO, "urllib.error.HTTPError: HTTP Error 403: Forbidden")
        self.assertEqual(esperado, diagnosticar(*direta))
        so_na_raiz = (*recusa(403)[:5], "RuntimeError: não li a execução")
        self.assertEqual(esperado, diagnosticar(*so_na_raiz))

    def test_recusa_do_comando_gh_sem_motivo_fica_desconhecida(self):
        esperado = (d.DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo")
        for fim in ("Bad credentials (HTTP 401)", "Forbidden (HTTP 403)", "Server Error (HTTP 500)"):
            with self.subTest(fim):
                self.assertEqual(esperado, diagnosticar(*do_gh(f"gh: {fim}")))

    def test_o_motivo_sobrevive_ao_caminho_longo(self):
        caminho = entrada.historico("agent-implement-pr.yml", "pi/" + "a" * 40) + "&page=1"
        erro = urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b"API rate limit exceeded"))
        cliente = Cliente({"GITHUB_REPOSITORY": "dono/repo", "GH_TOKEN": "teste"})
        with patch("urllib.request.urlopen", side_effect=erro), self.assertRaises(ErroDoGitHub) as pego:
            cliente.pedir("GET", caminho)
        fim = traceback.format_exception_only(pego.exception)[-1].strip()
        achado = d.diagnosticar(execucao(TOPO, QUADRO, fim))
        self.assertEqual((d.PASSAGEIRA, "limite-do-github"), (achado.causa, achado.chave))
        self.assertEqual(fim[:200], achado.evidencia)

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

    def test_recusa_do_gh_sem_o_prefixo_tem_o_mesmo_destino(self):
        limite, permissao = (d.PASSAGEIRA, "limite-do-github"), (d.DECISAO, "permissao-no-github")
        sem_motivo = (d.DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo")
        for esperado, mensagem in (
            (permissao, "GraphQL: Resource not accessible by integration (addComment)"),
            (limite, "GraphQL: API rate limit already exceeded for installation"),
            (permissao, "gh: Resource not accessible by integration"),
            (permissao, "HTTP 403: Resource not accessible by integration (https://api.github.com/x)"),
            (limite, "HTTP 403: API rate limit exceeded (https://api.github.com/x)"),
            (sem_motivo, "HTTP 401: Bad credentials (https://api.github.com/x)"),
            (sem_motivo, "HTTP 403: Forbidden (https://api.github.com/x)"),
            (sem_motivo, "HTTP 500: Server Error (https://api.github.com/x)"),
        ):
            with self.subTest(mensagem):
                self.assertEqual(esperado, diagnosticar(*do_gh(mensagem)))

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

    def test_queda_vista_pelo_gh_e_passageira(self):
        for mensagem in (
            "error connecting to api.github.com\ncheck your internet connection or https://githubstatus.com",
            "gh: Bad Gateway (HTTP 502)",
            "HTTP 502: Bad Gateway (https://api.github.com/x)",
            "HTTP 429: Too Many Requests (https://api.github.com/x)",
        ):
            with self.subTest(mensagem):
                self.assertEqual((d.PASSAGEIRA, "rede"), diagnosticar(*do_gh(mensagem)))

    def test_vale_o_ultimo_erro_do_comando(self):
        rede, sem_permissao = "gh: HTTP 502", "gh: Resource not accessible by integration (HTTP 403)"
        for linhas, causa in (
            ((rede, sem_permissao), d.DECISAO),
            ((sem_permissao, rede), d.PASSAGEIRA),
            ((rede, "gh: Not Found (HTTP 404)"), d.DEFEITO),
            ((rede, "GraphQL: Could not resolve to an Issue"), d.DEFEITO),
            ((rede, "HTTP 422: Validation Failed"), d.DEFEITO),
            ((rede, "outra linha qualquer"), d.PASSAGEIRA),
        ):
            with self.subTest(linhas):
                self.assertEqual(causa, diagnosticar(*do_gh("\n".join(linhas)))[0])

    def test_o_fim_do_git_nao_esconde_a_queda_da_rede(self):
        rede = "error: RPC failed; HTTP 502 curl 22 The requested URL returned error: 502"
        for fim, causa in (
            ("fatal: the remote end hung up unexpectedly", d.PASSAGEIRA),
            ("fatal: early EOF", d.PASSAGEIRA),
            ("error: failed to push some refs to 'u'", d.PASSAGEIRA),
            ("fatal: fetch-pack: invalid index-pack output", d.PASSAGEIRA),
            ("fatal: early EOF\nfatal: index-pack failed", d.PASSAGEIRA),
            ("error: could not fetch origin", d.PASSAGEIRA),
            (" ! [rejected] a -> a (fetch first)\nerror: failed to push some refs to 'u'", d.DEFEITO),
            ("fatal: not a git repository", d.DEFEITO),
        ):
            with self.subTest(fim):
                self.assertEqual(causa, diagnosticar(*do_gh(f"{rede}\n{fim}", "git"))[0])


class QuedaSoltaNoLog(unittest.TestCase):
    def test_http_solto_nao_esconde_o_agente_sem_commit(self):
        fim = "##[error]The agent finished without committing anything"
        for solta in ("HTTP 502: Bad Gateway (https://api.github.com/x)", "HTTP 502 agora repete uma vez"):
            with self.subTest(solta):
                self.assertEqual(d.SEM_COMMIT, diagnosticar(solta, fim)[0])

    def test_corpo_cortado_no_meio_so_repete_a_queda(self):
        saida = (
            "error: RPC failed; curl 56 Recv failure: Connection reset by peer",
            "error: 7164 bytes of body are still expected",
            "fetch-pack: unexpected disconnect while reading sideband packet",
            "fatal: early EOF",
            "fatal: fetch-pack: invalid index-pack output",
        )
        self.assertEqual((d.PASSAGEIRA, "rede"), diagnosticar(*do_gh("\n".join(saida), "git")))


class OutraRecusaDoGraphQL(unittest.TestCase):
    def test_escrita_rapida_demais_e_limite_de_uso(self):
        achado = diagnosticar(*do_gh("GraphQL: was submitted too quickly (addComment)"))
        self.assertEqual((d.PASSAGEIRA, "limite-do-github"), achado)

    def test_recusa_sem_motivo_conhecido_vai_ao_chief(self):
        achado = diagnosticar(*do_gh("GraphQL: Pull request is in clean status (enablePullRequestAutoMerge)"))
        self.assertEqual((d.DESCONHECIDA, "desconhecida: recusa do GitHub sem motivo"), achado)

    def test_pedido_errado_continua_defeito(self):
        achado = diagnosticar(*do_gh("GraphQL: Could not resolve to a PullRequest with the number of 9."))
        self.assertEqual(d.DEFEITO, achado[0])


class QueixaSemRede(unittest.TestCase):
    def test_final_do_git_sozinho_nao_prova_queda_de_rede(self):
        for fim in ("fatal: fetch-pack: invalid index-pack output", "error: could not fetch origin"):
            with self.subTest(fim):
                self.assertEqual(d.DEFEITO, diagnosticar(*do_gh(fim, "git"))[0])


class MotivoDoGhNoLog(unittest.TestCase):
    def gh_que_falha(self, mensagem):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        falso = pasta / "gh"
        falso.write_text(f'#!/bin/sh\necho "{mensagem}" >&2\nexit 1\n', encoding="utf-8")
        falso.chmod(0o755)
        caminho = f"{pasta}{os.pathsep}{os.environ['PATH']}"
        self.enterContext(patch.dict(os.environ, {"PATH": caminho, "GITHUB_REPOSITORY": "o/r"}))

    def log_da_falha(self, chamar):
        with contextlib.redirect_stderr(io.StringIO()) as log:
            try:
                chamar()
            except subprocess.CalledProcessError:
                traceback.print_exc()
        return log.getvalue()

    def test_queda_do_github_na_entrada_e_na_etapa_e_passageira(self):
        self.gh_que_falha("gh: Server Error (HTTP 502)")
        enviado = "corpo-enviado"
        for nome, chamar in (
            ("entrada", lambda: entrada.paginas_do_dia("o/r", "agent-review.yml", "2027-01-02")),
            ("etapa", lambda: etapa.api("git/commits", message=enviado)),
        ):
            with self.subTest(nome):
                log = self.log_da_falha(chamar)
                self.assertNotIn(enviado, log)
                self.assertEqual((d.PASSAGEIRA, "rede"), diagnosticar(*log.splitlines()))

    def test_404_de_fluxo_antigo_continua_lista_vazia(self):
        self.gh_que_falha("gh: Not Found (HTTP 404)")
        with contextlib.redirect_stderr(io.StringIO()):
            paginas = entrada.paginas_do_dia("o/r", entrada.estado.FLUXOS_ANTIGOS[0], "2027-01-02")
        self.assertEqual([], paginas)


if __name__ == "__main__":
    unittest.main()
