import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.test_crew import CrewCase
from scripts.test_crew_vigia import check, pr

A, B = "a" * 40, "b" * 40
OK = check("build", "SUCCESS")
ERRO = check("build", "FAILURE")


def registro(head=A):
    corpo = f"Veredito: CLEAN\nHead: {head}\nAutor: um\nRevisor: dois\nRisco: baixa\nAchados: 0"
    return dict(body=corpo, state="COMMENTED", commit=dict(oid=head), authorAssociation="MEMBER")


class Fim(CrewCase):
    def setUp(self):
        super().setUp()
        self.a = self.add_worker("um", "painel-1")
        self.b = self.add_worker("dois", "painel-2", branch="pi/outra")
        self.prs = self.crew.module("crew_prs")
        self.recibo = self.crew.module("crew_recibo")
        self.sessoes = Path(self.tmp, "sessoes")
        self.sessoes.mkdir()
        os.environ["PI_CODING_AGENT_SESSION_DIR"] = str(self.sessoes)
        self.enviados = []
        self.alertas = []
        self.crew.send = lambda passo, painel, texto: self.enviados.append((painel, texto))
        self.crew.tell_chief = lambda p, t, c="chief": self.alertas.append((c, t))
        self.lista = {}
        self.prs.repos_abertos = lambda: {r: r for r in self.lista}
        self.prs.buscar = lambda r: self.lista[r]
        self.crew.module("crew_revisor_auto").abrir = lambda *_: set()
        os.environ["CREW_FIM_PR"] = "1"

    def entrada(self, nome, cod, papel="user"):
        mensagem = dict(role=papel, content=self.recibo.marca(cod))
        with (self.sessoes / f"rodada_{nome}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(type="message", message=mensagem)) + "\n")

    def esperar(self, evento="ci", quem="um", head=A):
        with patch.dict(os.environ, CREW_AGENT_NAME=quem):
            return self.crew.module("crew_fim_pr").comando(SimpleNamespace(alvo="Test#12", evento=evento, head=head))[
                "id"
            ]

    def rodada(self, *itens, outro=()):
        self.lista = {"Test": list(itens), "Outro": list(outro)}
        self.clock.now += 121
        self.prs.refresh()

    def livro(self):
        return self.crew.module("crew_fim_pr").ler()["esperas"]

    def test_cli_inscreve_quem_chamou_uma_vez(self):
        cmd = [sys.executable, "-B", self.crew.__file__, "esperar-pr"]
        self.assertIn("revisao", subprocess.check_output([*cmd, "--help"], text=True))
        env = dict(os.environ, CREW_AGENT_NAME="um")
        args = [*cmd, "Test#12", A, "ci"]
        primeira = json.loads(subprocess.check_output(args, env=env))
        self.assertEqual(primeira, json.loads(subprocess.check_output(args, env=env)))
        self.assertEqual(list(self.livro()), [primeira["id"]])
        self.assertEqual(self.livro()[primeira["id"]]["nome"], "um")

    def test_inscricao_durante_busca_sobrevive_ao_reinicio(self):
        def coletar(repo):
            if repo != "Test":
                return []
            self.esperar(head=B)
            self.crew.MODULES.pop("crew_fim_pr")
            return [pr(checks=[OK])]

        with patch.object(self.prs, "buscar", side_effect=coletar):
            self.rodada()
        self.assertFalse(self.enviados)
        self.rodada(pr(checks=[OK]))
        self.assertFalse(self.enviados)
        self.rodada(pr(head=B, checks=[ERRO]))
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("CI falhou", self.enviados[0][1])

    def test_coleta_em_voo_preserva_resultado_para_inscricao_anterior(self):
        self.esperar()

        def buscar(repo):
            if repo != "Test":
                return []
            self.esperar("merge", "dois", B)
            return [pr(checks=[ERRO])]

        with patch.object(self.prs, "buscar", side_effect=buscar):
            self.rodada()
        self.assertEqual([p for p, _ in self.enviados], ["painel-1"])
        self.assertIn("CI falhou", self.enviados[0][1])
        self.rodada(pr(head=B, state="MERGED"))
        self.assertIn("mesclada", self.enviados[-1][1])

    def test_marca_em_worker_com_sufixo_nao_confirma(self):
        cod = self.esperar()
        self.rodada(pr(checks=[OK]))
        self.add_worker("um-2", "painel-3")
        self.entrada("um-2", cod)
        self.rodada()
        self.assertFalse(self.livro()[cod].get("recibo"))
        self.crew.write_meta(dict(self.a, conversa="um-3"))
        self.entrada("um-3", cod)
        self.rodada()
        self.assertTrue(self.livro()[cod]["recibo"])
        self.assertEqual(len(self.enviados), 1)

    def test_recibo_tardio_de_retomada_registrada(self):
        self.crew.write_meta(dict(self.a, conversa="um-2"))
        self.crew.emit("resumed", "um", conversa="um-2")
        cod = self.esperar()
        self.rodada(pr(checks=[OK]))
        self.crew.write_meta(dict(self.a, conversa="um-3"))
        self.entrada("um-2", cod)
        self.rodada()
        self.assertTrue(self.livro()[cod]["recibo"])

    def test_apos_erro_reenvia_so_a_mudanca_atual(self):
        cod = self.esperar()
        self.esperar("merge")
        self.rodada(pr())
        with patch.object(self.crew, "send", side_effect=OSError):
            self.rodada(pr(head=B))
        self.crew.MODULES.pop("crew_fim_pr")
        self.rodada(pr(head="c" * 40))
        self.entrada("um", cod)
        self.rodada(pr(head="c" * 40))
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("c" * 40, self.enviados[0][1])
        self.assertNotIn(B, self.enviados[0][1])
        self.assertEqual(len(self.alertas), 1)
        self.assertTrue(self.livro()[cod]["recibo"])

    def test_recebe_falha_uma_vez_apos_reinicio(self):
        cod = self.esperar()
        self.assertEqual(self.esperar(), cod)
        self.rodada(pr(checks=[ERRO]))
        self.assertIn("falhou", self.enviados[0][1])
        self.assertIn(self.recibo.marca(cod), self.enviados[0][1])
        self.crew.MODULES.pop("crew_fim_pr")
        self.entrada("um", cod)
        self.rodada(pr(checks=[ERRO]))
        self.assertTrue(self.livro()[cod]["recibo"])
        self.assertEqual(len(self.enviados), 1)
        self.assertFalse(self.alertas)

    def test_revisao_exige_head_autor_e_formato(self):
        self.esperar("revisao", "dois")
        errado = dict(registro(), commit=dict(oid=B))
        mesmo = dict(registro(), body=registro()["body"].replace("dois", "um"))
        self.rodada(
            pr(
                reviews=[
                    errado,
                    mesmo,
                    registro(B),
                    dict(registro(), state="DISMISSED"),
                    dict(registro(), authorAssociation="NONE"),
                ],
                checks=[OK],
            )
        )
        self.assertFalse(self.enviados)
        self.rodada(pr(reviews=[registro()], checks=[OK]))
        self.assertIn("CLEAN", self.enviados[0][1])
        self.assertEqual(self.enviados[0][0], "painel-2")

    def test_mesmo_numero_dois_repos_e_eventos(self):
        self.esperar()
        self.esperar("merge", "dois")
        self.rodada(pr(), outro=[pr(state="MERGED", checks=[OK])])
        self.assertFalse(self.enviados)
        self.rodada(pr(checks=[OK]))
        self.assertEqual([p for p, _ in self.enviados], ["painel-1"])
        self.rodada(pr(state="MERGED", checks=[OK]))
        self.assertEqual([p for p, _ in self.enviados], ["painel-1", "painel-2"])

    def test_head_novo_anula_e_nao_aceita_coleta_velha(self):
        self.esperar()
        self.esperar("merge")
        self.rodada(pr())
        self.rodada(pr(head=B, checks=[OK]))
        self.assertEqual(len(self.enviados), 1)
        self.assertIn("mudou", self.enviados[0][1])
        self.esperar("merge", head=B)
        self.rodada(pr(state="MERGED", checks=[OK]))
        self.assertEqual(len(self.enviados), 1)
        self.rodada(pr(head=B, state="MERGED"))
        self.assertEqual(len(self.enviados), 2)
        self.assertIn(B, self.enviados[-1][1])

    def test_sem_recibo_escala_so_uma_vez_e_sem_conteudo(self):
        cod = self.esperar()
        self.rodada(pr(checks=[OK]))
        self.entrada("dois", cod)
        self.entrada("um", cod, "assistant")
        for _ in range(5):
            self.rodada(pr(checks=[OK]))
        self.assertEqual(len(self.enviados), 1)
        self.assertEqual(len(self.alertas), 1)
        caixa, texto = self.alertas[0]
        self.assertEqual(caixa, "chief")
        self.assertIn(cod, texto)
        self.assertNotRegex(texto, r"Test|painel|build|um\b|#12")
        self.assertFalse(self.livro()[cod].get("recibo"))
        self.entrada("um", cod)
        self.rodada()
        self.assertTrue(self.livro()[cod]["recibo"])

    def test_erro_no_envio_tenta_de_novo_sem_nova_escalada(self):
        cod = self.esperar()
        with patch.object(self.crew, "send", side_effect=OSError):
            self.rodada(pr(checks=[OK]))
        self.assertTrue(self.alertas)
        self.crew.MODULES.pop("crew_fim_pr")
        self.rodada()
        self.assertIn(cod, self.enviados[0][1])
        self.entrada("um", cod)
        self.rodada()
        self.assertTrue(self.livro()[cod]["recibo"])
        self.assertEqual(len(self.alertas), 1)

    def test_nome_reutilizado_nao_recebe(self):
        self.esperar()
        self.crew.write_meta(dict(self.a, started="outra"))
        self.rodada(pr(checks=[OK]))
        self.assertFalse(self.enviados)
        self.assertEqual(len(self.alertas), 1)

    def test_sem_autor_ou_com_dois_nao_inventa_envio(self):
        self.crew.write_meta(dict(self.b, branch=self.a["branch"]))
        self.rodada(pr(isCrossRepository=False), pr(13, headRefName="solta", isCrossRepository=False))
        self.rodada(
            pr(checks=[OK], isCrossRepository=False), pr(13, headRefName="solta", checks=[OK], isCrossRepository=False)
        )
        self.assertFalse(self.enviados)
        self.assertFalse(self.alertas)
        self.assertFalse([e for e in self.events() if e["kind"].startswith("pr_ready")])

    def test_so_autor_inequivoco_apos_transicao(self):
        self.rodada(pr(isCrossRepository=False))
        self.rodada(pr(checks=[OK], isCrossRepository=False))
        self.rodada(pr(checks=[OK], isCrossRepository=False))
        self.assertEqual([p for p, _ in self.enviados], ["painel-1"])

    def test_fork_nao_e_do_worker_da_branch_homonima(self):
        self.rodada(pr(isCrossRepository=True))
        self.rodada(pr(checks=[OK], isCrossRepository=True))
        self.assertFalse(self.enviados)

    def test_espera_nova_antes_da_primeira_coleta_do_head(self):
        self.rodada(pr())
        self.esperar(head=B)
        self.rodada(pr(checks=[OK]))
        self.assertFalse(self.enviados)
        self.rodada(pr(head=B, checks=[ERRO]))
        self.assertIn("falhou", self.enviados[0][1])

    def test_aguarda_o_compilador_durante_a_validacao(self):
        self.esperar()
        controle = check(self.prs.REGISTRO, "FAILURE")
        compilador = dict(name="compilar-lanterna", status="IN_PROGRESS")
        for etapa in ([controle], [controle, compilador]):
            self.rodada(pr(checks=etapa))
            self.assertFalse(self.enviados)
        self.rodada(pr(checks=[controle, check("compilar-lanterna", "SUCCESS")]))
        self.assertIn("sem falha", self.enviados[0][1])

    def test_falha_de_coleta_nao_reaproveita_verde(self):
        self.rodada(pr(checks=[OK]))
        self.esperar()
        with patch.object(self.prs, "buscar", side_effect=ValueError):
            self.rodada(pr())
        self.assertFalse(self.enviados)

    def test_nao_reabre_revisor(self):
        self.crew.write_meta(dict(self.a, type="review"))
        with self.assertRaises(self.crew.Fail):
            self.esperar()

    def test_alarme_real_segue_para_o_chief(self):
        self.crew.module("crew_vigia").avisar(None, [dict(kind="error", worker="um", texto="pane caiu")])
        self.assertIn("pane caiu", self.alertas[0][1])

    def test_erro_na_leitura_nao_baixa_nem_repete(self):
        cod = self.esperar()
        self.rodada(pr(checks=[ERRO]))
        self.entrada("um", cod)
        with patch.object(self.recibo, "entrou_worker", side_effect=OSError):
            self.rodada()
            self.assertFalse(self.livro()[cod].get("recibo"))
        self.rodada()
        self.assertTrue(self.livro()[cod]["recibo"])
        self.assertEqual(len(self.enviados), 1)

    def test_resultado_antigo_nao_vence_rodada_mais_nova(self):
        self.esperar()
        self.rodada(pr(updatedAt="2026-10-10T01:02:03Z"))
        self.rodada(pr(updatedAt="2026-10-10T01:02:02Z", checks=[OK]))
        self.assertFalse(self.enviados)
        self.rodada(pr(updatedAt="2026-10-10T01:02:04Z", checks=[ERRO]))
        self.assertIn("falhou", self.enviados[0][1])

    def test_prazo_sem_esperar_proxima_coleta(self):
        self.esperar()
        self.rodada(pr(checks=[ERRO]))
        fim = self.crew.module("crew_fim_pr")
        self.clock.now += fim.PRAZO - 1
        self.assertTrue(fim.rodada({}, []))
        self.assertFalse(self.alertas)
        self.clock.now += 1
        self.assertTrue(fim.rodada({}, []))
        self.assertEqual(len(self.alertas), 1)

    def test_erro_apos_receber_confere_antes_do_retry(self):
        cod = self.esperar()

        def aceitou(*args):
            self.entrada("um", cod)
            raise OSError

        with patch.object(self.crew, "send", side_effect=aceitou):
            self.rodada(pr(checks=[OK]))
        self.rodada()
        self.assertFalse(self.enviados)
        self.assertTrue(self.livro()[cod]["recibo"])

    def test_sem_recebedor_compativel_mantem_fluxo(self):
        del self.recibo.entrou_worker
        with self.assertRaises(self.crew.Fail):
            self.esperar()
        self.rodada(pr())
        self.rodada(pr(checks=[OK]))
        self.assertIn("pr_ready_review", [e["kind"] for e in self.events()])

    def test_sem_opt_in_nao_altera_fluxo(self):
        os.environ.pop("CREW_FIM_PR")
        self.rodada(pr())
        self.rodada(pr(checks=[OK]))
        self.assertFalse(self.enviados)
        self.assertIn("pr_ready_review", [e["kind"] for e in self.events()])
