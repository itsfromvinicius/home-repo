import fcntl
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

from scripts.robo_facebook import chrome

RAIZ = Path(__file__).resolve().parents[2]
CHROME, PAGINA = "robo-facebook-chrome", "robo-facebook-login"
FALSOS = {
    "systemd-run": """
        for a in "$@"; do case $a in --unit=*) u=${a#--unit=};; esac; done
        [ -e "$F/segura-$u" ] && { touch "$F/chegou"; while [ -e "$F/segura-$u" ]; do /bin/sleep .05; done; }
        [ -e "$F/quebra-$u" ] && exit 1
        printf '%s\\n' "$@" > "$F/unidade-$u"
    """,
    "systemctl": """
        for u in "$@"; do :; done; u=${u%.service}
        case " $* " in
        *" is-active "*) [ -e "$F/unidade-$u" ];;
        *" stop "*) rm -f "$F/unidade-$u";;
        *" show "*) [ -e "$F/unidade-$u" ] && echo loaded || echo not-found;;
        esac
    """,
    "curl": """
        case "$*" in
        *:9237/*) grep -q remote-debugging-port "$F/unidade-robo-facebook-chrome" 2>/dev/null;;
        *) [ -e "$F/unidade-robo-facebook-login" ] && [ ! -e "$F/muda" ];;
        esac
    """,
    "tailscale": """
        echo "$*" >> "$F/tailscale"
        [ "$1" = status ] && echo '{"Self":{"DNSName":"teste.local."}}'
        exit 0
    """,
    "awk": 'cat "$F/livre" 2>/dev/null || echo 9000',
    "xauth": "exit 0",
    "mcookie": "echo 0",
    "sleep": "exit 0",
}


@unittest.skipUnless(shutil.which("flock"), "sem flock neste ambiente")
class NaJanela(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name)
        self.f, bin_, self.corre = (self.casa / n for n in ("f", "bin", "corre"))
        for nova in (self.f, bin_, self.corre, self.casa / "video-dados"):
            nova.mkdir()
        (self.casa / "video-dados" / "contas-das-redes.md").write_text("E-mail para tudo: pessoa@example.com\n")
        for nome, corpo in FALSOS.items():
            (bin_ / nome).write_text("#!/bin/bash\n" + textwrap.dedent(corpo) + "\n")
            (bin_ / nome).chmod(0o700)
        self.ambiente = os.environ | {
            "HOME": str(self.casa),
            "XDG_RUNTIME_DIR": str(self.corre),
            "F": str(self.f),
            "PATH": f"{bin_}:{os.environ['PATH']}",
        }

    def comecar(self, acao):
        return subprocess.Popen(
            [str(chrome.LOGIN), acao], env=self.ambiente, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )

    def pedir(self, acao):
        processo = self.comecar(acao)
        dito = processo.communicate(timeout=30)[0]
        return processo.returncode, dito

    def unidade(self, nome):
        arquivo = self.f / f"unidade-{nome}"
        return arquivo.read_text() if arquivo.exists() else ""

    def esperar(self, pronto):
        fim = time.monotonic() + 15
        while not pronto():
            self.assertLess(time.monotonic(), fim)
            time.sleep(0.02)

    def nada_sobrou(self):
        self.assertEqual((self.unidade(CHROME), self.unidade(PAGINA)), ("", ""))
        self.assertFalse((self.casa / ".local/share/robo-facebook/senha").exists())
        self.assertFalse((self.corre / "robo-facebook/entrada.html").exists())

    def test_liga_e_para(self):
        codigo, dito = self.pedir("ligar")
        self.assertEqual(codigo, 0, dito)
        self.assertIn("no ar: https://teste.local", dito)
        self.assertNotIn("remote-debugging", self.unidade(CHROME))
        self.assertEqual(self.pedir("parar")[0], 0)
        self.nada_sobrou()

    def test_todo_chrome_tem_prazo(self):
        for acao in ("ligar", "abrir-porta"):
            with self.subTest(acao):
                self.assertEqual(self.pedir(acao)[0], 0)
                self.assertRegex(self.unidade(CHROME), r"RuntimeMaxSec=\d+min")
                self.pedir("parar")

    def test_ligar_que_falha_nao_deixa_nada(self):
        for falha in (f"quebra-{PAGINA}", "muda"):
            with self.subTest(falha):
                (self.f / falha).touch()
                self.assertNotEqual(self.pedir("ligar")[0], 0)
                self.nada_sobrou()
                (self.f / falha).unlink()

    def test_abrir_porta_durante_o_ligar_nao_troca_o_chrome(self):
        segura = self.f / f"segura-{PAGINA}"
        segura.touch()
        ligando = self.comecar("ligar")
        self.esperar((self.f / "chegou").exists)
        codigo, dito = self.pedir("abrir-porta")
        segura.unlink()
        ligando.communicate(timeout=30)
        self.assertEqual((codigo, ligando.returncode), (1, 0), dito)
        self.assertNotIn("remote-debugging", self.unidade(CHROME))

    def test_sem_memoria_nao_abre_nada(self):
        for livre, codigo in ((1499, 1), (1500, 0)):
            (self.f / "livre").write_text(str(livre))
            for acao in ("ligar", "abrir-porta"):
                with self.subTest(acao, livre=livre):
                    saiu, dito = self.pedir(acao)
                    self.assertEqual(
                        (saiu, "SEM FOLGA" in dito, bool(self.unidade(CHROME))),
                        (codigo, bool(codigo), not codigo),
                        dito,
                    )
                    self.pedir("parar")

    def test_um_comando_por_vez(self):
        self.pedir("ligar")
        with open(self.corre / "robo-facebook/tranca", "w") as tranca:
            fcntl.flock(tranca, fcntl.LOCK_EX)
            for acao in ("ligar", "abrir-porta", "roteiro"):
                self.assertIn("outro comando", self.pedir(acao)[1])
            parando = self.comecar("parar")
            time.sleep(0.5)
            self.assertIsNone(parando.poll())
            self.assertTrue(self.unidade(PAGINA))
        self.assertIn("desligados", parando.communicate(timeout=30)[0])
        self.nada_sobrou()

    def test_fechar_porta_so_fecha_o_chrome_do_robo(self):
        self.pedir("ligar")
        self.pedir("fechar-porta")
        self.assertTrue(self.unidade(CHROME))
        self.pedir("parar")
        self.pedir("abrir-porta")
        self.assertIn("remote-debugging-port", self.unidade(CHROME))
        self.pedir("fechar-porta")
        self.nada_sobrou()

    def test_robo_mandado_parar_fecha_o_chrome(self):
        codigo = """
            import sys, time
            from unittest import mock
            sys.modules["playwright"] = sys.modules["playwright.sync_api"] = mock.MagicMock()
            from scripts.robo_facebook import chrome
            with chrome.navegador(1000):
                sys.stdout.write("aberto\\n"); sys.stdout.flush()
                time.sleep(30)
        """
        robo = subprocess.Popen(
            [sys.executable, "-c", textwrap.dedent(codigo)],
            cwd=RAIZ,
            env=self.ambiente,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(robo.stdout.close)
        self.addCleanup(robo.kill)
        self.assertEqual(robo.stdout.readline(), "aberto\n")
        self.assertTrue(self.unidade(CHROME))
        robo.send_signal(signal.SIGTERM)
        self.assertEqual(robo.wait(timeout=30), 128 + signal.SIGTERM)
        self.nada_sobrou()


if __name__ == "__main__":
    unittest.main()
