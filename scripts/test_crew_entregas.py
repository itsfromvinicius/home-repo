import argparse
import json
import os
import types
from pathlib import Path
from unittest import mock

from scripts.test_crew_close_sem_force import CasoDeFechar


class Entregas(CasoDeFechar):
    def setUp(self):
        super().setUp()
        self.pagina = Path(self.home, "video-dados", "links-do-dono")
        self.pagina.mkdir(parents=True)
        self.fala = "t-a1234567"
        (self.pagina / "terminal.json").write_text(json.dumps({"ditos": {self.fala: {}}}))
        self.pedidos = self.pagina / "pedidos.jsonl"
        self.caixa = Path(self.state, "_chief", "chief.inbox")
        self.modulo = self.crew.module("crew_entregas")

    def anotar(self, ident, estado, quem="t-job"):
        with self.pedidos.open("a") as f:
            f.write(json.dumps(dict(id=ident, tipo="estado", estado=estado, nota="Amostra lunar", quem=quem)) + "\n")

    def separar(self, ident, *entregas):
        parser = argparse.ArgumentParser()
        self.crew.module("crew_chefes").registrar(parser.add_subparsers())
        args = ["chefes", "entregas", ident]
        for quem, produto in entregas:
            args.extend(["--entrega", quem, produto])
        a = parser.parse_args(args)
        return a.fn(a)["pedidos"]

    def test_leitura_em_curso_nao_esconde_o_plano_da_mesma_fala(self):
        self.anotar(self.fala, "andando", "chief")
        itens = [("chief", "Analisar crateras"), ("t-job", "Desenhar mapa HTML")]
        um, dois = self.separar(self.fala, *itens)
        self.assertEqual(um, self.fala)
        self.assertRegex(dois, r"^n-[0-9a-f]{8}$")
        linhas = self.modulo.ler()
        self.assertEqual(len(linhas), 4)
        self.assertEqual([(x["tipo"], x["id"]) for x in linhas[1:]], [("resumo", um), ("novo", dois), ("estado", dois)])
        self.assertEqual((linhas[1]["texto"], linhas[2]["texto"], linhas[2]["de"]), (itens[0][1], itens[1][1], um))
        self.assertEqual((linhas[3]["estado"], linhas[3]["quem"], linhas[3]["nota"]), ("andando", "t-job", itens[1][1]))
        self.assertIn("-03:00", linhas[3]["hora"])
        with self.assertRaisesRegex(self.crew.Fail, "separado"):
            self.separar(self.fala, *itens)
        self.assertEqual(self.modulo.ler(), linhas)
        self.fechou()
        self.assertEqual([x["id"] for x in self.modulo.abertos("chief")], [um, dois])
        self.assertIn(dois, self.caixa.read_text())
        self.assertNotIn(um, self.caixa.read_text())

    def test_sem_responsavel_ou_sem_fala_nao_grava_nem_a_primeira(self):
        for quem, texto in [("", "Cálculo"), ("sem-worker", "Maquete"), ("chief", " ")]:
            with self.assertRaises(self.crew.Fail):
                self.separar(self.fala, ("chief", "Coleção"), (quem, texto))
        with self.assertRaisesRegex(self.crew.Fail, "t-a1111111"):
            self.separar("t-a1111111", ("chief", "Coleção"))
        with mock.patch.dict(os.environ, CREW_AGENT_NAME="t-job"), self.assertRaisesRegex(self.crew.Fail, "superior"):
            self.separar(self.fala, ("chief", "Coleção"))
        self.assertFalse(self.pedidos.exists())

    def test_pagina_registra_primeira_e_nao_reabre_a_que_terminou(self):
        msg = Path(self.state, "_mesa", "conversa-do-dono.jsonl")
        msg.parent.mkdir(exist_ok=True)
        msg.write_text(json.dumps(dict(id="m-1", tipo="mensagem", texto="Amostra")))
        self.assertEqual(self.separar("m-1", ("t-job", "Catálogo de rochas")), ["m-1"])
        self.assertEqual(self.pedidos.stat().st_mode & 0o777, 0o600)
        self.anotar("m-1", "feito")
        with self.assertRaisesRegex(self.crew.Fail, "estado"):
            self.separar("m-1", ("t-job", "Repetir"))
        self.fechou()
        self.assertFalse(self.modulo.abertos("chief"))

    def test_so_devolve_depois_de_fechar_e_preserva_os_demais(self):
        self.anotar("p1", "esperando", "outro, t-job")
        self.anotar("p2", "parado", "t-job chief")
        self.anotar("p3", "andando")
        self.anotar("p3", "recado")
        self.anotar("p4", "andando", "t-job-2")
        self.escrever(self.pasta, "nao-enviado")
        with self.assertRaises(self.crew.Fail):
            self.fechar()
        self.assertEqual(len(self.modulo.ler()), 5)
        with mock.patch.object(self.crew.module("crew_destino"), "recusar_sem_destino"):
            self.crew.cmd_close(types.SimpleNamespace(name="t-job", force=True))
        self.assertEqual(
            [(p["id"], p["estado"], p["quem"], p["nota"]) for p in self.modulo.ler()[5:]],
            [("p1", "esperando", "chief, outro", "Amostra lunar"), ("p2", "parado", "chief", "Amostra lunar")],
        )
        self.assertEqual(self.caixa.read_text().count("p1, p2"), 1)

    def test_cancelar_na_fila_devolve_uma_vez_sem_tomar_o_que_mudou_de_maos(self):
        nome = "t-mapa"
        fila = self.crew.module("crew_fila")
        fila.gravar([dict(name=nome, pedido=dict(repo="Test", task="mapa"))])
        _, mapa, foto = self.separar(self.fala, ("chief", "Coleção"), (nome, "Mapa"), (nome, "Foto"))
        self.anotar(foto, "andando", "t-job")
        cancelar = self.crew.module("crew_fila_abrir").desistir
        cancelar(nome, "Sem vaga")
        self.assertFalse(fila.ler())
        self.assertFalse(self.modulo.abertos(nome))
        with self.assertRaises(self.crew.Fail):
            cancelar(nome, "Sem vaga")
        self.assertEqual([p["id"] for p in self.modulo.abertos("t-job")], [foto])
        self.assertEqual([p["id"] for p in self.modulo.abertos("chief")], [self.fala, mapa])
        self.assertEqual(self.caixa.read_text().count(mapa), 1)
        self.assertNotIn(foto, self.caixa.read_text())

    def test_cancelamento_travado_nao_abre_e_pode_ser_repetido(self):
        nome = "t-mapa"
        fila = self.crew.module("crew_fila")
        cancelar = self.crew.module("crew_fila_abrir").desistir
        fila.gravar([dict(name=nome, pedido=dict(repo="Test", task="mapa"))])
        _, mapa, foto = self.separar(self.fala, ("chief", "Coleção"), (nome, "Mapa"), (nome, "Foto"))
        with (self.pagina / ".sync-trava").open("a+b") as trava, mock.patch.object(self.modulo, "time") as relogio:
            self.assertTrue(fila.tentar_travar(trava))
            relogio.monotonic.side_effect = [0, 11]
            with self.assertRaisesRegex(self.crew.Fail, "trancados"):
                cancelar(nome, "Sem vaga")
            relogio.sleep.assert_not_called()
        self.assertEqual([t["name"] for t in fila.ler()], [nome])
        self.assertFalse(any(e["kind"] == "fila_tirada" for e in self.events()))
        with mock.patch.object(fila, "decidir", side_effect=AssertionError("cancelada")):
            fila.rodada()
        with self.assertRaisesRegex(self.crew.Fail, "cancelamento pendente"):
            self.modulo.conferir_quem(nome)
        with self.assertRaisesRegex(self.crew.Fail, "cancelamento pendente"):
            with self.crew.module("crew_fila_abrir").nome_preso(nome):
                self.fail("nome liberado durante o cancelamento")
        self.anotar(foto, "andando", "t-job")
        cancelar(nome, "Sem vaga")
        with self.assertRaisesRegex(self.crew.Fail, "nenhuma Tarefa 't-mapa' na Fila"):
            cancelar(nome, "Sem vaga")
        self.assertFalse(fila.ler())
        self.assertEqual([e["worker"] for e in self.events() if e["kind"] == "fila_tirada"], [nome])
        self.assertEqual([p["id"] for p in self.modulo.abertos("chief")], [self.fala, mapa])
        self.assertEqual([p["id"] for p in self.modulo.abertos("t-job")], [foto])
        self.assertEqual(self.caixa.read_text().count(mapa), 1)

    def test_cancelamento_remoto_repetido_nao_duplica_devolucao(self):
        self.anotar("p1", "andando", "t-lua")
        self.anotar("p2", "andando", "t-lua")
        self.anotar("p2", "andando", "t-job")
        evento = dict(kind="fila_tirada", worker="t-lua")
        self.crew.module("crew_frota").receber_avisos("pc", [evento, evento])
        self.assertEqual([p["quem"] for p in self.modulo.ler()], ["t-lua", "t-lua", "t-job", "chief"])
        self.assertEqual(self.caixa.read_text().count("p1"), 1)
        self.assertNotIn("p2", self.caixa.read_text())

    def test_close_remoto_devolve_na_vps_so_uma_vez(self):
        self.anotar("p1", "andando")
        frota = self.crew.module("crew_frota")
        frota.apos_repasse(types.SimpleNamespace(cmd="close", name="t-job"), dict(ok=True))
        frota.receber_avisos("pc", [dict(kind="closed", worker="t-job")])
        self.assertEqual(len(self.modulo.ler()), 2)
        self.anotar("p2", "parado")
        frota.receber_avisos("pc", [dict(kind="closed", worker="t-job")])
        self.assertEqual([p["id"] for p in self.modulo.abertos("chief")], ["p1", "p2"])
