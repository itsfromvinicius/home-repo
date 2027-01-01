import re
import unittest
from unittest import mock

from scripts.fabrica import fila
from scripts.fabrica.test_fila import evento, issue
from scripts.fabrica.test_fluxos_dos_agentes import jobs

REPO = "equipe/projeto"
AGORA = "2026-01-01T10:00:00Z"


def disputar(chegadas):
    rodando, *novas = chegadas
    espera = []
    for numero in novas:
        fluxo, job = ("implement", "liberar") if numero else ("promote-queued", "promote")
        bloco = jobs(fluxo)[1][job].split("    concurrency:\n")[1].split("    runs-on:")[0]
        if "      queue: max\n" not in bloco:
            espera.clear()
        if len(espera) < 100:
            espera.append(numero)
    return [rodando, *espera]


class Admissao(unittest.TestCase):
    def setUp(self):
        self.cliente = mock.Mock(repositorio=REPO)
        self.escrita = mock.Mock()
        self.enterContext(mock.patch.object(fila, "criar_etiqueta"))
        self.duplicada = self.enterContext(mock.patch.object(fila.entrada, "duplicada", return_value=None))
        self.gh = self.enterContext(mock.patch.object(fila.entrada, "gh", return_value=[{"workflow_runs": []}]))
        self.enterContext(mock.patch.dict("os.environ", GITHUB_RUN_ID="925"))
        self.cliente.todas.return_value = []
        self.marcas = {fila.IMPLEMENTAR}
        self.cliente.pedir.side_effect = lambda *_: issue(*self.marcas)
        self.escrita.pedir.side_effect = self.escrever
        self.inicios = []
        self.eventos = []

    def escrever(self, metodo, caminho, dados=None):
        if metodo == "DELETE":
            marca = caminho.split("/")[-1]
            self.marcas.remove(marca)
            self.eventos.append(evento(marca, AGORA, "unlabeled"))
        elif caminho.endswith("/labels"):
            if fila.IMPLEMENTAR in dados["labels"] and fila.IMPLEMENTAR not in self.marcas:
                self.inicios.append(7)
            self.eventos.extend(evento(m, AGORA) for m in dados["labels"] if m not in self.marcas)
            self.marcas.update(dados["labels"])

    def promover(self, elegiveis=True):
        if not self.eventos:
            self.eventos.extend(evento(m, AGORA) for m in self.marcas)
        with (
            mock.patch.object(fila, "pode_pedir", return_value=bool),
            mock.patch.object(fila, "issues_com", return_value={7: issue(*self.marcas)}),
            mock.patch.object(self.cliente, "todas", return_value=self.eventos),
        ):
            pedidos = fila.pedidos(self.cliente, [], {})
        fila.reconciliar(self.cliente, self.escrita, fila.Fila(pedidos, {7} if elegiveis else set()), True)

    def test_so_a_ultima_promocao_elegivel_espera_fora_da_admissao(self):
        fluxo, partes = jobs("promote-queued")
        topo = fluxo.split("\njobs:")[0]
        condicao = partes["promote"].split("    if: >-\n")[1].split("    concurrency:")[0]
        reparo = "(github.event_name == 'schedule' || github.event_name == 'workflow_dispatch')"
        grupos = f"({reparo} && 'agent-recover-queued' || 'agent-promote-queued')"
        esperado = "${{ " + condicao.strip() + " && " + grupos + " || github.run_id }}"
        self.assertIn("\nconcurrency:\n", topo)
        grupo = topo.split("\nconcurrency:\n")[1]
        self.assertEqual(" ".join(grupo.split()), f"group: >- {' '.join(esperado.split())} cancel-in-progress: false")
        implementar, pedidos = jobs("implement")
        self.assertNotIn("agent-promote-queued", implementar)
        self.assertNotIn("agent-recover-queued", implementar)
        for job in (partes["promote"], pedidos["liberar"]):
            self.assertIn("      cancel-in-progress: false\n      queue: max\n", job)

    def test_promocao_comum_nao_substitui_recuperacao_de_admissao_orfa(self):
        topo = jobs("promote-queued")[0].split("\njobs:")[0]
        recuperam = re.findall(r"github.event_name == '([^']+)'", topo)
        for reparo, comum in (("schedule", "workflow_run"), ("workflow_dispatch", "issues")):
            with self.subTest(reparo=reparo, comum=comum):
                self.marcas = {fila.ESPERA, fila.IMPLEMENTAR}
                self.inicios.clear()
                self.varrer("workflow_run")
                self.assertEqual(self.inicios, [])
                pendentes = {}
                for evento in ["schedule", "workflow_run", "workflow_dispatch", "issues", reparo, comum]:
                    pendentes[evento in recuperam] = evento
                self.assertEqual(pendentes, {True: reparo, False: comum})
                for evento in pendentes.values():
                    self.varrer(evento)
                self.assertEqual(self.inicios, [7])

    def varrer(self, evento):
        pedido = fila.Pedido(7, AGORA, frozenset(self.marcas), ultima=AGORA)
        with (
            mock.patch.object(fila, "Cliente", side_effect=[self.cliente, self.escrita]),
            mock.patch.object(fila, "issues_com", return_value={}),
            mock.patch.object(fila, "prs_abertas", return_value=[]),
            mock.patch.object(fila, "pedidos", return_value=[pedido]),
            mock.patch.object(fila.achado, "descartar", return_value=[pedido]),
            mock.patch.object(fila, "livres", return_value={7}),
            mock.patch.object(fila.entrada, "execucoes_de_hoje", return_value=0),
        ):
            fila.main({"FILA_PAT": "x", "BASE_REF": "main", "GITHUB_EVENT_NAME": evento}, "promover")

    def test_cinco_admissoes_e_uma_promocao(self):
        for ordem in ([*range(7, 12), None], [*range(7, 11), None, 11], [None, *range(7, 12)]):
            with self.subTest(ordem=ordem):
                self.conferir_ordem(ordem)

    def conferir_ordem(self, ordem):
        ativas = []
        for n in disputar(ordem):
            if n is None:
                self.execucao("pending")
                self.promover()
                continue
            pedido = fila.Pedido(n, AGORA, frozenset(self.marcas))
            if fila.admitir(self.cliente, self.escrita, pedido, min(fila.sobras(len(ativas), 0).values())):
                ativas.append(n)
        self.assertEqual(ativas + self.inicios, [*range(7, 12)])
        self.assertEqual(min(fila.sobras(len(ativas), 0).values()), 0)

    def execucao(self, estado):
        item = {"display_title": "Implementar issue #7", "status": estado}
        self.gh.side_effect = lambda caminho, *_: [
            {"workflow_runs": []},
            {"workflow_runs": [item] if f"status={estado}&" in caminho else []},
        ]

    def test_espera_pendente_ou_em_andamento_mesmo_sem_vaga(self):
        for estado in ("requested", "waiting", "pending", "queued", "in_progress"):
            self.execucao(estado)
            self.promover()
            self.promover(False)
            self.escrita.pedir.assert_not_called()

    def test_orfa_tem_uma_reposicao_depois_bloqueio_com_link(self):
        self.promover()
        self.assertEqual(self.inicios, [7])
        self.promover()
        self.assertEqual(self.inicios, [7])
        self.assertEqual(self.marcas, {"agent:blocked"})
        (nota,) = [c.args[2]["body"] for c in self.escrita.pedir.call_args_list if c.args[1].endswith("/comments")]
        self.assertIn("https://github.com/equipe/projeto/actions/runs/925", nota)
        self.assertIn("admissão", nota)

    def test_espera_normal_nao_consume_reposicao(self):
        antes = "2026-01-01T09:00:00Z"
        self.eventos = [
            evento(fila.IMPLEMENTAR, antes),
            evento(fila.ESPERA, antes),
            evento(fila.IMPLEMENTAR, antes, "unlabeled"),
            evento(fila.IMPLEMENTAR, AGORA),
            evento(fila.ESPERA, AGORA, "unlabeled"),
        ]
        sucesso = {"display_title": "Implementar issue #7", "created_at": antes}

        def consultar(caminho, *_):
            if "status=success" in caminho:
                self.assertIn("created=2026-01-01T09%3A00%3A00Z..2026-01-01T10%3A00%3A00Z", caminho)
                return [{"workflow_runs": []}, {"workflow_runs": [sucesso]}]
            return [{"workflow_runs": []}]

        self.gh.side_effect = consultar
        self.promover()
        self.assertEqual(self.inicios, [7])
        self.assertNotIn("agent:blocked", self.marcas)

    def test_pedido_novo_nao_herda_perdas_mesmo_no_mesmo_segundo(self):
        self.eventos = [
            evento(fila.IMPLEMENTAR, AGORA),
            evento(fila.IMPLEMENTAR, AGORA, "unlabeled"),
            evento(fila.IMPLEMENTAR, AGORA),
        ]
        self.promover()
        self.assertEqual(self.inicios, [7])

    def test_recusa_do_porteiro_na_reposicao_nao_deixa_pedido_na_fila(self):
        liberar = jobs("implement")[1]["liberar"]
        recusa = liberar.split("Explain an unused request")[1].split("Admit the ticket")[0]
        self.assertIn("contains(github.event.issue.labels.*.name, 'agent:queued')", recusa)
        self.assertIn('if [ "$REPOSTO" = true ]; then marcas+=,agent:queued; fi', recusa)
        self.assertIn("retirar ${marcas//,/ }", recusa)

    def test_paradas_nao_reabrem(self):
        for marca in ("agent:blocked", "needs-a-human"):
            self.marcas = {fila.IMPLEMENTAR, marca}
            self.promover()
            self.escrita.pedir.assert_not_called()

    def test_pr_aberta_entre_leituras_ou_evento_recente_nao_repetem(self):
        self.duplicada.return_value = "PR aberta"
        self.promover()
        self.duplicada.assert_called_once_with(REPO, 7)
        self.duplicada.return_value = None
        novo = fila.Pedido(7, AGORA, frozenset(self.marcas), ultima="2099-01-01T10:00:00Z")
        fila.reconciliar(self.cliente, self.escrita, fila.Fila([novo], {7}), True)
        self.escrita.pedir.assert_not_called()

    def test_sem_pr_da_fabrica_e_sem_implementacao(self):
        pr = {"head": {"ref": "agent/issue-7-123"}}
        with mock.patch.object(fila, "issues_com", return_value={7: issue(fila.IMPLEMENTAR)}):
            self.assertEqual(fila.pedidos(self.cliente, [pr], {}), [])
            self.assertEqual(fila.pedidos(self.cliente, [], {7}), [])
