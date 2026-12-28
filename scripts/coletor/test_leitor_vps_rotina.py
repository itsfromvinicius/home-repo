import io
import subprocess
import unittest
from contextlib import redirect_stderr
from datetime import timedelta
from pathlib import Path
from unittest import mock

from scripts.coletor import refs_x_pagina, rotina_vps, vps_chrome
from scripts.coletor.test_leitor_vps import AGORA, Aba, Base, bruto, dia_comum
from scripts.coletor.test_parada_vps import SystemdFalso


class Rotina(Base):
    def setUp(self):
        super().setUp()
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA + timedelta(days=2))

    def rodada(self, aba):
        self.desligados = getattr(self, "desligados", [])
        return rotina_vps.rodada(self.persona, self.mundo(aba), lambda _: self.desligados.append("timer"), lambda: 0.0)

    def sininho(self, aba):
        self.desligados = getattr(self, "desligados", [])
        return rotina_vps.sininho(self.persona, self.mundo(aba), lambda _: self.desligados.append("timer"), lambda: 0.0)

    def test_o_sininho_e_separado_e_as_outras_partes_vao_uma_por_rodada(self):
        partes = []
        for minutos in (0, 30, 60, 90):
            self.agora = AGORA.replace(hour=10) + timedelta(minutes=minutos)
            antes = len(self.enderecos)
            self.assertEqual(self.rodada(Aba()), "ok")
            partes.append(len(self.enderecos) - antes)
        self.assertEqual((partes, "notifications" in self.enderecos), ([1, 1, 1, 0], False))
        self.enderecos.clear()
        self.assertEqual((self.sininho(Aba()), self.enderecos), ("ok", ["notifications"]))
        self.assertEqual(rotina_vps.devidas({"meus": 1, "bookmarks": 1, "seguindo": 1}, 19), ["meus"])
        self.assertEqual(rotina_vps.devidas({"meus": 2, "bookmarks": 1, "seguindo": 1}, 22), [])
        self.assertEqual((self.avisos, self.montar.call_count, self.jsonl("referencias-x/posts.jsonl")), ([], 0, []))
        [medida] = [m for m in self.jsonl("robo-coleta/medidas.jsonl") if m["parte"] == "marcados"]
        self.assertGreater(medida["mb_leitor"], 0)
        self.assertIn("pico de memória do leitor", rotina_vps.resumo(self.persona))

    def test_o_sininho_e_reaberto_em_toda_visita_e_para_no_conhecido(self):
        self.sininho(Aba())
        telas = dia_comum()
        telas["marcados"] = [bruto(100009, "ana"), bruto(100001), bruto(100010, "bia")]
        self.agora += timedelta(minutes=10)
        aba = Aba(telas)
        self.sininho(aba)
        self.assertIn("aviso", aba.cliques)
        novos = [r["id"] for r in self.jsonl("bruto/x-robo.jsonl") if r["secao"] == "marcados"]
        self.assertEqual(novos, ["x-robo:marcados:100001", "x-robo:marcados:100002", "x-robo:marcados:100009"])

    def test_post_de_conta_protegida_do_sininho_nao_e_guardado(self):
        telas = dia_comum()
        telas["marcados"] = [bruto(100020, "ana", protegido=True), bruto(100021, "bia")]
        self.sininho(Aba(telas))
        self.assertEqual(
            [r["id"] for r in self.jsonl("bruto/x-robo.jsonl") if r["secao"] == "marcados"], ["x-robo:marcados:100021"]
        )

    def test_sininho_so_com_post_protegido_nao_e_tela_estranha(self):
        telas = dia_comum()
        telas["marcados"] = [bruto(100020, "ana", protegido=True), bruto(100022, protegido=True, link="")]
        self.assertEqual(self.sininho(Aba(telas)), "ok")
        self.assertEqual(self.jsonl("bruto/x-robo.jsonl"), [])

    def test_captcha_para_tudo_mesmo_se_o_chrome_nao_congela_de_volta(self):
        def servico(comando, *_):
            if comando == "freeze":
                raise subprocess.CalledProcessError(1, "systemctl")
            return "frozen" if comando == "show" else ""

        desligados = []
        mundo = self.mundo(Aba(estado={"captcha": True}))._replace(servico=servico)
        with redirect_stderr(io.StringIO()) as registro:
            self.assertEqual(rotina_vps.sininho(self.persona, mundo, desligados.append), "parou")
        self.assertIn("não consegui congelar o Chrome de volta (CalledProcessError)", registro.getvalue())
        self.assertEqual(len(desligados), 1)
        self.assertIn("captcha", (self.persona / "robo-coleta/PARADO").read_text(encoding="utf-8"))

    def test_o_timer_do_sininho_guarda_a_frequencia_no_fuso_dele(self):
        timer = (Path(rotina_vps.__file__).parent / "sininho-vps.timer").read_text(encoding="utf-8")
        horas = [linha.split("=", 1)[1] for linha in timer.splitlines() if linha.startswith("OnCalendar=")]
        self.assertEqual(horas, ["*-*-* 08..23:00/10 America/Sao_Paulo", "*-*-* 00,03,06:00 America/Sao_Paulo"])
        self.assertIn("RandomizedDelaySec=3min", timer)

    def test_captcha_desliga_o_unico_timer_instalado_sem_aviso_extra(self):
        sistema = SystemdFalso(["sininho-vps.timer"])
        mundo = self.mundo(Aba(estado={"captcha": True}))
        with mock.patch.object(subprocess, "run", sistema):
            self.assertEqual(rotina_vps.sininho(self.persona, mundo), "parou")
        self.assertEqual(sistema.ligados, set())
        self.assertEqual(len(self.avisos), 1)

    def test_rodada_repassa_falha_ao_desligar_para_o_mesmo_canal(self):
        mundo = self.mundo(Aba(estado={"captcha": True}))
        sistema = SystemdFalso(["leitor-vps.timer"], falhas={"leitor-vps.timer": FileNotFoundError()})
        with mock.patch.object(subprocess, "run", sistema):
            self.assertEqual(rotina_vps.rodada(self.persona, mundo), "parou")
        self.assertEqual(len(self.avisos), 2)
        self.assertIn("não consegui desligar: leitor-vps.timer.", self.avisos[-1])

    def test_aviso_que_nao_chega_ao_chief_nao_impede_a_parada(self):
        recusas = (
            subprocess.TimeoutExpired("crew", 120),
            subprocess.CalledProcessError(1, "crew"),
            FileNotFoundError(),
        )
        for recusa in recusas:
            with self.subTest(recusa=type(recusa).__name__), redirect_stderr(io.StringIO()) as registro:
                (self.persona / "robo-coleta/PARADO").unlink(missing_ok=True)
                desligados = []
                mundo = self.mundo(Aba(estado={"captcha": True}))._replace(avisar=vps_chrome.ao_chief)
                with mock.patch.object(subprocess, "run", side_effect=recusa) as chamada:
                    resultado = rotina_vps.sininho(self.persona, mundo, desligados.append)
                self.assertEqual((resultado, desligados), ("parou", [vps_chrome.ao_chief]))
                self.assertTrue(chamada.call_args.kwargs["check"])
                self.assertIn("captcha", registro.getvalue())

    def test_parada_no_sininho_para_tudo_e_de_madrugada_ele_le(self):
        self.agora = AGORA.replace(hour=6)
        self.assertEqual(self.sininho(Aba(estado={"captcha": True})), "parou")
        self.agora = AGORA.replace(hour=13)
        aba = Aba()
        self.assertEqual(
            (self.sininho(aba), self.rodada(aba), aba.visitas),
            ("parado até alguém olhar", "parado até alguém olhar", []),
        )

    def test_erro_do_x_no_sininho_e_em_outra_parte_logo_depois_para_tudo(self):
        erro = {"fora": "Something went wrong"}
        self.assertEqual(self.sininho(Aba(estado=erro)), "com falha")
        self.agora += timedelta(minutes=10)
        self.assertEqual(self.sininho(Aba(estado=erro)), "com falha")
        self.agora += timedelta(minutes=5)
        self.assertEqual(self.rodada(Aba(estado=erro)), "parou")

    def sinal_no_x(self, memoria, estado=None):
        teste = self

        class ComSinal(Aba):
            def goto(self, endereco, **resto):
                super().goto(endereco, **resto)
                teste.memoria = memoria
                if estado is None:
                    self.ouvintes[-1](mock.Mock(status=429, url="https://x.com/i/api"))

        self.parou_e_nao_volta(ComSinal(estado=estado))

    def parou_e_nao_volta(self, aba):
        self.assertEqual(self.sininho(aba), "parou")
        self.assertTrue((self.persona / "robo-coleta/PARADO").exists())
        self.memoria, limpa = 8000, Aba()
        self.agora += timedelta(minutes=10)
        self.assertEqual((self.sininho(limpa), limpa.visitas), ("parado até alguém olhar", []))

    def test_429_com_memoria_folgada(self):
        self.sinal_no_x(8000)

    def test_429_sem_memoria(self):
        self.sinal_no_x(100)

    def test_captcha_sem_memoria(self):
        self.sinal_no_x(100, {"captcha": True})

    def test_login_sem_memoria(self):
        self.sinal_no_x(100, {"login": True})

    def test_aviso_de_limite_na_tela_sem_memoria(self):
        self.sinal_no_x(100, {"fora": "Rate limit exceeded"})

    def test_429_depois_da_ultima_conferencia(self):
        class NoFim(Aba):
            def evaluate(self, roteiro):
                if roteiro == refs_x_pagina.ARTIGOS:
                    self.ouvintes[-1](mock.Mock(status=429, url="https://x.com/i/api"))
                return super().evaluate(roteiro)

        self.assertEqual(self.sininho(Aba()), "ok")
        self.agora += timedelta(minutes=10)
        self.parou_e_nao_volta(NoFim())

    def test_aviso_na_tela_desliga_a_rotina_e_nao_tenta_de_novo(self):
        self.assertEqual(self.rodada(Aba(estado={"captcha": True})), "parou")
        aba = Aba()
        self.assertEqual(
            (self.rodada(aba), aba.visitas, self.desligados, len(self.avisos)),
            ("parado até alguém olhar", [], ["timer"], 1),
        )

    def test_post_perto_sai_da_frente_calado_e_de_noite_nada(self):
        self.reservar(self.agora + timedelta(minutes=5), "robo-pc.json")
        self.assertEqual(
            (self.sininho(Aba()), self.rodada(Aba()), self.avisos, self.aberturas), ("adiado", "adiado", [], [])
        )
        self.agora = AGORA.replace(hour=3)
        self.assertEqual(self.rodada(Aba()), "fora do horário")
        self.assertIn("marcados: 0 visitas, 0 s cada, 0.0 novos por visita, 1 adiadas", rotina_vps.resumo(self.persona))


if __name__ == "__main__":
    unittest.main()
