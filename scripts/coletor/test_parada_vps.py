import subprocess
import unittest
from unittest import mock

from scripts.coletor import parada_vps

LEITOR, SININHO = parada_vps.TIMERS
RECUSA = subprocess.CalledProcessError(1, "systemctl")


class SystemdFalso:
    def __init__(self, instalados, ativos=(), falhas=None):
        self.instalados, self.ligados = set(instalados), {*instalados, *ativos}
        self.falhas = falhas or {}

    def __call__(self, comando, **opcoes):
        self.conferir_chamada(comando, opcoes)
        acao, unidades = comando[2], [parte for parte in comando[3:] if not parte.startswith("--")]
        for alvo in (acao, *unidades):
            if alvo in self.falhas:
                raise self.falhas[alvo]
        if acao == "show":
            return self.estado(comando, unidades[0])
        if not set(unidades) <= self.instalados:
            raise subprocess.CalledProcessError(1, comando)
        self.ligados -= set(unidades)
        return subprocess.CompletedProcess(comando, 0, "", "")

    def conferir_chamada(self, comando, opcoes):
        assert comando[:2] == ["systemctl", "--user"], comando
        assert comando[2] == "show" or comando[2:4] == ["disable", "--now"], comando
        assert opcoes["check"] and opcoes["text"] and opcoes["capture_output"] and opcoes["timeout"] == 60, opcoes

    def estado(self, comando, timer):
        carga = "loaded" if timer in self.instalados else "not-found"
        ativo = "active" if timer in self.ligados else "inactive"
        return subprocess.CompletedProcess(comando, 0, f"LoadState={carga}\nActiveState={ativo}\n", "")


class Desligar(unittest.TestCase):
    def desligar(self, systemd):
        self.avisos = []
        with mock.patch.object(subprocess, "run", systemd):
            return parada_vps.desligar(self.avisos.append)

    def test_com_um_so_instalado_desliga_o_que_existe_e_nao_avisa(self):
        for instalado in (LEITOR, SININHO):
            with self.subTest(instalado=instalado):
                systemd = SystemdFalso([instalado])
                self.assertEqual((self.desligar(systemd), systemd.ligados, self.avisos), ([], set(), []))

    def test_com_os_dois_instalados_desliga_os_dois(self):
        systemd = SystemdFalso([LEITOR, SININHO])
        self.assertEqual((self.desligar(systemd), systemd.ligados, self.avisos), ([], set(), []))

    def test_falha_de_um_avisa_o_nome_e_ainda_desliga_o_outro(self):
        for erro in (subprocess.TimeoutExpired("systemctl", 60), FileNotFoundError("systemctl")):
            with self.subTest(erro=erro):
                systemd = SystemdFalso([LEITOR, SININHO], falhas={LEITOR: erro})
                self.assertEqual((self.desligar(systemd), systemd.ligados), ([LEITOR], {LEITOR}))
                self.assertEqual(
                    self.avisos, [f"coletor-audio: a leitura do X parou, mas não consegui desligar: {LEITOR}."]
                )

    def test_instalado_que_o_systemctl_recusa_e_avisado(self):
        systemd = SystemdFalso([LEITOR, SININHO], falhas={"disable": RECUSA})
        self.assertEqual((self.desligar(systemd), systemd.ligados), ([LEITOR, SININHO], {LEITOR, SININHO}))
        self.assertEqual(len(self.avisos), 1)

    def test_instalado_e_inativo_que_nao_desabilita_e_avisado(self):
        systemd = SystemdFalso([LEITOR, SININHO], falhas={"disable": RECUSA})
        systemd.ligados.clear()
        self.assertEqual(self.desligar(systemd), [LEITOR, SININHO])

    def test_arquivo_apagado_com_o_timer_ainda_ativo_e_avisado(self):
        self.assertEqual(self.desligar(SystemdFalso([LEITOR], ativos=[SININHO])), [SININHO])

    def test_sem_conseguir_ler_o_estado_avisa_os_dois_num_aviso_so(self):
        self.assertEqual(self.desligar(SystemdFalso([], falhas={"show": RECUSA})), [LEITOR, SININHO])
        self.assertEqual(len(self.avisos), 1)
        self.assertIn(f"{LEITOR}, {SININHO}.", self.avisos[0])


if __name__ == "__main__":
    unittest.main()
