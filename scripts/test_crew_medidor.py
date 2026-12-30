import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
from unittest import mock

from scripts.test_crew_filtro import FiltroCase


def turno(hora, saida, modelo="claude-opus"):
    return dict(type="message", timestamp=hora, message=dict(role="assistant", model=modelo, usage=dict(output=saida)))


def aviso(hora):
    return dict(type="custom_message", timestamp=hora, content="[time] x")


class MedidorCase(FiltroCase):
    def setUp(self):
        super().setUp()
        self.medidor = self.crew.module("crew_medidor")
        self.sessoes = os.path.join(self.state, "sessoes")
        os.makedirs(self.sessoes)
        self.relogio = self.crew.datetime.datetime.fromisoformat("2026-12-26T23:00:00-03:00").timestamp()
        self.configurar(frentes={}, padrao="chief-atencao", quota_semanal_usd=1000, meta_pct=3, sessoes=self.sessoes)

    def conversa(self, *entradas):
        caminho = os.path.join(self.sessoes, "a_chief.jsonl")
        self.crew.write_text(caminho, "".join(json.dumps(e) + "\n" for e in entradas) + "linha cortada")
        os.utime(caminho, (self.relogio, self.relogio))


class Medidor(MedidorCase):
    def test_so_conta_o_turno_que_um_aviso_abriu(self):
        self.conversa(
            aviso("2026-12-26T12:00:00Z"),
            turno("2026-12-26T12:00:01Z", 40000),
            dict(type="message", message=dict(role="user")),
            turno("2026-12-26T12:01:00Z", 40000),
        )
        self.assertEqual(self.medidor.rodada()["dias"], [dict(dia="2026-12-26", usd=1.0, pct=0.1)])

    def test_abaixo_da_meta_nao_alerta(self):
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 40000))
        self.assertLess(self.medidor.rodada()["ritmo_pct"], 3)
        self.assertEqual(self.entregues, [])

    def test_acima_da_meta_alerta_o_chefe_uma_vez_no_dia(self):
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 400000))
        self.medidor.rodada()
        self.relogio += 31 * 60
        self.medidor.rodada()
        self.assertEqual([para for para, _ in self.entregues], ["chief-atencao"])

    def test_alerta_que_nao_chega_tenta_de_novo(self):
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 400000))
        with mock.patch.object(
            self.crew.module("crew_chefes"), "entregar_ao_colega", mock.Mock(side_effect=OSError("painel morto"))
        ):
            self.assertIsNone(self.medidor.rodada()["alertado"])
        self.relogio += 31 * 60
        self.assertEqual(self.medidor.rodada()["alertado"], "2026-12-26")

    def test_gravacao_que_falha_nao_repete_o_alerta_do_dia(self):
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 400000))
        medida = os.path.join(self.state, "_chief", "medidor.json")
        os.makedirs(medida)
        for _ in range(3):
            self.medidor.rodada()
            self.relogio += 60
        self.assertEqual(len(self.entregues), 1)
        os.rmdir(medida)
        self.medidor.rodada()
        self.assertEqual(self.crew.file_state(medida)["alertado"], "2026-12-26")
        self.assertEqual(len(self.entregues), 1)

    def test_gravacao_que_falha_nao_cala_o_alerta_do_dia_seguinte(self):
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 4000000))
        os.makedirs(os.path.join(self.state, "_chief", "medidor.json"))
        self.medidor.rodada()
        self.relogio += 86400
        self.medidor.rodada()
        self.assertEqual(len(self.entregues), 2)

    def test_desligado_mede_e_nao_alerta(self):
        os.remove(os.path.join(self.state, "_chief", "filtro.json"))
        config = dict(quota_semanal_usd=1000, meta_pct=3, padrao="chief-atencao", sessoes=self.sessoes)
        self.conversa(aviso("2026-12-26T12:00:00Z"), turno("2026-12-26T12:00:01Z", 400000))
        with mock.patch.object(self.crew, "load", return_value=config):
            self.assertGreater(self.medidor.rodada()["ritmo_pct"], 3)
        self.assertEqual(self.entregues, [])

    def test_primeira_volta_sem_a_pasta_nao_quebra_o_vigia(self):
        shutil.rmtree(os.path.join(self.state, "_chief"))
        config = dict(quota_semanal_usd=1000, meta_pct=3, sessoes=self.sessoes)
        with mock.patch.object(self.crew, "load", return_value=config):
            self.assertEqual(self.medidor.rodada()["dias"], [])


class Observado(MedidorCase):
    def medir(self, *turnos):
        self.conversa(aviso("2026-12-26T12:00:00Z"), *turnos)
        return self.medidor.rodada(forcar=True)

    def test_uso_igual_conta_com_e_sem_preco(self):
        for modelo, sem_preco, dias in (("claude-opus", 0, 1), ("astra", 1, 0)):
            medida = self.medir(turno("2026-12-26T12:00:01Z", 40000, modelo))
            self.assertEqual(medida["observado"], dict(turnos=1, tokens=40000, sem_tokens=0, sem_preco=sem_preco))
            self.assertEqual(len(medida["dias"]), dias)

    def test_turno_sem_preco_nao_muda_dias_nem_ritmo(self):
        com_preco = turno("2026-12-26T12:00:01Z", 40000)
        antes = self.medir(com_preco)
        depois = self.medir(turno("2026-12-21T12:00:00Z", 500, "astra"), com_preco)
        self.assertEqual((depois["dias"], depois["ritmo_pct"]), (antes["dias"], antes["ritmo_pct"]))
        self.assertEqual(depois["observado"], dict(turnos=2, tokens=40500, sem_tokens=0, sem_preco=1))

    def test_soma_as_quatro_parcelas_de_tokens(self):
        entrada = turno("2026-12-26T12:00:01Z", 0, "astra")
        entrada["message"]["usage"] = dict(input=1, cacheRead=20, cacheWrite=300, output=4000)
        self.assertEqual(self.medir(entrada)["observado"]["tokens"], 4321)

    def test_preco_pesa_cada_parcela(self):
        entrada = turno("2026-12-26T12:00:01Z", 0)
        entrada["message"]["usage"] = dict(input=100000, cacheRead=1000000, cacheWrite=80000, output=40000)
        self.assertEqual(self.medir(entrada)["dias"][0]["usd"], 2.5)

    def test_sem_telemetria_conta_o_turno_e_nao_inventa_zero(self):
        for uso in (None, {}, "x", dict(total=5), dict(output="5"), dict(input=None)):
            entrada = turno("2026-12-26T12:00:01Z", 0)
            entrada["message"]["usage"] = uso
            medida = self.medir(entrada)
            self.assertEqual(medida["observado"], dict(turnos=1, tokens=None, sem_tokens=1, sem_preco=0), uso)
            self.assertEqual(medida["dias"], [])
        del entrada["message"]["usage"]
        self.assertEqual(self.medir(entrada)["observado"]["sem_tokens"], 1)

    def test_tokens_conhecidos_somam_mesmo_com_outro_turno_sem_telemetria(self):
        mudo = turno("2026-12-26T12:00:02Z", 0, "astra")
        del mudo["message"]["usage"]
        medida = self.medir(turno("2026-12-26T12:00:01Z", 7), mudo)
        self.assertEqual(medida["observado"], dict(turnos=2, tokens=7, sem_tokens=1, sem_preco=1))

    def test_zero_token_com_preco_conta_o_turno_e_nao_abre_dia(self):
        medida = self.medir(turno("2026-12-21T12:00:00Z", 0))
        self.assertEqual(medida["observado"], dict(turnos=1, tokens=0, sem_tokens=0, sem_preco=0))
        self.assertEqual((medida["dias"], medida["ritmo_pct"]), ([], 0))

    def test_turno_que_nao_e_de_aviso_nao_conta(self):
        medida = self.medir(
            dict(type="message", message=dict(role="user")), turno("2026-12-26T12:00:01Z", 40000, "astra")
        )
        self.assertEqual(medida["observado"], dict(turnos=0, tokens=0, sem_tokens=0, sem_preco=0))

    def test_observado_usa_a_mesma_janela_de_sete_dias(self):
        medida = self.medir(turno("2026-12-20T02:59:59Z", 1, "astra"), turno("2026-12-20T03:00:00Z", 2, "astra"))
        self.assertEqual((medida["observado"]["turnos"], medida["observado"]["tokens"]), (1, 2))

    def test_hora_invalida_sem_gasto_nao_derruba_a_medicao(self):
        for marca in ("ontem", None, 5, "0001-01-01T00:00:00Z"):
            medida = self.medir(turno(marca, 9, "astra"), turno(marca, 0), turno("2026-12-26T12:00:01Z", 40000))
            self.assertEqual(medida["observado"]["turnos"], 1, marca)
            self.assertEqual(medida["dias"][0]["usd"], 1.0)

    def test_hora_invalida_com_gasto_continua_falhando_a_medicao(self):
        for marca in ("ontem", "0001-01-01T00:00:00Z"):
            with self.subTest(marca=marca), contextlib.redirect_stderr(io.StringIO()) as erros:
                self.assertIsNone(self.medir(turno(marca, 40000), turno("2026-12-26T12:00:01Z", 40000)))
                self.assertEqual(json.loads(erros.getvalue())["step"], "medidor")


class LigarEVoltar(MedidorCase):
    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.state, "_chief", "filtro.json"))

    def test_um_comando_liga_e_um_comando_volta(self):
        self.assertIsNone(self.diz("relato"))
        self.assertTrue(self.medidor.ligar()["ligado"])
        self.assertEqual(self.diz("relato")["motivo"], "sem tipo")
        self.assertFalse(self.medidor.voltar()["ligado"])
        self.assertIsNone(self.diz("relato"))
        self.assertTrue(self.medidor.voltar()["ja_estava"])

    def test_voltar_solta_na_hora_o_que_o_teto_segurava(self):
        self.medidor.ligar()
        for texto in ("um", "dois", "três"):
            self.diz(texto, tipo="decisao")
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.medidor.voltar()
        self.assertIn("três", ditos[0])

    def test_voltar_desliga_e_conta_quando_a_cobranca_falha(self):
        self.medidor.ligar()
        for texto in ("um", "dois", "três"):
            self.diz(texto, tipo="decisao")
        self.patch(self.crew.module("crew_chefes"), "escrever", mock.Mock(side_effect=OSError("caixa trancada")))
        with contextlib.redirect_stderr(io.StringIO()) as erros:
            self.assertFalse(self.medidor.voltar()["ligado"])
        self.assertEqual(json.loads(erros.getvalue()), dict(ok=False, step="avisos", error="caixa trancada"))
        self.assertFalse(self.filtro.ligado())

    def test_ligar_de_novo_nao_sobrescreve_o_ajuste(self):
        self.configurar(frentes={}, teto_hora=9)
        self.medidor.ligar()
        self.assertEqual(self.filtro.config()["teto_hora"], 9)

    def test_a_linha_de_comando_conhece_ligar_voltar_e_urgente(self):
        for argumentos, parte in ((["avisos", "-h"], "ligar,voltar,medir"), (["tell", "-h"], "--urgente")):
            saida = subprocess.run(
                [sys.executable, self.crew.__file__, *argumentos], capture_output=True, text=True, timeout=60
            ).stdout
            self.assertIn(parte, saida)
