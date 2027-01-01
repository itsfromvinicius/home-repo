from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_espera as espera
from scripts.fabrica.apoio_atualiza_pr import AGORA, AtualizaLocal
from scripts.fabrica import atualiza_pr as pr


class Espera(AtualizaLocal):
    def setUp(self):
        super().setUp()
        self.sleep = self.enterContext(patch.object(espera, "sleep"))

    def responder(self, *estados):
        fila, ler = list(estados), self.cliente.ler

        def lido(numero):
            self.cliente.prs[numero]["estado"] = fila.pop(0) if len(fila) > 1 else fila[0]
            return ler(numero)

        return patch.object(self.cliente, "ler", side_effect=lido)

    def preparar(self, *estados):
        self.abrir(1, "compartilhado.txt", estado=estados[0])
        self.principal("compartilhado.txt")
        with self.responder(*estados):
            return pr.preparar(self.cliente, AGORA)

    def test_desconhecido_que_vira_conflito_entra_na_fila(self):
        self.assertEqual([1], [item["numero"] for item in self.preparar("UNKNOWN", "UNKNOWN", "DIRTY")])

    def test_sempre_desconhecido_para_no_limite_e_diz_o_motivo(self):
        with patch.object(pr, "pular", wraps=pr.pular) as pular:
            self.assertEqual([], self.preparar("UNKNOWN"))
        pular.assert_called_once_with(1, "sem conflito confirmado pelo GitHub (UNKNOWN)")
        self.assertEqual([espera.SEGUNDOS] * espera.VEZES, [um.args[0] for um in self.sleep.call_args_list])

    def test_o_limite_vale_para_a_rodada_inteira(self):
        for numero in (1, 2, 3):
            self.abrir(numero, estado="UNKNOWN")
        pr.preparar(self.cliente, AGORA)
        self.assertEqual(espera.VEZES, self.sleep.call_count)

    def test_outro_estado_ou_pr_travada_nao_espera(self):
        self.abrir(1, estado="BLOCKED")
        self.abrir(2, estado="UNKNOWN", etiquetas=("do-not-merge",))
        pr.preparar(self.cliente, AGORA)
        self.sleep.assert_not_called()

    def test_espera_do_sim_nao_impede_o_conflito(self):
        self.abrir(1, estado="DIRTY", etiquetas=("needs-a-human",))
        item, detalhe = self.cliente.ler(1)
        self.assertIn("travada", espera.impedimento(item, detalhe, "main", self.cliente.repo))
        self.assertIsNone(espera.impedimento(item, dict(detalhe, espera_sim=True), "main", self.cliente.repo))

    def test_fim_de_execucao_dos_agentes_pergunta_de_novo(self):
        pasta = Path(__file__).parents[2] / ".github/workflows"
        fluxo = (pasta / "agent-promote-behind.yml").read_text(encoding="utf-8")
        ouvidos = fluxo[fluxo.index("workflow_run:") : fluxo.index("types: [completed]")]
        for nome in ("implement", "review", "implement-pr"):
            titulo = (pasta / f"agent-{nome}.yml").read_text(encoding="utf-8").splitlines()[0]
            self.assertIn(f"- {titulo.removeprefix('name: ')}\n", ouvidos)
        self.assertEqual(2, fluxo.count("workflow_run.conclusion"))
