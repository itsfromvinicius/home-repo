import unittest
from pathlib import Path

from scripts.prova_dos_checks import agregado, formato


class FilaDosFreios(unittest.TestCase):
    def setUp(self):
        self.texto = (Path(__file__).resolve().parents[2] / agregado.WORKFLOW).read_text(encoding="utf-8")
        self.jobs = formato.jobs(self.texto)
        topo = formato.campos(self.texto.splitlines(), 0)
        self.eventos = formato.mapa(topo["on"], "on", 2)

    def pesados(self, evento, valor, rascunho=None):
        gatilho = formato.mapa(self.eventos[evento], evento, 4)
        campo = "branches" if evento == "push" else "types"
        self.assertIn(valor, formato.lista(gatilho[campo], campo))
        condicoes = {
            "github.event_name == 'push'": evento == "push",
            "github.event.pull_request.draft == false": rascunho is False,
            "true": True,
            "false": False,
        }
        total = 0
        for nome in ("testes", "navegador"):
            job = formato.mapa(self.jobs[nome], nome, 4)
            expressao = formato.escalar(job["if"], "if") if "if" in job else "true"
            if any(condicoes[termo] for termo in expressao.split(" || ")):
                estrategia = formato.mapa(job["strategy"], "strategy", 6)
                matriz = formato.mapa(estrategia["matrix"], "matrix", 8)
                total += len(formato.lista(matriz["parte"], "parte"))
        return total

    def test_rascunho_nao_ocupa_as_matrizes(self):
        for acao in ("opened", "reopened", "synchronize", "converted_to_draft"):
            self.assertEqual(self.pesados("pull_request", acao, True), 0)

    def test_pronta_exige_todas_as_partes_e_recusa_ate_skipped(self):
        for acao in ("opened", "reopened", "synchronize"):
            self.assertEqual(self.pesados("pull_request", acao, False), 7)
        parecer = agregado.julgar(self.texto)
        self.assertEqual(parecer.veredito, agregado.ACEITO, parecer.motivos)
        self.assertEqual((parecer.combinacoes, parecer.verdes), (125, 1))

    def test_sair_do_rascunho_dispara_mesmo_sem_novo_commit(self):
        self.assertEqual(self.pesados("pull_request", "ready_for_review", False), 7)

    def test_push_na_main_mantem_todos_os_testes(self):
        self.assertEqual(self.pesados("push", "main"), 7)

    def test_as_matrizes_nao_serializam_prs_distintas(self):
        for nome in ("testes", "navegador"):
            self.assertNotIn("concurrency", formato.mapa(self.jobs[nome], nome, 4))
