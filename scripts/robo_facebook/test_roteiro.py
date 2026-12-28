import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.robo_facebook.test_tela import navegador_existe

CURTA, LONGA = "EAA" + "c" * 40, "EAA" + "L" * 60
CERTAS = "pages_show_list, pages_read_engagement, pages_manage_posts, public_profile"
INSTAGRAM_ERRADO = (
    "instagram_basic",
    "instagram_manage_contents",
    "instagram_basic, instagram_manage_contents, instagram_content_publish",
)
EXPLORER = f"<button>Generate Access Token</button><input value='{CURTA}'>"
DEBUG = """<input><button onclick="r.hidden=false">Debug</button><div id=r hidden><p>APP</p><p>PERMISSOES</p>
<button onclick="l.textContent='EAA'+'L'.repeat(60)">Extend Access Token</button><p id=l></p></div>"""


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class NoRoteiro(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        from scripts.robo_facebook.janela import roteiro

        self.modulo, self.app, self.permissoes, self.explorer = roteiro, "canal-envio", CERTAS, EXPLORER
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casas = [Path(pasta.name) / n for n in ("home-repo", "worktree")]
        for casa in self.casas:
            (casa / "scripts").mkdir(parents=True)
            (casa / "scripts" / "chave_pagina.py").touch()
        remendo = mock.patch.object(roteiro, "CASAS_DO_GUARDAR", tuple(self.casas))
        remendo.start()
        self.addCleanup(remendo.stop)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        navegador = pw.chromium.launch()
        self.addCleanup(navegador.close)
        self.contexto = navegador.new_context()
        self.contexto.route("**/*", self.servir)
        self.entrar()
        self.roteiro = roteiro.Roteiro(self.contexto, Path(pasta.name))
        self.contexto.set_default_timeout(1500)
        self.roteiro.pagina.goto(roteiro.LUGARES["explorer"])

    def entrar(self):
        self.contexto.add_cookies([{"name": "c_user", "value": "1", "domain": ".facebook.com", "path": "/"}])

    def servir(self, rota):
        corpo = (
            DEBUG.replace("APP", self.app).replace("PERMISSOES", self.permissoes)
            if "/debug/" in rota.request.url
            else self.explorer
        )
        rota.fulfill(body=corpo, content_type="text/html")

    def pedir(self, *pedido):
        resposta = self.roteiro.atender(list(pedido))
        self.assertNotIn("EAA", resposta)
        return resposta

    def guardar(self, **feito):
        with mock.patch.object(self.modulo.subprocess, "run", **feito) as chamado:
            return self.pedir("guardar"), chamado

    def test_chave_vai_so_pela_entrada_padrao_e_some_depois(self):
        self.assertIn("combinadas", self.pedir("levar"))
        self.assertIn("memória", self.pedir("estender"))
        resposta, chamado = self.guardar(return_value=subprocess.CompletedProcess([], 0, "deu certo", ""))
        self.assertEqual(resposta, "chave guardada, SEM Instagram")
        self.assertNotIn("--instagram", chamado.call_args.args[0])
        self.assertEqual(chamado.call_args.kwargs["input"], LONGA)
        self.assertNotIn(LONGA, " ".join(chamado.call_args.args[0]))
        self.assertIn("primeiro: estender", self.pedir("guardar"))

    def test_com_as_duas_do_instagram_guarda_as_duas_chaves(self):
        self.permissoes = CERTAS + ", instagram_basic, instagram_manage_contents"
        self.assertIn("combinadas, com Instagram", self.pedir("levar"))
        self.pedir("estender")
        dito = "Página: deu certo\nInstagram: ERRO, a conta não é a nossa; nada foi guardado"
        resposta, chamado = self.guardar(return_value=subprocess.CompletedProcess([], 3, dito, ""))
        self.assertIn("saiu com 3: Página: deu certo", resposta)
        self.assertEqual(chamado.call_args.args[0][-1], "--instagram")
        self.assertEqual(
            self.guardar(return_value=subprocess.CompletedProcess([], 0, "", ""))[0], "chave guardada, com Instagram"
        )

    def test_falha_ao_guardar_aparece_sem_a_chave(self):
        self.pedir("levar")
        self.pedir("estender")
        self.assertIn(
            "saiu com 1: erro [chave]",
            self.guardar(return_value=subprocess.CompletedProcess([], 1, f"erro {LONGA}", ""))[0],
        )
        for erro in (FileNotFoundError(), subprocess.TimeoutExpired("x", 1)):
            self.assertIn("não respondeu", self.guardar(side_effect=erro)[0])

    def test_permissao_a_mais_a_menos_ou_app_errado_nao_deixa_estender(self):
        for app, permissoes in (
            ("canal-envio", CERTAS + ", ads_management"),
            ("canal-envio", "pages_show_list"),
            ("outro", CERTAS),
            *(("canal-envio", f"{CERTAS}, {mais}") for mais in INSTAGRAM_ERRADO),
        ):
            with self.subTest(app=app, permissoes=permissoes):
                self.app, self.permissoes = app, permissoes
                self.roteiro.pagina.goto(self.modulo.LUGARES["explorer"])
                self.assertRegex(self.pedir("levar"), "RECUSADO|NÃO DEU")
                self.assertIn("primeiro: levar", self.pedir("estender"))

    def test_na_vez_do_dono_ou_com_senha_na_tela_recusa_tudo(self):
        tudo = (
            ("foto",),
            ("levar",),
            ("estender",),
            ("abrir", "explorer"),
            ("tocar", "button", "Generate Access Token"),
        )
        self.pedir("passar")
        for pedido in tudo:
            self.assertIn("vez do dono", self.pedir(*pedido))
        self.pedir("retomar")
        self.explorer = "<input type=password>"
        self.roteiro.pagina.reload()
        for pedido in tudo:
            self.assertIn("há senha na tela", self.pedir(*pedido))

    def test_sem_conta_aberta_ou_no_consentimento_recusa(self):
        self.contexto.new_page().goto("https://www.facebook.com/v25.0/dialog/oauth")
        self.assertIn("a tela é do dono", self.pedir("foto"))
        self.contexto.clear_cookies()
        self.assertIn("a conta não está aberta", self.pedir("foto"))

    def test_com_chave_na_tela_nao_fotografa_nem_navega_nem_toca(self):
        for pedido in (("foto",), ("abrir", "explorer"), ("tocar", "button", "Generate Access Token")):
            self.assertIn("há chave na tela", self.pedir(*pedido))

    def sem_chave(self, corpo):
        self.explorer = corpo
        self.roteiro.pagina.goto(self.modulo.LUGARES["explorer"])

    def test_so_toca_nos_botoes_da_lista(self):
        self.sem_chave(
            "<button onclick='document.title=1'>Continue</button><a href=# onclick='document.title=1'>Meta App</a>"
        )
        for pedido in (("button", "Continue"), ("link", "Meta App")):
            self.assertIn("não está na lista", self.pedir("tocar", *pedido))
        self.assertEqual(self.roteiro.pagina.title(), "")

    def test_gerar_a_chave_passa_a_vez_mesmo_se_o_clique_falha(self):
        for botao in ("<button>Generate Access Token</button>", "<button disabled>Generate Access Token</button>", ""):
            with self.subTest(botao):
                self.roteiro.do_dono = False
                self.sem_chave(botao)
                self.assertIn("do dono", self.pedir("tocar", "button", "Generate Access Token"))
                self.assertIn("é a vez do dono", self.pedir("foto"))

    def test_guarda_de_onde_o_comando_estiver(self):
        self.pedir("levar")
        self.pedir("estender")
        for falta, usada in ((None, self.casas[0]), (self.casas[0], self.casas[1])):
            if falta:
                (falta / "scripts" / "chave_pagina.py").unlink()
            chamado = self.guardar(return_value=subprocess.CompletedProcess([], 1, "", ""))[1]
            self.assertEqual(chamado.call_args.kwargs["cwd"], usada)

    def test_sem_o_comando_que_guarda_nem_gera_a_chave(self):
        for casa in self.casas:
            (casa / "scripts" / "chave_pagina.py").unlink()
        self.sem_chave("<button onclick='document.title=1'>Generate Access Token</button>")
        self.assertIn("não achei nesta máquina", self.pedir("tocar", "button", "Generate Access Token"))
        self.assertEqual((self.roteiro.pagina.title(), self.roteiro.do_dono), ("", False))

    def test_guardar_na_vez_do_dono_nao_mexe_na_tela(self):
        self.pedir("levar")
        self.pedir("estender")
        antes = self.roteiro.pagina.url
        self.pedir("passar")
        resposta, chamado = self.guardar(return_value=subprocess.CompletedProcess([], 0, "deu certo", ""))
        self.assertIn("é a vez do dono", resposta)
        chamado.assert_not_called()
        self.assertEqual(self.roteiro.pagina.url, antes)

    def fotografar(self, corpo):
        self.sem_chave(corpo)
        return Path(self.pedir("foto")).read_bytes()

    def test_foto_tampa_os_campos(self):
        molde = "<p>{0}</p><input value={1}><textarea>{1}</textarea><pre>{1}</pre><code>{1}</code><div contenteditable=true style='width:200px'>{1}</div>"
        limpa = self.fotografar(molde.format("a", "11111"))
        self.assertEqual(limpa, self.fotografar(molde.format("a", "88888")))
        self.assertNotEqual(limpa, self.fotografar(molde.format("b", "11111")))


if __name__ == "__main__":
    unittest.main()
