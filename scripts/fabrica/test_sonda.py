import subprocess
import unittest
from datetime import datetime, UTC
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import cota_etapa as cota, entrada, estado, porteiro, test_cota_etapa
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from textwrap import dedent


class Rodada(unittest.TestCase):
    def setUp(self):
        self.api = test_cota_etapa.Cota()
        self.api.setUp()
        self.fechadas = set()
        self.eventos = []
        self.hoje = 0
        self.api.ativas = []
        self.pedir = self.api.pedir
        self.todas = self.api.todas
        self.api.pedir = self.requisicao
        self.api.todas = lambda rota: self.eventos if rota.endswith("/events") else self.todas(rota)
        self.enterContext(patch.object(cota, "Cliente", return_value=self.api))
        self.enterContext(patch.object(entrada, "paginas", side_effect=self.paginas))
        self.enterContext(patch.object(entrada, "execucoes_de_hoje", side_effect=lambda *_: self.hoje))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch.object(entrada, "livre", return_value=True))
        self.enterContext(patch.object(cota.subprocess, "check_output", return_value=b"1"))
        for n in (7, 8):
            self.api.recusar(n)

    def paginas(self, caminho):
        query = parse_qs(urlsplit(caminho).query)
        return [
            self.api.pedir("GET", f"issues/{n}")
            for n, marcas in self.api.fila.items()
            if query["labels"][0] in marcas and (query["state"] == ["all"] or n not in self.fechadas)
        ]

    def requisicao(self, metodo, rota, dados=None):
        if metodo == "DELETE" and rota.endswith("research-queued") and getattr(self, "corte", False):
            raise ConnectionError
        item = self.pedir(metodo, rota, dados)
        if metodo == "GET" and rota.startswith("issues/") and item["number"] in self.fechadas:
            item["state"] = "closed"
        if metodo == "POST" and rota.endswith("/labels") and dados["labels"] == ["agent:research"]:
            hora = datetime.fromtimestamp(self.api.agora, UTC).isoformat().replace("+00:00", "Z")
            self.eventos.append(dict(event="labeled", label=dict(name="agent:research"), created_at=hora))
        return item

    def ciclo(self):
        self.api.agora += 86400
        with patch.object(cota.time, "time", return_value=self.api.agora):
            cota.promover({"FILA_PAT": "teste", "FABRICA_TETO": "20"})

    def test_fechar_apos_tres_recusas_nao_renova_cota(self):
        for _ in range(3):
            self.ciclo()
            self.api.recusar()
        self.fechadas.add(7)
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7, 7, 7])
        self.assertEqual(self.api.fila[7], {estado.BLOQUEIO, cota.SONDA})

    def test_fechamento_durante_a_sonda(self):
        self.ciclo()
        self.api.fila[7] = {estado.ATIVA, cota.SONDA}
        self.fechadas.add(7)
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7])
        self.api.fila[7] = {estado.BLOQUEIO, cota.SONDA}
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7, 8])

    def concluir_admissao(self):
        self.api.ativas = [
            dict(
                status="completed",
                conclusion="success",
                display_title="agent:research #7",
                created_at=self.eventos[-1]["created_at"],
            )
        ]

    def terminou(self):
        self.concluir_admissao()
        self.ciclo()
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7, 7])
        self.assertEqual(self.api.fila[7], {cota.SONDA, "agent:research"})

    def test_sem_recibo_autentico_nao_devolve_o_pedido(self):
        self.ciclo()
        self.concluir_admissao()
        self.api.comentarios[7][0]["user"]["id"] = 21
        self.ciclo()
        self.assertEqual(self.api.fila[7], {cota.SONDA, "agent:research"})
        self.assertEqual(self.api.emitidos, [7])

    def test_etiqueta_chegou_durante_a_decisao(self):
        self.ciclo()
        self.concluir_admissao()
        original = self.api.todas

        def durante(rota):
            dados = original(rota)
            if rota == "issues/7/comments":
                self.api.fila[7].add(nova)
            return dados

        for nova in (estado.PESSOA, estado.ATIVA):
            with self.subTest(nova=nova), patch.object(self.api, "todas", durante):
                self.api.fila[7] = {cota.SONDA, "agent:research"}
                self.ciclo()
                self.assertEqual(self.api.fila[7], {cota.SONDA, "agent:research", nova})
                self.assertEqual(self.api.emitidos, [7])

    def test_outra_execucao_tomou_a_vaga(self):
        self.ciclo()
        self.hoje = 21
        evento = dict(action="labeled", issue=self.api.pedir("GET", "issues/7"), label={"name": "agent:research"})
        uso = dict(estado="ligada", teto="20", hoje=self.hoje)
        motivo = porteiro.recusa(evento, self.api.repositorio, dict(autor="write", quem_etiquetou="write"), uso)
        self.assertIn("teto", motivo)
        self.assertIn("liberado=\n", entrada.resultado(evento, self.api.repositorio, motivo))
        self.ciclo()
        self.hoje = 0
        self.api.ativas = [{"status": "in_progress", "display_title": "agent:research #9"}]
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7])
        self.terminou()

    def test_so_a_execucao_da_ultima_etiqueta_permite_repor(self):
        self.ciclo()
        for titulo, data in (("agent:research #8", "2030"), ("agent:research #7", "2020")):
            self.api.ativas = [dict(status="completed", conclusion="success", display_title=titulo, created_at=data)]
            self.ciclo()
        self.assertEqual(self.api.emitidos, [7])
        self.terminou()

    def test_fechada_antes_de_reservar_nao_dispara_de_novo(self):
        self.ciclo()
        self.fechadas.add(7)
        self.concluir_admissao()
        self.ciclo()
        self.assertEqual(self.api.emitidos, [7, 8])
        self.assertNotIn(cota.SONDA, self.api.fila[7])

    def test_admissao_fora_da_primeira_pagina(self):
        self.ciclo()
        pagina = [
            dict(
                status="completed",
                conclusion="skipped",
                display_title="agent:research #8",
                created_at=self.eventos[-1]["created_at"],
            )
        ] * 100
        original = self.api.pedir

        def paginas(metodo, rota, dados=None):
            if rota.startswith("actions/") and "page=2" not in rota:
                return {"workflow_runs": pagina}
            return original(metodo, rota, dados)

        self.api.pedir = paginas
        self.terminou()

    def test_delete_interrompido(self):
        self.corte = True
        with self.assertRaises(ConnectionError):
            self.ciclo()
        self.corte = False
        self.assertIsNone(entrada.destino(self.api.pedir("GET", "issues/7"), "agent:research"))
        self.terminou()

    def test_entrega_nao_repetida_apos_erro_de_leitura(self):
        self.ciclo()
        self.api.fila[7] = {estado.PESSOA, cota.SONDA, "produto"}
        for _ in range(3):
            self.ciclo()
        self.assertEqual(self.api.emitidos, [7, 8])
        self.assertEqual(self.api.fila[7], {estado.PESSOA, "produto"})

    def test_gh_indisponivel_apos_publicacao(self):
        trecho = jobs("etapa")[1]["apply"].split('if [ "$status" = 0 ]; then')[1].split('if [ -z "$dup" ]')[0]
        shell = "gh() { return 1; }; n=7; errors=0\n" + dedent(trecho) + '\nexit "$errors"'
        feito = subprocess.run(["bash", "-eo", "pipefail", "-c", shell], capture_output=True, env={})
        self.assertEqual(feito.returncode, 1, feito.stderr)
