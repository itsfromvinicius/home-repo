import contextlib
import json
import unittest
from unittest.mock import Mock, call, patch

from scripts.robo_facebook import __main__, apagar, pedido, postar, tela
from scripts.robo_facebook.falso import FacebookFalso
from scripts.robo_facebook.test_envio import Base, TelaDeMentira
from scripts.robo_facebook.test_tela import navegador_existe


class Recibo(Base):
    def test_recusa_antes_de_abrir_o_navegador(self):
        robo = postar.Robo(self.casa, avisar=self.avisos.append)
        post, arquivo, dados = postar._reservar(robo, "a", self.selo())
        dados.update(estado="SAIU", perfil="100001", link=robo.base + "/100001/posts/abc")
        dados["envio"] = postar.marca_do_envio(dados)
        for defeito in (
            {"link": robo.base + "/100001/posts/def"},
            {"estado": "NÃO SEI"},
            {"estado": "tentando"},
            {"perfil": "999"},
            {"perfil": None},
            {"nome": "0"},
            {"nome": "b"},
            {"texto": ""},
            {"selo": "mudou"},
            {"texto": "mudou"},
            {"link": robo.base + ".invalid/abc/posts/1"},
            {"link": robo.base + "/me"},
        ):
            with self.subTest(defeito):
                alterado = dados | defeito
                if not alterado["link"].endswith("/def"):
                    alterado["envio"] = postar.marca_do_envio(alterado)
                arquivo.write_text(json.dumps(alterado))
                with self.assertRaises(apagar.pedido.Recusado):
                    apagar._recibo(robo, post, self.selo())
        for valor in ("!", "z"):
            with self.subTest(valor):
                arquivo.write_text(json.dumps(dados))
                with self.assertRaisesRegex(pedido.Recusado, "pedido ou selo"):
                    apagar._recibo(robo, post, valor)
                adulterado = dados | {"selo": valor}
                adulterado["envio"] = postar.marca_do_envio(adulterado)
                arquivo.write_text(json.dumps(adulterado))
                with self.assertRaisesRegex(pedido.Recusado, "pedido ou selo"):
                    apagar._recibo(robo, post, valor)
                arquivo.write_text(json.dumps(dados | {"envio": valor}))
                with self.assertRaisesRegex(pedido.Recusado, "recibo alterado"):
                    apagar._recibo(robo, post, self.selo())


class Travas(Base):
    def setUp(self):
        super().setUp()
        self.pagina = Mock()
        self.robo = postar.Robo(
            self.casa, lambda _: contextlib.nullcontext(self.pagina), avisar=self.avisos.append, tela=TelaDeMentira()
        )
        self.link = self.robo.base + "/100001/posts/123"
        self.robo.tela.confirmar = lambda *_: self.link
        self.assertTrue(postar.enviar(self.robo, "a", self.selo()).startswith("SAIU:"))
        self.pagina.reset_mock()
        self.alvo = apagar._recibo(self.robo, pedido.ler(self.casa, "a"), self.selo())
        self.pagina.url = self.link
        self.artigo = self.pagina.locator.return_value
        self.artigo.count.return_value = 1
        self.artigo.get_by_role.return_value.get_attribute.return_value = "/100001"
        self.artigo.locator.return_value.inner_text.return_value = self.alvo.post.texto
        self.href = Mock()
        self.href.get_attribute.return_value = self.link
        self.artigo.locator.return_value.all.return_value = [self.href]

    def test_artigo(self):
        with patch.object(tela, "provar"):
            self.assertIs(apagar._post(self.pagina, *self.alvo), self.artigo)
            self.artigo.get_by_role.assert_called_with("link", name="Pessoa de Teste", exact=True)
            for campo, valor in (
                (self.artigo.count, 0),
                (self.artigo.count, 2),
                (self.artigo.is_visible, False),
                (self.href.get_attribute, self.link + "0"),
                (self.href.get_attribute, self.link[:-1]),
                (self.artigo.get_by_role.return_value.get_attribute, "/100000"),
                (self.artigo.get_by_role.return_value.get_attribute, "/999"),
                (self.artigo.get_by_role.return_value.get_attribute, "https://example.org/100001"),
                (self.artigo.locator.return_value.inner_text, self.alvo.post.texto + " extra"),
                (self.artigo.locator.return_value.inner_text, ""),
                (self.artigo.locator.return_value.is_visible, False),
            ):
                anterior, campo.return_value = campo.return_value, valor
                with self.subTest(valor), self.assertRaises(pedido.Recusado):
                    apagar._post(self.pagina, *self.alvo)
                campo.return_value = anterior

    def test_perfil_antes_e_depois(self):
        self.pagina.get_by_role.return_value.count.return_value = 1
        self.pagina.get_by_text.return_value.is_visible.return_value = False
        with (
            patch.object(tela, "_no_perfil"),
            patch.object(tela, "sem_aviso"),
            patch.object(tela, "_artigos_com") as textos,
        ):
            for antes, links, iguais, aceita in (
                (True, 1, 1, True),
                (True, 2, 2, False),
                (True, 2, 1, False),
                (True, 1, 2, False),
                (True, 0, 1, False),
                (False, 1, 0, False),
                (False, 0, 1, False),
                (False, 0, 0, False),
            ):
                self.artigo.all.return_value = [self.artigo] * links
                textos.return_value = [self.artigo] * iguais
                with (
                    self.subTest(antes=antes, links=links, iguais=iguais),
                    contextlib.nullcontext() if aceita else self.assertRaises(pedido.Recusado),
                ):
                    apagar._perfil(self.pagina, self.robo, self.alvo, antes)
            self.pagina.get_by_text.return_value.is_visible.return_value = True
            apagar._perfil(self.pagina, self.robo, self.alvo, False)
            with self.assertRaisesRegex(pedido.Recusado, "não identificado"):
                apagar._perfil(self.pagina, self.robo, self.alvo, True)
            textos.return_value = [self.artigo]
            with self.assertRaisesRegex(pedido.Recusado, "não identificado"):
                apagar._perfil(self.pagina, self.robo, self.alvo, True)

    def test_link_e_texto_em_artigos_distintos(self):
        self.pagina.get_by_role.return_value.count.return_value = 1
        self.artigo.all.return_value = [self.artigo]
        outro = Mock()
        outro.locator.return_value.all.return_value = [outro]
        with (
            patch.object(tela, "_no_perfil"),
            patch.object(tela, "sem_aviso"),
            patch.object(tela, "_artigos_com", return_value=[outro]),
        ):
            for link in (self.link[:-1], self.link + "0"):
                outro.get_attribute.return_value = link
                self.assertFalse(apagar._tem_link(outro, self.link))
                with self.assertRaisesRegex(pedido.Recusado, "não identificado"):
                    apagar._perfil(self.pagina, self.robo, self.alvo, True)

    def test_perfil_incompleto_ou_ambiguo(self):
        with patch.object(tela, "_no_perfil"), patch.object(tela, "sem_aviso"):
            for n in (0, 2):
                self.pagina.get_by_role.return_value.count.return_value = n
                with self.assertRaisesRegex(pedido.Recusado, "perfil não carregou"):
                    apagar._perfil(self.pagina, self.robo, self.alvo, False)

    def test_redirecionamento_antes_ou_depois(self):
        with patch.object(tela, "sem_aviso"), patch.object(apagar, "_perfil") as perfil:
            for url in (self.link[:-1], self.link + "0"):
                self.pagina.url = url
                with self.assertRaisesRegex(pedido.Recusado, "redirecionado"):
                    apagar._post(self.pagina, *self.alvo)
                self.artigo.count.return_value = 0
                with self.assertRaisesRegex(pedido.Recusado, "redirecionado"):
                    apagar._provar(self.pagina, self.robo, self.alvo, self.casa)
            self.pagina.url = self.link
            self.artigo.count.return_value = 1
            with self.assertRaisesRegex(pedido.Recusado, "ainda disponível"):
                apagar._provar(self.pagina, self.robo, self.alvo, self.casa)
            perfil.assert_not_called()

    def test_falha_apos_confirmar_bloqueia_nova_tentativa(self):
        self.pagina.get_by_role.return_value.count.return_value = 0
        dialogo = self.artigo.filter.return_value
        confirmar = dialogo.get_by_role.return_value.click
        confirmar.side_effect = TimeoutError
        with (
            patch.object(apagar, "_perfil"),
            patch.object(apagar, "_post"),
            patch.object(tela, "sem_aviso"),
            patch.object(tela, "abrir_o_post"),
        ):
            self.assertIn("NÃO SEI", apagar.remover(self.robo, "a", self.selo()))
            self.assertIn("RECUSADO", apagar.remover(self.robo, "a", self.selo()))
        confirmar.assert_called_once()
        self.assertFalse((self.casa / "exclusoes/a/resultado.txt").exists())

    def test_comando_e_provas_uma_vez(self):
        self.artigo.count.return_value = 0
        self.pagina.get_by_role.return_value.count.return_value = 0
        pasta = self.casa / "exclusoes/a"
        with (
            patch.object(postar, "Robo", return_value=self.robo),
            patch.object(type(pasta), "mkdir", autospec=True, side_effect=type(pasta).mkdir) as criar,
            patch.object(apagar, "_perfil") as perfil,
            patch.object(apagar, "_post"),
            patch.object(tela, "sem_aviso"),
            patch.object(tela, "abrir_o_post") as abrir,
        ):
            comando = ["apagar", "a", self.selo()]
            self.assertIn("APAGADO", __main__.main(comando))
            self.assertIn("RECUSADO", __main__.main(comando))
        criar.assert_any_call(pasta, mode=0o700, parents=True, exist_ok=True)
        abrir.assert_called_once_with(self.pagina, self.link, pasta / "1-antes.png")
        self.assertEqual(
            perfil.call_args_list, [call(self.pagina, self.robo, self.alvo, antes=a) for a in (True, False)]
        )
        self.assertEqual(
            self.pagina.screenshot.call_args_list,
            [call(path=pasta / nome) for nome in ("2-indisponivel.png", "3-perfil.png")],
        )
        self.assertEqual(pasta.stat().st_mode & 0o777, 0o700)
        self.assertIn("Sem login não provado", (pasta / "resultado.txt").read_text())

    def test_antes_do_clique_nao_gasta_a_tentativa(self):
        (self.casa / postar.PARAR).touch()
        for _ in range(2):
            self.assertIn("NADA FEITO: robô parado", apagar.remover(self.robo, "a", self.selo()))
        self.assertFalse((self.casa / "exclusoes/a/confirmar").exists())

    def test_falha_ao_marcar_e_queda_antes_do_clique(self):
        self.pagina.get_by_role.return_value.count.return_value = 0
        botao = self.artigo.filter.return_value.get_by_role.return_value
        marca = self.casa / "exclusoes/a/confirmar"
        gravar = type(marca).touch

        def cair(arquivo, **opcoes):
            self.assertEqual(opcoes, {"exist_ok": False})
            gravar(arquivo, **opcoes)
            raise SystemExit

        with (
            patch.object(apagar, "_perfil"),
            patch.object(apagar, "_post"),
            patch.object(tela, "sem_aviso"),
            patch.object(tela, "abrir_o_post"),
        ):
            botao.is_enabled.return_value = False
            self.assertIn("NADA FEITO: confirmação desativada", apagar.remover(self.robo, "a", self.selo()))
            botao.is_enabled.return_value = True
            with patch.object(type(marca), "touch", side_effect=OSError):
                self.assertIn("NADA FEITO: OSError", apagar.remover(self.robo, "a", self.selo()))
            self.assertFalse(marca.exists())
            with patch.object(type(marca), "touch", autospec=True, side_effect=cair), self.assertRaises(SystemExit):
                apagar.remover(self.robo, "a", self.selo())
            self.assertTrue(marca.exists())
            self.assertIn("RECUSADO", apagar.remover(self.robo, "a", self.selo()))
        botao.click.assert_not_called()


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class Exclusao(Base):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    @contextlib.contextmanager
    def navegador(self, _):
        pagina = self.browser.new_page()
        pagina.set_default_timeout(1500)
        try:
            yield pagina
        finally:
            self.titulo = pagina.title()
            self.menus = pagina.get_by_role("menu").count()
            pagina.close()

    def setUp(self):
        super().setUp()
        self.falso = FacebookFalso()
        self.addCleanup(self.falso.fechar)
        self.robo = postar.Robo(self.casa, self.navegador, self.falso.base, self.avisos.append)
        espera = patch.object(tela, "ASSENTAR_MS", 20)
        espera.start()
        self.addCleanup(espera.stop)
        self.assertTrue(postar.enviar(self.robo, "a", self.selo()).startswith("SAIU:"))

    def remover(self):
        resultado = apagar.remover(self.robo, "a", self.selo())
        if self.falso.exclusoes:
            self.assertIn("não repetir", apagar.remover(self.robo, "a", self.selo()))
        else:
            self.assertTrue(resultado.startswith("NADA FEITO:"), resultado)
            self.assertFalse((self.casa / "exclusoes/a/confirmar").exists())
        return resultado

    def test_so_o_post_do_recibo_e_provas_na_mesma_sessao(self):
        self.falso.publicar({"texto": "Outro post", "publico": "Only me"})
        self.assertIn("APAGADO na mesma sessão. Sem login não provado", self.remover())
        self.assertEqual(self.falso.exclusoes, ["pfbid1"])
        self.assertEqual([p["id"] for p in self.falso.no_ar], ["pfbid2"])
        self.assertEqual(len(list((self.casa / "exclusoes/a").glob("*.png"))), 3)

    def test_post_errado_com_o_mesmo_texto(self):
        self.falso.falha = "post_errado"
        self.assertIn("link do post diferente", self.remover())
        self.assertFalse(self.falso.exclusoes)

    def test_texto_com_o_mesmo_comeco_nao_basta(self):
        self.falso.no_ar[0]["texto"] += " extra"
        self.assertIn("outro texto", self.remover())
        self.assertFalse(self.falso.exclusoes)

    def test_perfil_errado(self):
        self.falso.falha = "outra_conta"
        self.assertIn("NADA FEITO", self.remover())
        self.assertFalse(self.falso.exclusoes)
        self.assertTrue((self.casa / postar.PARADO).exists())

    def test_perfil_sem_lista_nao_prova_ausencia(self):
        self.falso.falha = "perfil_vazio"
        self.assertIn("lista do perfil não carregou", self.remover())
        self.assertEqual(self.falso.exclusoes, ["pfbid1"])

    def test_outro_autor_mesmo_nome(self):
        self.falso.falha = "autor_trocado"
        self.assertIn("outro autor", self.remover())
        self.assertFalse(self.falso.exclusoes)

    def test_sem_confirmacao_nao_clica(self):
        self.falso.falha = "sem_dialogo"
        self.assertIn("NADA FEITO", self.remover())
        self.assertFalse(self.falso.exclusoes)
        self.falso.falha = ""
        self.assertIn("APAGADO", self.remover())

    def test_menu_nao_escolhe_nem_com_lixeira(self):
        for falha, opcao, inicio in (("", "Delete post", "MENU:"), ("lixeira", "Mover para a lixeira", "NADA FEITO:")):
            self.falso.falha = falha
            with patch.object(postar, "Robo", return_value=self.robo):
                resultado = __main__.main(["menu"])
            self.assertTrue(resultado.startswith(inicio), resultado)
            self.assertEqual(resultado.splitlines()[1:], [opcao, "Edit post"])
            self.assertEqual(self.menus, 0)
            self.assertNotEqual(self.titulo, "selecionou")
            self.assertFalse(self.falso.exclusoes)
            self.assertEqual(len(self.falso.envios), 1)
        self.assertFalse((self.casa / "exclusoes").exists())
        self.assertIn("NADA FEITO", self.remover())
        self.assertNotEqual(self.titulo, "selecionou")

    def test_exclusao_sem_prova_do_link_nao_repete(self):
        self.falso.falha = "sem_prova"
        self.assertIn("NÃO SEI", self.remover())
        self.assertEqual(self.falso.exclusoes, ["pfbid1"])
        self.assertIn("NÃO SEI", self.avisos[-1])

    def test_link_indisponivel_mas_ainda_no_perfil(self):
        self.falso.falha = "ainda_no_perfil"
        self.assertIn("post ainda no perfil", self.remover())
        self.assertEqual(self.falso.exclusoes, ["pfbid1"])
