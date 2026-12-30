import json
import subprocess
import unittest
from datetime import datetime, timedelta
from unittest import mock

from scripts.robo_facebook import __main__, marcar, pedido, postar
from scripts.robo_facebook.test_envio import Base

TIMER, SERVICO = "robo-facebook-post-a.timer", "robo-facebook-post-a.service"


class Systemd:
    def __init__(self, unidades):
        self.unidades, self.vivas, self.teimosas = unidades, set(), set()
        self.falha, self.linger = "", "yes"

    def __call__(self, comando):
        if comando[0] == "loginctl":
            return mock.Mock(returncode=0, stdout=self.linger + "\n", stderr="")
        verbo, unidade = comando[2], comando[-1]
        link = self.unidades / "timers.target.wants" / unidade
        if verbo == self.falha:
            return mock.Mock(returncode=1, stdout="", stderr="sem barramento")
        if verbo == "enable":
            link.parent.mkdir(exist_ok=True)
            link.symlink_to(self.unidades / unidade)
            if "--now" in comando:
                self.vivas.add(unidade)
        if verbo == "stop" and unidade not in self.teimosas:
            self.vivas.discard(unidade)
        estado = "active" if unidade in self.vivas else "inactive"
        return mock.Mock(returncode=0, stdout=estado + "\n", stderr="")

    def no_disco(self):
        return sorted(a.name for a in self.unidades.rglob("robo-*"))


class Marcado(Base):
    def setUp(self):
        super().setUp()
        self.robo = postar.Robo(self.casa, avisar=self.avisos.append, unidades=self.casa / "systemd")
        self.systemd = Systemd(self.robo.unidades)
        self.chamar_de_verdade = marcar._chamar
        for alvo, novo in ((marcar, "_chamar"), self.systemd), ((postar, "enviar"), mock.Mock(return_value="SAIU: x")):
            remendo = mock.patch.object(*alvo, novo)
            remendo.start()
            self.addCleanup(remendo.stop)

    def daqui(self, **quanto):
        return (datetime.now().astimezone() + timedelta(**quanto)).isoformat()

    def marcar(self, hora, selo=None):
        return marcar.marcar(self.robo, "a", selo or self.selo(), hora)

    def disparar(self, hora):
        return marcar.disparar(self.robo, "a", self.selo(), hora)

    def reiniciar(self, hora, minutos):
        with mock.patch.object(marcar, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime.fromisoformat(hora) + timedelta(minutes=minutos)
            return self.disparar(hora)

    def tentativa(self, estado):
        (self.casa / "tentativas").mkdir(exist_ok=True)
        (self.casa / "tentativas" / "a.json").write_text(json.dumps({"estado": estado}))

    def test_o_que_foi_marcado_fica_em_disco_e_ligado_no_boot(self):
        hora = self.daqui(hours=1)
        self.assertEqual(self.marcar(hora), f"MARCADO: a sai em {hora}")
        self.assertEqual(self.systemd.no_disco(), [SERVICO, TIMER, TIMER])
        self.assertEqual(self.systemd.vivas, {TIMER})
        timer = (self.robo.unidades / TIMER).read_text()
        for linha in (
            f"OnCalendar=@{int(datetime.fromisoformat(hora).timestamp())}",
            "OnStartupSec=2min",
            "AccuracySec=1s",
            "WantedBy=timers.target",
        ):
            self.assertIn(linha, timer.splitlines())

    def test_o_servico_chama_um_comando_que_a_entrada_conhece(self):
        hora = self.daqui(hours=1)
        self.marcar(hora)
        servico = (self.robo.unidades / SERVICO).read_text()
        linha = next(x for x in servico.splitlines() if x.startswith("ExecStart="))
        argumentos = [a.strip('"') for a in linha.split('" "')][3:]
        self.assertEqual(argumentos, ["marcado", "a", self.selo(), hora])
        with mock.patch.object(postar, "Robo", return_value=self.robo):
            self.assertTrue(__main__.main(argumentos).startswith("AINDA NÃO"))

    def test_o_servico_para_com_folga_e_sai_da_memoria_ao_falhar(self):
        with mock.patch.object(postar, "RAIZ", "/casa/100%"):
            self.marcar(self.daqui(hours=1))
        linhas = (self.robo.unidades / SERVICO).read_text().splitlines()
        for linha in (
            "CollectMode=inactive-or-failed",
            "KillMode=mixed",
            "TimeoutStopSec=90",
            "WorkingDirectory=/casa/100%%",
        ):
            self.assertIn(linha, linhas)

    def test_caminho_com_sinais_do_systemd_vai_escapado(self):
        self.assertEqual(marcar._citado('a %h $X "b" \\'), '"a %%h $$X \\"b\\" \\\\"')

    def test_boot_antes_da_hora_nao_posta_nem_apaga(self):
        hora = self.daqui(hours=1)
        self.marcar(hora)
        self.assertTrue(self.disparar(hora).startswith("AINDA NÃO"))
        postar.enviar.assert_not_called()
        self.assertIn(TIMER, self.systemd.no_disco())

    def test_boot_pouco_depois_da_hora_ainda_posta_e_limpa(self):
        hora = self.daqui(hours=1)
        self.marcar(hora)
        self.assertEqual(self.reiniciar(hora, 5), "SAIU: x")
        prazo = postar.enviar.call_args[0][3]
        self.assertAlmostEqual(prazo, 15 * 60, delta=5)
        self.assertEqual(self.systemd.no_disco(), [])

    def test_boot_muito_depois_nao_posta_mas_avisa(self):
        hora = self.daqui(hours=1)
        self.marcar(hora)
        self.assertTrue(self.reiniciar(hora, 120).startswith("NÃO SAIU"))
        postar.enviar.assert_not_called()
        self.assertEqual(len(self.avisos), 1)

    def test_queda_depois_de_tentar_nunca_repete(self):
        for estado, comeco, avisos in (("tentando", "PODE TER SAÍDO", 1), ("SAIU", "JÁ SAIU", 0)):
            with self.subTest(estado):
                self.avisos.clear()
                hora = self.daqui(hours=1)
                self.marcar(hora)
                self.tentativa(estado)
                self.assertTrue(self.reiniciar(hora, 120).startswith(comeco))
                self.assertEqual(len(self.avisos), avisos)
        postar.enviar.assert_not_called()

    def test_marcado_ha_segundos_espera_a_hora_para_postar(self):
        hora = self.daqui(seconds=40)
        self.marcar(hora)
        with mock.patch.object(marcar.time, "sleep") as dormir:
            self.assertEqual(self.disparar(hora), "SAIU: x")
        self.assertAlmostEqual(dormir.call_args[0][0], 40, delta=5)

    def test_desmarca_o_que_so_esta_em_disco(self):
        self.marcar(self.daqui(hours=1))
        self.systemd.vivas.clear()
        self.assertEqual(marcar.desmarcar(self.robo, "a"), "DESMARCADO: a")

    def test_recusa_hora_sem_fuso_passada_selo_errado_ou_repetida(self):
        for hora, selo in (("2099-01-01T10:00", None), ("2020-01-01T10:00-03:00", None), (self.daqui(hours=1), "x")):
            with self.subTest(hora), self.assertRaises(pedido.Recusado):
                self.marcar(hora, selo)
        self.marcar(self.daqui(hours=1))
        with self.assertRaisesRegex(pedido.Recusado, "já está marcado"):
            self.marcar(self.daqui(hours=2))

    def test_falha_ao_ligar_nao_deixa_resto(self):
        for passo in ("daemon-reload", "enable"):
            with self.subTest(passo):
                self.systemd.falha = passo
                with self.assertRaisesRegex(pedido.Recusado, "sem barramento"):
                    self.marcar(self.daqui(hours=1))
                self.assertEqual(self.systemd.no_disco(), [])

    def test_systemctl_que_trava_ou_nao_existe_vira_falha_e_nao_deixa_resto(self):
        for erro in (subprocess.TimeoutExpired("systemctl", 120), FileNotFoundError("systemctl")):
            rodar = mock.patch.object(marcar.subprocess, "run", side_effect=erro)
            with self.subTest(erro), mock.patch.object(marcar, "_chamar", self.chamar_de_verdade), rodar:
                self.assertRaisesRegex(
                    pedido.Recusado, "não consegui marcar: .*systemctl", self.marcar, self.daqui(hours=1)
                )
                self.assertEqual(self.systemd.no_disco(), [])
                self.assertTrue(marcar.desmarcar(self.robo, "a").startswith("NÃO DESMARQUEI"))

    def test_sem_linger_avisa(self):
        self.systemd.linger = "no"
        self.assertIn("enable-linger", self.marcar(self.daqui(hours=1)))

    def test_desmarcado_nao_volta_no_boot(self):
        self.marcar(self.daqui(hours=1))
        self.assertEqual(marcar.desmarcar(self.robo, "a"), "DESMARCADO: a")
        self.assertEqual(self.systemd.no_disco(), [])
        self.assertEqual(marcar.desmarcar(self.robo, "a"), "NADA MARCADO: a")

    def test_servico_antigo_nao_dispara_nem_apaga_outra_marcacao(self):
        antiga, nova = self.daqui(hours=1), self.daqui(hours=2)
        self.marcar(antiga)
        marcar.desmarcar(self.robo, "a")
        self.assertTrue(self.reiniciar(antiga, 1).startswith("RECUSADO"))
        self.marcar(nova)
        self.assertTrue(self.reiniciar(antiga, 1).startswith("RECUSADO"))
        postar.enviar.assert_not_called()
        self.assertEqual(self.reiniciar(nova, 1), "SAIU: x")
        postar.enviar.assert_called_once()

    def test_nao_sobrescreve_servico_existente(self):
        self.robo.unidades.mkdir()
        servico = self.robo.unidades / SERVICO
        servico.write_text("anterior")
        with self.assertRaises(pedido.Recusado):
            self.marcar(self.daqui(hours=1))
        self.assertEqual(servico.read_text(), "anterior")
        self.assertEqual(self.systemd.no_disco(), [SERVICO])

    def test_cancelar_e_disparar_exigem_nome_valido(self):
        with self.assertRaises(pedido.Recusado):
            marcar.desmarcar(self.robo, "fora/a")
        with self.assertRaises(pedido.Recusado):
            marcar.disparar(self.robo, "fora/a", self.selo(), self.daqui(minutes=-1))

    def test_desmarcar_so_afirma_o_que_conferiu(self):
        self.systemd.vivas, self.systemd.teimosas = {SERVICO}, {SERVICO}
        self.assertTrue(marcar.desmarcar(self.robo, "a").startswith("NÃO DESMARQUEI"))
        with mock.patch.object(marcar, "_chamar", return_value=mock.Mock(returncode=1, stdout="", stderr="")):
            self.assertTrue(marcar.desmarcar(self.robo, "a").startswith("NÃO DESMARQUEI"))
        self.systemd.teimosas = set()
        self.tentativa("tentando")
        self.assertIn("PODE TER SAÍDO", marcar.desmarcar(self.robo, "a"))


if __name__ == "__main__":
    unittest.main()
