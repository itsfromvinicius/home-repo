import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

from scripts import crew_coletas as coletas


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = pathlib.Path(pasta.name)
        self.pedidos, self.rodando = [], []
        self.grupo, self.travas, self.chrome = (self.pasta / nome for nome in ("grupo", "travas", "chrome.lock"))
        self.grupo.write_text("0::/user.slice/app.slice/crew-herdr.service\n")
        self.travas.write_text("")
        trocas = {
            "PASTA": self.pasta / "systemd",
            "CGROUP": self.pasta / "cg",
            "MEU_GRUPO": self.grupo,
            "TRAVAS": self.travas,
            "TRAVA_DO_CHROME": self.chrome,
            "systemctl": self.systemctl,
            "print": mock.Mock(),
        }
        for nome, valor in trocas.items():
            troca = mock.patch.object(coletas, nome, valor, create=True)
            troca.start()
            self.addCleanup(troca.stop)

    def peso(self, unidade):
        arquivo = self.pasta / "systemd" / f"{unidade}.d" / coletas.NOME
        return arquivo.read_text().strip().split("=")[1] if arquivo.is_file() else "[not set]"

    def systemctl(self, *args):
        self.pedidos.append(args)
        if args[0] == "list-units":
            return "\n".join(f"{nome} loaded active running x" for nome in self.rodando)
        if "LoadState" in args:
            return "not-found" if args[1] in coletas.JANELAS else "loaded"
        if args[0] == "show":
            if args[1] in coletas.JANELAS and "CPUWeight" in args:
                return "[not set]"
            return "/app/" + args[1] if "ControlGroup" in args else self.peso(args[1])
        return ""


class Peso(Base):
    def arquivos(self):
        return sorted(
            str(p.relative_to(self.pasta / "systemd")) for p in (self.pasta / "systemd").rglob("*") if p.is_file()
        )

    def test_liga_e_desliga_sem_reiniciar_nada_nem_encostar_no_robo(self):
        alheio = self.pasta / "systemd" / "meus-posts.service.d" / "50-separa-as-redes.conf"
        alheio.parent.mkdir(parents=True)
        alheio.write_text("[Service]\n")
        self.assertEqual(coletas.ligar(), 0)
        self.assertEqual(self.peso("radar.service"), "500")
        self.assertFalse(
            [nome for nome in self.arquivos() if "chrome" in nome.lower() or "x-sai" in nome or "publicar" in nome]
        )
        self.assertEqual(coletas.desligar(), 0)
        self.assertEqual(self.arquivos(), ["meus-posts.service.d/50-separa-as-redes.conf"])
        self.assertEqual({pedido[0] for pedido in self.pedidos}, {"daemon-reload", "show"})

    def test_a_janela_do_whatsapp_ganha_o_peso_e_nao_segura_a_fila(self):
        self.assertEqual(coletas.ligar(), 0)
        self.assertEqual(self.peso("whatsapp-web-sessao.service"), "500")
        self.assertEqual(coletas.desligar(), 0)
        self.assertEqual(coletas.conferir(), 1)
        self.assertNotIn("whatsapp-web-sessao.service", (*coletas.COLETAS, *coletas.POSTS))

    def test_o_peso_que_o_kernel_nao_aplicou_reprova(self):
        real = self.pasta / "cg" / "app" / "meus-posts.service" / "cpu.weight"
        real.parent.mkdir(parents=True)
        real.write_text("100\n")
        self.assertEqual(coletas.ligar(), 1)
        real.write_text("500\n")
        self.assertEqual(coletas.conferir(), 0)


class EmAndamento(Base):
    def test_diz_o_que_esta_rodando_e_so_pergunta_por_coleta_e_post(self):
        self.assertEqual(coletas.em_andamento(), [])
        self.rodando = ["radar.service", "x-sai-atencao.service"]
        self.assertEqual(coletas.em_andamento(), self.rodando)
        self.assertNotIn("meus-posts.service", self.pedidos[0])
        self.assertNotIn("robo-x-chrome.service", self.pedidos[0])

    def test_a_coleta_que_pede_um_pesado_nao_espera_a_si_mesma(self):
        self.rodando = ["coletor-diario.service"]
        self.grupo.write_text("0::/user.slice/app.slice/coletor-diario.service\n")
        self.assertEqual(coletas.em_andamento(), [])

    def test_o_post_pelo_app_aparece_pela_trava_do_chrome(self):
        self.chrome.write_text("")
        info = self.chrome.stat()
        self.assertEqual(coletas.em_andamento(), [])
        disco = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}"
        self.travas.write_text(f"1: FLOCK  ADVISORY  WRITE 9 {disco}:{info.st_ino} 0 EOF\n")
        self.assertEqual(coletas.em_andamento(), ["Chrome do robô"])
        self.travas.write_text(f"1: FLOCK  ADVISORY  WRITE 9 {disco}:{info.st_ino}1 0 EOF\n")
        self.assertEqual(coletas.em_andamento(), [])

    def test_sem_systemd_a_fila_segue(self):
        for erro in (
            FileNotFoundError(),
            subprocess.CalledProcessError(1, "systemctl"),
            subprocess.TimeoutExpired("systemctl", 30),
        ):
            with self.subTest(erro=erro), mock.patch.object(coletas, "systemctl", side_effect=erro):
                self.assertEqual(coletas.em_andamento(), [])


if __name__ == "__main__":
    unittest.main()
