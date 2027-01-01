import unittest
from unittest.mock import patch

from scripts.fabrica import cota_etapa as cota, entrada, estado


class Cota(unittest.TestCase):
    def setUp(self):
        self.agora = 1800000000
        self.fila = {7: {"agent:research-queued"}, 8: {"agent:explore-queued"}}
        self.comentarios = {7: [], 8: []}
        self.emitidos = []
        self.repositorio = "org/projeto"

    def pedir(self, metodo, caminho, dados=None):
        if caminho.startswith("actions/workflows/"):
            return {"workflow_runs": getattr(self, "ativas", [])}
        _, n, *fim = caminho.split("/")
        n = int(n)
        if metodo == "GET":
            return dict(number=n, state="open", labels=[{"name": m} for m in self.fila[n]], user={"id": 1})
        if fim[0] == "comments":
            self.comentarios[n].append(dict(body=dados["body"], user={"id": 1}))
        elif metodo == "DELETE":
            self.fila[n].remove(fim[1])
        else:
            marca = dados["labels"][0]
            self.fila[n].add(marca)
            if marca in estado.ETAPAS:
                self.emitidos.append(n)

    def todas(self, caminho):
        return self.comentarios[int(caminho.split("/")[1])]

    def recusar(self, n=7, reset=0):
        self.fila[n] = {estado.ATIVA} | (self.fila[n] & {cota.SONDA})
        cota.esperar(
            self,
            n,
            cota.Recusa("agent:research" if n == 7 else "agent:explore", reset, "url"),
            cota.Relogio(self.agora, 1),
        )

    def promover(self):
        with (
            patch.object(entrada, "livre", return_value=True),
            patch.object(entrada, "permissao_por_id", return_value="write"),
        ):
            cota.retomar(self, self, [7, 8], cota.Relogio(self.agora, 1))

    def test_so_uma_apos_renovacao_e_as_outras_depois_do_sucesso(self):
        for n in self.fila:
            self.recusar(n, self.agora + 200)
        self.agora += 199
        self.promover()
        self.assertEqual(self.emitidos, [])
        self.agora += 1
        self.promover()
        self.promover()
        self.assertEqual(self.emitidos, [7])
        self.assertEqual(self.fila[7], {"agent:research", cota.SONDA})
        self.fila[7].clear()
        self.promover()
        self.assertEqual(self.emitidos, [7, 8])

    def test_sem_horario_espacos_e_parada_na_terceira(self):
        inicio = self.agora
        self.recusar()
        self.recusar(8)
        for i, h in enumerate((1, 5, 24)):
            self.agora = inicio + h * 3600 - 1
            self.promover()
            self.assertEqual(len(self.emitidos), i)
            self.agora += 1
            self.promover()
            self.assertEqual(self.emitidos, [7] * (i + 1))
            self.recusar()
        self.assertEqual(self.fila[7], {estado.BLOQUEIO, cota.SONDA})
        self.assertIn("cota", self.comentarios[7][-1]["body"])
        self.assertIn("chief", self.comentarios[7][-1]["body"])

    def test_sonda_de_outra_etapa_tem_precedencia_sobre_a_fila(self):
        self.recusar(7)
        self.recusar(8)
        self.fila[8].add(cota.SONDA)
        self.agora += 3600
        self.ciclo()
        self.assertEqual(self.emitidos, [8])
        self.assertEqual(self.fila[7], {"agent:research-queued"})

    def ciclo(self):
        def marcadas(cliente, marca, *, incluir_fechadas=False):
            return {n: self.pedir("GET", f"issues/{n}") for n in self.fila if marca in self.fila[n]}

        with (
            patch.object(cota, "Cliente", return_value=self),
            patch.object(cota.fila, "issues_com", side_effect=marcadas),
            patch.object(cota.time, "time", return_value=self.agora),
            patch.object(cota.subprocess, "check_output", return_value=b"1"),
            patch.object(entrada, "execucoes_de_hoje", return_value=0),
            patch.object(entrada, "livre", return_value=True),
            patch.object(entrada, "permissao_por_id", return_value="write"),
        ):
            cota.promover({"FILA_PAT": "teste"})

    def test_sonda_bloqueada_por_outro_motivo_nao_prende_a_outra_etapa(self):
        for motivo in ("timeout", "changed"):
            with self.subTest(motivo=motivo):
                self.setUp()
                for n in self.fila:
                    self.recusar(n, self.agora + 60)
                self.agora += 60
                self.ciclo()
                self.ciclo()
                self.assertEqual(self.emitidos, [7])
                self.fila[7] = {estado.BLOQUEIO, cota.SONDA, "produto"}
                self.pedir("POST", "issues/7/comments", {"body": cota.entrada.AVISO + motivo})
                for _ in range(3):
                    self.agora += 86400
                    self.ciclo()
                    self.assertEqual(self.emitidos, [7, 8])
                self.assertEqual(self.fila[7], {estado.BLOQUEIO, "produto"})

    def test_tres_recusas_nao_liberam_outra_sonda(self):
        self.recusar()
        self.recusar(8)
        for _ in range(3):
            self.agora += 86400
            self.ciclo()
            self.recusar()
        self.agora += 86400
        self.ciclo()
        self.assertEqual(self.emitidos, [7, 7, 7])
        self.assertEqual(self.fila[7], {estado.BLOQUEIO, cota.SONDA})

    def test_respeita_vaga_recibo_e_autoria(self):
        self.recusar()
        self.agora += 3600
        self.ativas = [{"status": "in_progress", "display_title": "agent:research #9"}]
        self.promover()
        self.assertEqual(self.emitidos, [])
        self.ativas = []
        self.comentarios[7][0]["user"]["id"] = 21
        self.promover()
        self.assertEqual(self.emitidos, [])

    def test_recusa_pura_nao_gasta_o_teto(self):
        run = {"id": 10, "path": ".github/workflows/agent-research.yml", "conclusion": "success"}
        passo = {"name": "Quota only", "conclusion": "success"}
        with patch.object(entrada, "gh", return_value={"jobs": [{"name": "etapa / apply", "steps": [passo]}]}):
            self.assertFalse(entrada.gastou("org/p", run))
            passo["conclusion"] = "skipped"
            self.assertTrue(entrada.gastou("org/p", run))
