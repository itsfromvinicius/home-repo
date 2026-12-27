import fcntl
import itertools
import json
import os
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts.robo_facebook import chrome

RAIZ = Path(__file__).resolve().parents[2]
CHROME, PAGINA = "robo-facebook-chrome", "robo-facebook-login"
TODAS = tuple(f"robo-{rede}-{parte}" for rede in chrome.PORTAS for parte in ("chrome", "login"))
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
        *" list-timers "*) cat "$F/timers" 2>/dev/null || echo "[]"; exit;;
        *" list-units "*) cat "$F/servicos" 2>/dev/null; exit 0;;
        *" is-active "*) [ -e "$F/unidade-$u" ];;
        *" stop "*) for u in "$@"; do rm -f "$F/unidade-${u%.service}"; done;;
        *" show "*) [ -e "$F/unidade-$u" ] && echo loaded || echo not-found;;
        esac
    """,
    "curl": """
        case "$*" in
        *:9237/*) grep -q remote-debugging-port "$F/unidade-robo-facebook-chrome" 2>/dev/null;;
        *:9238/*) grep -q remote-debugging-port "$F/unidade-robo-tiktok-chrome" 2>/dev/null;;
        *:4542/*) [ -e "$F/unidade-robo-tiktok-login" ];;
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


def em(minutos):
    return (datetime.now().astimezone() + timedelta(minutes=minutos)).isoformat()


@unittest.skipUnless(shutil.which("flock"), "sem flock neste ambiente")
class NaJanela(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name)
        self.f, bin_, self.corre = (self.casa / n for n in ("f", "bin", "corre"))
        for nova in (
            self.f,
            bin_,
            self.corre,
            self.casa / "video-dados/persona/posts",
            self.casa / "home-repo/scripts",
        ):
            nova.mkdir(parents=True)
        self.marcar()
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

    def marcar(self, **fichas):
        (self.casa / "video-dados/persona/posts/robo-pc.json").write_text(json.dumps(fichas))

    def comecar(self, acao):
        return subprocess.Popen(
            [str(chrome.LOGIN), *acao.split()],
            env=self.ambiente,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def pedir(self, acao):
        processo = self.comecar(acao)
        dito = processo.communicate(timeout=30)[0]
        return processo.returncode, dito

    def unidade(self, nome):
        arquivo = self.f / f"unidade-{nome}"
        return arquivo.read_text() if arquivo.exists() else ""

    def esperar(self, pronto):
        fim = time.monotonic() + 40
        while not pronto():
            self.assertLess(time.monotonic(), fim)
            time.sleep(0.02)

    def nada_sobrou(self):
        self.assertEqual([u for u in TODAS if self.unidade(u)], [])
        for rede in chrome.PORTAS:
            self.assertFalse((self.casa / f".local/share/robo-{rede}/senha").exists())
            self.assertFalse((self.corre / f"robo-{rede}/entrada.html").exists())

    def test_liga_e_para(self):
        codigo, dito = self.pedir("ligar")
        self.assertEqual(codigo, 0, dito)
        self.assertIn("no ar: https://teste.local", dito)
        self.assertNotIn("remote-debugging", self.unidade(CHROME))
        self.assertEqual(self.pedir("parar")[0], 0)
        self.nada_sobrou()

    def test_facebook_continua_nos_mesmos_lugares(self):
        casa, corre = self.casa / ".local/share/robo-facebook", self.corre / "robo-facebook"
        for pedido in ("ligar", "facebook ligar"):
            with self.subTest(pedido):
                codigo, dito = self.pedir(pedido)
                self.assertEqual((codigo, "no ar: https://teste.local:8474/" in dito), (0, True), dito)
                self.assertIn("facebook.com/login/?email=pessoa%40example.com", (corre / "entrada.html").read_text())
                self.assertEqual(
                    self.unidade(CHROME).split("chrome.sh\n")[1].split(),
                    [":97", f"{corre}/xauth", f"{casa}/perfil", str(corre), f"file://{corre}/entrada.html"],
                )
                self.assertEqual(
                    self.unidade(PAGINA).split("pagina.sh\n")[1].split(),
                    [
                        ":97",
                        f"{corre}/xauth",
                        f"{corre}/vnc.sock",
                        f"{casa}/senha",
                        "4541",
                        f"{PAGINA}.service",
                        "Facebook",
                    ],
                )
                self.pedir("parar")
                self.nada_sobrou()
        self.assertIn("porta: 127.0.0.1:9237", self.pedir("abrir-porta")[1])

    def test_tiktok_nao_divide_nada_com_o_facebook(self):
        codigo, dito = self.pedir("tiktok ligar")
        self.assertEqual((codigo, "no ar: https://teste.local:8475/" in dito), (0, True), dito)
        usado = self.unidade("robo-tiktok-chrome") + self.unidade("robo-tiktok-login")
        for do_facebook in ("robo-facebook", ":97", "4541", "8474"):
            self.assertNotIn(do_facebook, usado)
        entrada = (self.corre / "robo-tiktok/entrada.html").read_text()
        self.assertIn('"https://www.tiktok.com/login"', entrada)
        self.assertNotIn("example.com", entrada)
        self.assertIn("RECUSADO", self.pedir("tiktok roteiro")[1])
        self.pedir("tiktok parar")
        self.nada_sobrou()
        self.assertIn("porta: 127.0.0.1:9238", self.pedir("tiktok abrir-porta")[1])

    def test_so_o_facebook_diz_que_o_email_ja_esta_escrito(self):
        janela, senha = chrome.LOGIN.parent, self.casa / "senha"
        senha.write_text("x")
        for nome in ("Facebook", "TikTok"):
            with (
                mock.patch.dict(sys.modules, aiohttp=mock.MagicMock()),
                mock.patch.object(sys, "argv", ["pagina.py", "soquete", str(senha), "1", "unidade", nome]),
            ):
                pagina = runpy.run_path(str(janela / "pagina.py"))
            self.assertEqual(pagina["BOLACHA"], f"robo_{nome.lower()}")
            for arquivo in ("tela.html", "entrar.html"):
                dado, original = pagina["escrito"](arquivo), (janela / arquivo).read_text(encoding="utf-8")
                self.assertEqual(dado == original, nome == "Facebook")
                self.assertIn(f"Login no {nome}", dado)
                self.assertEqual("e-mail já está" in dado, nome == "Facebook" and arquivo == "tela.html")

    def test_rede_fora_da_lista_nao_abre(self):
        for pedido in (
            "instagram ligar",
            "https://exemplo.com ligar",
            "tiktok https://exemplo.com",
            "../x abrir-porta",
        ):
            with self.subTest(pedido):
                codigo, dito = self.pedir(pedido)
                self.assertEqual((codigo, dito.startswith("uso:")), (1, True), dito)
                self.nada_sobrou()

    def test_uma_janela_por_vez(self):
        redes, modos = ("facebook", "tiktok"), ("ligar", "abrir-porta")
        for aberta, modo, pedido in itertools.product(redes, modos, modos):
            outra = redes[1 - redes.index(aberta)]
            with self.subTest(aberta=aberta, modo=modo, pedido=pedido):
                self.assertEqual(self.pedir(f"{aberta} {modo}")[0], 0)
                codigo, dito = self.pedir(f"{outra} {pedido}")
                self.assertEqual((codigo, "JÁ EM USO" in dito), (1, True), dito)
                self.assertTrue(self.unidade(f"robo-{aberta}-chrome"))
                self.assertFalse(self.unidade(f"robo-{outra}-chrome"))
                self.pedir(f"{aberta} parar")
        self.nada_sobrou()

    def test_post_perto_nao_deixa_ligar(self):
        casos = {
            "marcado em 59": ({"fase": "marcado", "quando": em(59)}, 1),
            "marcado em 61": ({"fase": "marcado", "quando": em(61)}, 0),
            "atrasado 10": ({"fase": "marcado", "quando": em(-10)}, 1),
            "saindo": ({"fase": "chamando", "quando": em(-60)}, 1),
            "agora": ({"fase": "esperando", "quando": None}, 1),
            "já saiu": ({"fase": "saiu", "quando": em(5)}, 0),
        }
        for nome, (ficha, codigo) in casos.items():
            for rede in chrome.PORTAS:
                with self.subTest(nome, rede=rede):
                    self.marcar(peca=ficha)
                    saiu, dito = self.pedir(f"{rede} ligar")
                    self.assertEqual((saiu, "post marcado" in dito), (codigo, bool(codigo)), dito)
                    self.assertEqual(bool(self.unidade(f"robo-{rede}-chrome")), not codigo)
                    self.pedir(f"{rede} parar")

    def test_post_armado_no_systemd_nao_deixa_ligar(self):
        casos = (
            (
                "timers",
                json.dumps([{"next": datetime.fromisoformat(em(50)).timestamp() * 1e6, "unit": "x-sai-um.timer"}]),
                1,
            ),
            (
                "timers",
                json.dumps(
                    [
                        {"next": datetime.fromisoformat(em(70)).timestamp() * 1e6, "unit": "x-sai-um.timer"},
                        {"next": None, "unit": "x"},
                    ]
                ),
                0,
            ),
            ("servicos", "robo-facebook-post-um.service loaded active running Um\n", 1),
        )
        for arquivo, texto, codigo in casos:
            with self.subTest(texto):
                (self.f / arquivo).write_text(texto)
                self.assertEqual(self.pedir("ligar")[0], codigo)
                self.pedir("parar")
                (self.f / arquivo).unlink()

    def test_sem_saber_dos_posts_nao_liga(self):
        lista = self.casa / "video-dados/persona/posts/robo-pc.json"
        for estrago in (lambda: lista.write_text("{"), lambda: lista.write_text('{"a": {}}'), lista.unlink):
            estrago()
            codigo, dito = self.pedir("ligar")
            self.assertEqual((codigo, "não consegui conferir" in dito), (1, True), dito)
            self.nada_sobrou()

    def vigiar(self, rede="facebook", parar=None):
        (self.casa / "home-repo/scripts/crew.py").write_text(
            "import glob, os, sys\nf = os.environ['F']\naberto = glob.glob(f + '/unidade-*-chrome')\n"
            "open(f + '/avisos', 'a').write(' '.join(sys.argv[1:]) + (' CHROME ABERTO' if aberto else '') + '\\n')\n"
        )
        ordem = self.unidade(f"robo-{rede}-vigia").split("--\n")[1].split()
        ordem = [*ordem[:6], *parar] if parar else ordem
        vigia = subprocess.Popen(ordem, env=self.ambiente, stdout=subprocess.DEVNULL)
        self.addCleanup(vigia.kill)
        return ordem, vigia

    def avisos(self):
        arquivo = self.f / "avisos"
        return arquivo.read_text() if arquivo.exists() else ""

    def segue_aberta(self, vigia):
        with self.assertRaises(subprocess.TimeoutExpired):
            vigia.wait(timeout=1)
        self.assertTrue(self.unidade(PAGINA))

    def test_vigia_fecha_quando_falta_memoria_sem_esperar_a_vez(self):
        for rede in chrome.PORTAS:
            with self.subTest(rede):
                (self.f / "livre").write_text("9000")
                self.pedir(f"{rede} ligar")
                (self.f / "livre").write_text("800")
                ordem, vigia = self.vigiar(rede)
                self.assertIn(f"--setenv=PATH={self.ambiente['PATH']}\n", self.unidade(f"robo-{rede}-vigia"))
                self.assertEqual(
                    ordem[1:],
                    [
                        *(rede, f"robo-{rede}-login.service", f"robo-{rede}-chrome.service", "800", "60"),
                        *(str(chrome.LOGIN), rede, "parar"),
                    ],
                )
                with self.assertRaises(subprocess.TimeoutExpired):
                    vigia.wait(timeout=1)
                self.assertTrue(self.unidade(f"robo-{rede}-login"))
                with open(self.corre / "robo-facebook/tranca", "w") as tranca:
                    fcntl.flock(tranca, fcntl.LOCK_EX)
                    (self.f / "livre").write_text("799")
                    self.esperar(lambda r=rede: self.avisos().count(f"({r}): FECHEI") == 2)
                    self.assertFalse(self.unidade(f"robo-{rede}-login"))
                self.assertEqual(vigia.wait(timeout=30), 0)
                self.nada_sobrou()
        self.assertEqual([self.avisos().count(f"tell {quem}") for quem in ("chief", "home-capas-shorts")], [2, 2])
        self.assertNotIn("CHROME ABERTO", self.avisos())

    def test_vigia_usa_o_parar_que_recebeu(self):
        self.pedir("ligar")
        em_uso = self.casa / "em-uso.sh"
        em_uso.write_text(f'#!/bin/bash\necho "$*" >> "$F/pedidos"\nexec "{chrome.LOGIN}" "$@"\n')
        em_uso.chmod(0o700)
        (self.f / "livre").write_text("799")
        _, vigia = self.vigiar(parar=[str(em_uso), "parar"])
        self.assertEqual(vigia.wait(timeout=30), 0)
        self.assertEqual((self.f / "pedidos").read_text(), "parar\n")
        self.nada_sobrou()

    def test_post_novo_no_meio_avisa_uma_vez_e_fecha_20_min_antes(self):
        self.pedir("ligar")
        _, vigia = self.vigiar()
        self.segue_aberta(vigia)
        self.assertEqual(self.avisos(), "")
        self.marcar(novo={"fase": "marcado", "quando": em(22)})
        self.esperar(lambda: self.avisos().count("Continua aberta") == 2)
        self.segue_aberta(vigia)
        self.assertEqual(self.avisos().count("novo sai às"), 2)
        self.marcar(novo={"fase": "marcado", "quando": em(19.9)})
        self.assertEqual(vigia.wait(timeout=30), 0)
        self.assertEqual(self.avisos().count("FECHEI"), 2)
        self.nada_sobrou()

    def test_troca_de_maos_le_os_posts_de_novo(self):
        self.pedir("ligar")
        for minutos, frase in ((19, "não troquei de mãos"), (30, "o login ainda não está gravado")):
            self.marcar(novo={"fase": "marcado", "quando": em(minutos)})
            codigo, dito = self.pedir("roteiro")
            self.assertEqual((codigo, frase in dito, "novo sai às" in dito), (1, True, True), dito)
            self.assertTrue(self.unidade(CHROME))

    def test_vigia_sai_quando_a_pagina_fecha(self):
        self.pedir("ligar")
        ordem = self.unidade("robo-facebook-vigia").split("--\n")[1].split()
        self.pedir("parar")
        self.assertEqual(subprocess.run(ordem, env=self.ambiente, timeout=10, check=False).returncode, 0)
        self.assertFalse((self.f / "avisos").exists())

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
            for acao in ("ligar", "abrir-porta", "roteiro", "tiktok ligar", "tiktok abrir-porta"):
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
