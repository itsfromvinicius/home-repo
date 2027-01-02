import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from scripts.fabrica import dependencia_de_pr, entrada, fila
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/repo"


def pr(state="open", merged=False, base="main"):
    return {"state": state, "merged": merged, "base": {"ref": base, "repo": {"default_branch": "main"}}}


def impedimento(corpo, **prs):
    return dependencia_de_pr.impedimento(corpo, lambda numero: prs[f"pr{numero}"])


def falha(codigo):
    def ler(_):
        raise ErroDoGitHub("falhou") from HTTPError("url", codigo, "x", {}, None)

    return ler


class Conferir(unittest.TestCase):
    def test_pedido_sem_a_linha_nao_consulta_nada(self):
        for corpo in ("", None, "Depende de sorte.", "```\nDepende da PR: #5\n```", "> Depende da PR: #5"):
            with self.subTest(corpo=corpo):
                self.assertIsNone(impedimento(corpo))

    def test_pr_aberta_segura_sem_pedir_nada_a_ninguem(self):
        achado = impedimento("Texto.\n\nDepende da PR: #5", pr5=pr())
        self.assertEqual(("espera a PR #5 entrar na main", ""), tuple(achado))

    def test_pr_que_entrou_na_main_libera(self):
        self.assertIsNone(impedimento("Depende da PR: #5", pr5=pr("closed", True)))

    def test_todas_as_prs_registradas_precisam_ter_entrado(self):
        entrou = pr("closed", True)
        corpos = ("Depende da PR: #5, #6", "- **Depende da PR:** #5 e #6.", "Depende da PR: #5\ndepende da pr: #6")
        for corpo in corpos:
            with self.subTest(corpo=corpo):
                self.assertIn("#6", impedimento(corpo, pr5=entrou, pr6=pr()).motivo)
                self.assertIsNone(impedimento(corpo, pr5=entrou, pr6=entrou))

    def test_pr_que_nao_vai_entregar_o_codigo_diz_o_que_fazer(self):
        casos = (
            (pr("closed"), "fechou sem entrar"),
            (pr("closed", True, "outro"), "fora da main"),
            (pr("closed", True, "dev"), "fora da main"),
        )
        for caso, trecho in casos:
            with self.subTest(trecho):
                achado = impedimento("Depende da PR: #5", pr5=caso)
                self.assertIn(trecho, achado.motivo)
                self.assertIn("Depende da PR", achado.saida)

    def test_linha_que_nao_se_le_barra_em_vez_de_passar_calada(self):
        for valor in ("", "5", "#0", "nenhuma", "https://github.com/dono/repo/pull/5", "#5 talvez"):
            with self.subTest(valor=valor):
                achado = impedimento(f"Depende da PR: {valor}")
                self.assertIn("ilegível", achado.motivo)
                self.assertIn("Depende da PR: #123", achado.saida)

    def test_jeitos_vizinhos_de_escrever_a_linha_tambem_seguram(self):
        corpos = (
            "Depende da PR #5",
            "Depende da PR #5, que traz o leitor.",
            "Depende das PRs: #6, #5",
            "Depende das PRs #6 e #5",
            "- [ ] Depende da PR: #5",
            "- [x] Depende da PR: #5",
        )
        entrou = pr("closed", True)
        for corpo in corpos:
            with self.subTest(corpo=corpo):
                achado = impedimento(corpo, pr5=pr(), pr6=entrou)
                self.assertEqual("espera a PR #5 entrar na main", achado and achado.motivo)
                self.assertIsNone(impedimento(corpo, pr5=entrou, pr6=entrou))

    def test_frase_que_so_cita_uma_pr_nao_segura(self):
        for corpo in ("Não depende da PR #5", "Depende da PR certa entrar", "O texto depende da PR: #5"):
            with self.subTest(corpo=corpo):
                self.assertIsNone(impedimento(corpo))

    def test_numero_que_nao_e_pr_pede_conserto_da_linha(self):
        achado = dependencia_de_pr.impedimento("Depende da PR: #5", falha(404))
        self.assertIn("#5 não é uma PR", achado.motivo)
        self.assertTrue(achado.saida)

    def test_falha_passageira_segura_e_tenta_de_novo_sem_comentar(self):
        def sem_gh(_):
            raise subprocess.CalledProcessError(1, "gh")

        for ler in (falha(502), sem_gh, lambda _: {}):
            achado = dependencia_de_pr.impedimento("Depende da PR: #5", ler)
            self.assertEqual(("não consegui conferir a PR #5", ""), tuple(achado))


class NaFila(unittest.TestCase):
    def livres(self, dependencia, comentarios=()):
        cliente, self.escrita = mock.Mock(repositorio=REPO), mock.Mock()
        cliente.pedir.side_effect = lambda _, rota: dependencia if rota == "pulls/5" else {"title": "Avulsa"}
        cliente.todas.side_effect = lambda rota: list(comentarios) if rota.endswith("comments") else []
        pedido = fila.Pedido(7, "01", frozenset({fila.ESPERA}), "Depende da PR: #5")
        with mock.patch("builtins.print"):
            return fila.livres(cliente, [pedido], 1, self.escrita)

    def test_so_fica_elegivel_depois_que_a_pr_entra(self):
        self.assertEqual(set(), self.livres(pr()))
        self.escrita.pedir.assert_not_called()
        self.assertEqual({7}, self.livres(pr("closed", True)))

    def test_pr_fechada_sem_entrar_avisa_na_issue_uma_vez(self):
        self.assertEqual(set(), self.livres(pr("closed")))
        metodo, rota, corpo = self.escrita.pedir.call_args.args
        self.assertEqual(("POST", "issues/7/comments"), (metodo, rota))
        self.assertIn("fechou sem entrar", corpo["body"])
        self.assertEqual(set(), self.livres(pr("closed"), [corpo]))
        self.escrita.pedir.assert_not_called()


class SemFila(unittest.TestCase):
    def liberar(self, dependencia, fila_ligada=""):
        dono = {"login": "dono", "id": 1}
        issue = {"number": 7, "state": "open", "user": dono, "body": "Depende da PR: #5"}
        evento = {"action": "labeled", "label": {"name": "agent:implement"}, "issue": issue, "sender": dono}
        respostas = {
            f"repos/{REPO}/collaborators/dono/permission": {"permission": "admin", "user": {"id": 1}},
            f"repos/{REPO}/issues/7": {**issue, "labels": [{"name": "agent:implement"}]},
            f"repos/{REPO}/pulls?state=open&per_page=100": [[]],
            f"repos/{REPO}/pulls/5": dependencia,
        }
        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.object(entrada, "gh", side_effect=lambda rota, *_: respostas[rota]),
            mock.patch.object(entrada, "execucoes_de_hoje", return_value=1),
            mock.patch("builtins.print"),
        ):
            Path(pasta, "evento").write_text(json.dumps(evento), encoding="utf-8")
            entrada.liberar(
                {
                    "GITHUB_EVENT_PATH": f"{pasta}/evento",
                    "GITHUB_REPOSITORY": REPO,
                    "GITHUB_OUTPUT": f"{pasta}/saida",
                    "GITHUB_RUN_ATTEMPT": "1",
                    "FABRICA_AGENTES": "ligada",
                    "FABRICA_FILA": fila_ligada,
                }
            )
            return Path(pasta, "saida").read_text(encoding="utf-8")

    def test_recusa_o_pedido_enquanto_a_pr_nao_entra(self):
        self.assertIn("motivo=espera a PR #5 entrar na main", self.liberar(pr()))
        self.assertEqual("liberado=sim\n", self.liberar(pr("closed", True)))

    def test_com_a_fila_ligada_quem_segura_e_a_admissao(self):
        self.assertEqual("liberado=sim\n", self.liberar(pr(), "ligada"))


if __name__ == "__main__":
    unittest.main()
