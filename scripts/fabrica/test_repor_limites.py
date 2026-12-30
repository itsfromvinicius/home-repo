import os
import unittest
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_passo import HEAD, VELHO, registro
from scripts.fabrica.test_repor import COMENTARIOS, FIX, PR, REVIEW, ROTA, Cenario, pagina, rodada


class Limites(Cenario):
    def test_execucao_de_outro_commit_nao_conta_como_revisao_deste(self):
        self.r[ROTA] = pagina(rodada("completed", "f" * 40))
        self.agenda()
        self.assertEqual(self.edicoes(), [("--remove-label", REVIEW), ("--add-label", REVIEW)])
        self.preparar()
        self.r[ROTA] = pagina(rodada("completed", "f" * 40))
        self.r[PR]["labels"].append(dict(name="agent:blocked"))
        self.agenda()
        self.assertIn("preso sem execução", self.r[COMENTARIOS][0]["body"])

    def test_teto_do_dia_passado_nao_repoe(self):
        for usadas, edicoes in ((1, 2), (2, 0), (3, 0)):
            with self.subTest(usadas=usadas), patch.dict(os.environ, FABRICA_TETO="2"):
                self.preparar()
                self.hoje.return_value = usadas
                self.agenda()
                self.assertEqual(len(self.edicoes()), edicoes)

    def test_conta_do_dia_segue_o_interruptor_da_fila(self):
        for valor, ligada in (("ligada", True), ("", False)):
            with self.subTest(valor=valor), patch.dict(os.environ, FABRICA_FILA=valor):
                self.preparar()
                self.agenda()
                self.assertIs(self.hoje.call_args.args[1], ligada)

    def test_recibo_com_outro_texto_nao_retira(self):
        def editar(metodo, rota, corpo=None):
            resultado = pedir(metodo, rota, corpo)
            if metodo == "POST" and rota == COMENTARIOS:
                recibo = self.r[COMENTARIOS][-1]
                recibo["body"] = recibo["body"].splitlines()[0] + "\n" + texto
            return resultado

        for texto in ("Alterado", "Texto trocado"):
            with self.subTest(texto=texto):
                self.preparar()
                pedir = self.api.pedir
                with patch.object(self.api, "pedir", side_effect=editar):
                    self.agenda()
                self.assertIn(texto, passo.reposta(self.api, self.r[PR])["body"])
                self.assertFalse(self.edicoes())

    def test_agenda_preserva_falha_do_conserto_encerrado(self):
        self.r[PR]["labels"] = [dict(name="needs-a-human"), dict(name="agent:in-progress")]
        self.r[FIX] = pagina(dict(rodada("completed", HEAD), conclusion="failure"))
        passo.automatico(self.api, 12, "falha-parada", HEAD)
        antes = self.r[COMENTARIOS][0]["body"]
        self.agenda()
        self.assertIn("a execução falhou", antes)
        self.assertIn("Quem resolve: chief", antes)
        self.assertEqual(self.r[COMENTARIOS][0]["body"], antes)

    def test_clean_sem_execucao_nao_manda_aguardar(self):
        self.r[PR]["labels"].append(dict(name="needs-a-human"))
        self.r[PR + "/reviews"] = [dict(registro(HEAD), commit_id=HEAD)]
        self.r[ROTA] = pagina()
        self.agenda()
        self.assertIn("Quem resolve: chief", self.r[COMENTARIOS][0]["body"])
        self.assertNotIn("Aguardar", self.r[COMENTARIOS][0]["body"])

    def test_revisao_pulada_nao_foi_iniciada(self):
        self.r[PR]["labels"].append(dict(name="agent:blocked"))
        for fim in ("skipped", "success"):
            with self.subTest(fim=fim):
                self.r[ROTA] = pagina(dict(rodada("completed", HEAD), conclusion=fim))
                self.r["actions/runs/1/jobs?per_page=100"] = dict(
                    total_count=1, jobs=[dict(name="review", conclusion="skipped")]
                )
                self.agenda()
                self.assertIn("preso sem execução", self.r[COMENTARIOS][0]["body"])

    def test_so_o_fluxo_e_commit_certos_provam_atividade(self):
        for marca, fluxo, outro in ((REVIEW, ROTA, FIX), ("agent:implement", FIX, ROTA)):
            alheias = [pagina(rodada("in_progress", sha)) for sha in (VELHO, "f" * 40)]
            for lote in (pagina(), *alheias, dict(pagina(), total_count=1)):
                with self.subTest(marca=marca, lote=lote):
                    self.preparar()
                    self.r[PR]["labels"] = [dict(name="needs-a-human"), dict(name=marca)]
                    self.r[fluxo] = lote
                    self.r[outro] = pagina(rodada("in_progress", HEAD))
                    self.agenda()
                    texto = self.r[COMENTARIOS][0]["body"]
                    self.assertIn("Quem resolve: chief", texto)
                    self.assertNotIn("em curso", texto)

    def test_historico_incompleto_nao_afirma_que_a_revisao_faltou(self):
        self.r[PR]["labels"].append(dict(name="needs-a-human"))
        self.r[ROTA] = dict(pagina(), total_count=1)
        self.agenda()
        self.assertIn("bloqueio com reserva", self.r[COMENTARIOS][0]["body"])


if __name__ == "__main__":
    unittest.main()
