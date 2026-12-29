import itertools
import json
import tempfile
import unittest
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts.coletor import (
    leitor_vps,
    refs_x_pagina,
    vps_chrome,
    vps_trava,
)

AGORA = datetime(2026, 12, 27, 9, 30, tzinfo=UTC)
MONTAR = "scripts.coletor.robo_x_assuntos.montar"
AVISO = "New post notifications for Ana and 2 others"


def bruto(numero, autor="ana", **troca):
    base = {
        "link": f"/{autor}/status/{numero}",
        "data": "2026-12-26T10:00:00.000Z",
        "texto": "um post",
        "cortado": False,
        "contexto": "",
    }
    base |= {
        "resposta": False,
        "fio": False,
        "artigo": None,
        "metricas": "",
        "alts": [],
        "video": False,
        "duracao": "",
        "anuncio": False,
    }
    return base | {"cartao": False, "enquete": False, "citado": None} | troca


def pagina(**troca):
    base = {
        "fora": "Home Explore",
        "conta": "/fromvinicius",
        "login": False,
        "captcha": False,
        "caixa": False,
        "vazio": "",
    }
    return base | {"seguidores": "12.3K Followers", "destaques": False} | troca


class Alvo:
    def __init__(self, aba, nome, quantos=1):
        self.aba, self.nome, self.quantos = aba, nome, quantos

    def count(self):
        return self.quantos

    @property
    def first(self):
        return self

    def filter(self, **_):
        return Alvo(self.aba, "aviso", int(self.aba.tem_aviso))

    def get_by_text(self, _):
        return self

    def inner_text(self):
        return self.aba.texto_do_aviso

    def click(self, **_):
        self.aba.cliques.append(self.nome)
        if self.nome == "aviso":
            self.aba.onde = "marcados"

    def screenshot(self, **_):
        return b"jpg"


class Aba:
    def __init__(self, telas=None, estado=None, tem_aviso=True):
        self.telas = telas if telas is not None else dia_comum()
        self.estado, self.tem_aviso = estado or {}, tem_aviso
        self.texto_do_aviso = AVISO
        self.url, self.onde, self.visitas, self.cliques, self.ouvintes, self.mouse = "", "", [], [], [], self

    def on(self, _, ouvinte):
        self.ouvintes.append(ouvinte)

    def goto(self, endereco, **_):
        self.url, self.onde = endereco, endereco.removeprefix("https://x.com/")
        self.visitas.append(self.onde)

    def wait_for_selector(self, *_, **__):
        pass

    def wheel(self, *_):
        pass

    def evaluate(self, roteiro):
        if roteiro == refs_x_pagina.PAGINA:
            return pagina(**self.estado)
        if roteiro == vps_chrome.POSICAO:
            return [0, 0]
        return self.telas.get(self.onde, [])

    def locator(self, seletor):
        return Alvo(self, seletor)

    def get_by_role(self, _, name):
        return Alvo(self, name.pattern)


def dia_comum():
    return {
        "marcados": [bruto(100001), bruto(100002, "bia"), bruto(100003, "fromvinicius"), bruto(100004, anuncio=True)],
        "i/bookmarks": [bruto(200000 + n, "caio") for n in range(30)],
        "home": [bruto(300000 + n, "duda") for n in range(50)],
        "fromvinicius": [
            bruto(400001, "fromvinicius", metricas="3 replies, 900 views"),
            bruto(400002, "eva", contexto="x reposted"),
        ],
        "rui": [bruto(500000 + n, "rui") for n in range(25)],
    }


class Base(unittest.TestCase):
    def setUp(self):
        raiz = tempfile.TemporaryDirectory()
        self.addCleanup(raiz.cleanup)
        self.persona = Path(raiz.name)
        (self.persona / "fuso.txt").write_text("America/Fortaleza\n", encoding="utf-8")
        lista = self.persona / "posts/referencias-imagem/perfis-x.md"
        lista.parent.mkdir(parents=True)
        lista.write_text("- https://x.com/rui (nota)\n", encoding="utf-8")
        self.reservar(AGORA + timedelta(hours=4))
        self.avisos, self.aberturas, self.memoria, self.agora, self.enderecos = [], [], 8000, AGORA, []
        self.comandos = []
        modelo = mock.patch("scripts.aprender.modelo.perguntar", return_value="{}")
        self.modelo = modelo.start()
        self.addCleanup(modelo.stop)
        montar = mock.patch(MONTAR, return_value=2)
        self.montar = montar.start()
        self.addCleanup(montar.stop)

    def reservar(self, quando, arquivo="fila.json"):
        dados = (
            {"posts": [{"quando": quando.isoformat()}]}
            if arquivo == "fila.json"
            else {"agente": {"quando": quando.isoformat()}}
        )
        (self.persona / "posts" / arquivo).write_text(json.dumps(dados), encoding="utf-8")

    def mundo(self, aba):
        @contextmanager
        def navegador(endereco, posse):
            self.posse = posse
            self.enderecos.append(endereco)
            self.aberturas.append("abriu")
            try:
                yield aba
            finally:
                self.aberturas.append("fechou")

        return vps_chrome.Mundo(
            self.avisos.append,
            lambda _: None,
            lambda: self.agora,
            lambda: self.memoria,
            self.persona / "tranca",
            navegador,
            self.servico,
        )

    def servico(self, comando, *_):
        self.comandos.append(comando)
        if comando == "show":
            return "frozen"
        with vps_chrome._chrome_livre(self.persona / "tranca") as livre:
            self.assertFalse(livre, comando)
        return ""

    def ler(self, aba):
        return leitor_vps.ler(self.persona, self.mundo(aba))

    def jsonl(self, caminho):
        arquivo = self.persona / caminho
        return (
            [json.loads(linha) for linha in arquivo.read_text(encoding="utf-8").splitlines()]
            if arquivo.exists()
            else []
        )


class Visita(Base):
    def test_o_dia_inteiro_sininho_primeiro_e_cada_parte_solta_o_chrome(self):
        aba = Aba()
        self.assertEqual(self.ler(aba), "ok")
        self.assertEqual(aba.visitas, ["notifications", "i/bookmarks", "home", "fromvinicius", "rui"])
        self.assertEqual(self.aberturas, ["abriu", "fechou"] * 5)
        secoes = [r["secao"] for r in self.jsonl("bruto/x-robo.jsonl")]
        self.assertEqual(
            {s: secoes.count(s) for s in leitor_vps.TETOS}, {"marcados": 2, "bookmarks": 20, "seguindo": 40}
        )
        meus = self.jsonl("robo-coleta/meus-posts.jsonl")
        self.assertEqual(
            [(r["numeros"]["respostas"], r["numeros"]["visualizacoes"], r["seguidores"]) for r in meus],
            [(3, 900, 12300)],
        )
        self.assertEqual(len(self.jsonl("referencias-x/posts.jsonl")), 20)
        self.assertIn("marcados 2, bookmarks 20, seguindo 40, meus 1; perfis 1 (20 posts); ganchos 2", self.avisos[-1])

    def test_so_clica_no_aviso_do_sininho_e_na_aba_seguindo(self):
        aba = Aba()
        self.ler(aba)
        self.assertEqual(
            aba.cliques, ["aviso", r"^(Following|Seguindo)$", r"^(Following|Seguindo)$", r"^(Recent|Recentes)$"]
        )

    def test_uma_visita_por_dia_e_o_pc_nao_repete(self):
        self.ler(Aba())
        aba = Aba()
        self.assertEqual((self.ler(aba), aba.visitas), ("já houve visita hoje", []))

    def test_visita_do_pc_no_dia_impede_a_da_vps(self):
        (self.persona / "robo-coleta").mkdir()
        (self.persona / "robo-coleta/visitas.json").write_text(
            '[{"dia": "2026-12-27", "resultado": "ok"}]', encoding="utf-8"
        )
        aba = Aba()
        self.assertEqual((self.ler(aba), aba.visitas), ("já houve visita hoje", []))

    def test_bookmarks_param_no_primeiro_conhecido(self):
        self.ler(Aba())
        telas = dia_comum()
        telas["i/bookmarks"] = [bruto(200900, "caio"), bruto(200000, "caio"), bruto(200901, "caio")]
        self.agora = AGORA + timedelta(days=1)
        self.reservar(self.agora + timedelta(hours=4))
        self.ler(Aba(telas))
        novos = [r["id"] for r in self.jsonl("bruto/x-robo.jsonl") if r["secao"] == "bookmarks"][20:]
        self.assertEqual(novos, ["x-robo:bookmarks:200900"])

    def test_sem_aviso_de_post_novo_segue_sem_erro(self):
        aba = Aba(tem_aviso=False)
        self.assertEqual(self.ler(aba), "ok")
        self.assertIn("marcados 0,", self.avisos[-1])


class Travas(Base):
    def test_cada_sinal_para_tudo_e_nao_volta(self):
        casos = (
            {"fora": "Rate limit exceeded"},
            {"captcha": True},
            {"login": True},
            {"conta": "/outra"},
            {"conta": ""},
            {"caixa": True},
        )
        for estado in casos:
            (self.persona / "robo-coleta/PARADO").unlink(missing_ok=True)
            (self.persona / "robo-coleta/leitura-vps.json").unlink(missing_ok=True)
            (self.persona / "robo-coleta/visitas.json").unlink(missing_ok=True)
            aba = Aba(estado=estado)
            self.assertEqual((self.ler(aba), aba.visitas, aba.cliques), ("parou", ["notifications"], []), estado)
            aba.visitas.clear()
            self.assertEqual((self.ler(aba), aba.visitas), ("parado até alguém olhar", []))
        self.assertEqual((len(self.avisos), self.jsonl("bruto/x-robo.jsonl")), (len(casos), []))
        self.assertFalse((self.persona / "posts/PARADO-site").exists())

    def test_429_para_e_tela_sem_nada_vira_falha(self):
        class Limitada(Aba):
            def goto(self, endereco, **resto):
                super().goto(endereco, **resto)
                for ouvinte in self.ouvintes:
                    ouvinte(type("R", (), {"status": 429, "url": "https://x.com/i/api"})())

        self.assertEqual(self.ler(Limitada()), "parou")
        (self.persona / "robo-coleta/PARADO").unlink()
        self.agora = AGORA + timedelta(days=1)
        self.reservar(self.agora + timedelta(hours=4))
        self.assertEqual(self.ler(Aba({})), "com falha")

    def test_chrome_ocupado_pouca_memoria_e_post_marcado_adiam_sem_abrir(self):
        with vps_chrome._chrome_livre(self.persona / "tranca") as livre:
            self.assertTrue(livre)
            self.assertEqual(self.ler(Aba()), "adiado")
        self.memoria = 1535
        self.assertEqual(self.ler(Aba()), "adiado")
        self.memoria = 1536
        for arquivo in ("fila.json", "robo-pc.json"):
            self.reservar(AGORA + timedelta(hours=4))
            self.reservar(AGORA + timedelta(minutes=9), arquivo)
            self.assertEqual(self.ler(Aba()), "adiado", arquivo)
        self.assertEqual((self.aberturas, (self.persona / "robo-coleta/PARADO").exists()), ([], False))

    def test_post_que_chega_no_meio_solta_o_chrome_e_a_retomada_nao_repete(self):
        teste = self

        class NaHora(Aba):
            def evaluate(self, roteiro):
                if self.onde == "i/bookmarks":
                    teste.reservar(AGORA + timedelta(minutes=5), "robo-pc.json")
                return super().evaluate(roteiro)

        self.assertEqual((self.ler(NaHora()), self.aberturas[-1]), ("adiado", "fechou"))
        self.reservar(AGORA + timedelta(hours=4), "robo-pc.json")
        aba = Aba()
        self.assertEqual((self.ler(aba), aba.visitas[0]), ("ok", "i/bookmarks"))


def contexto_falso(paginas=()):
    contexto = mock.Mock(pages=list(paginas))
    contexto.new_cdp_session.return_value.send.return_value = {"targetInfo": {"targetId": "minha"}}
    return contexto


class Trava(Base):
    def test_solta_no_meio_da_leitura_e_so_mexe_no_congelamento_com_a_trava(self):
        with mock.patch.object(vps_trava.time, "monotonic", side_effect=itertools.count(0, 100)):
            self.assertEqual(self.ler(Aba()), "ok")
        self.assertGreater(self.comandos.count("thaw"), 10)
        self.assertEqual(self.comandos.count("thaw"), self.comandos.count("freeze"))
        self.assertEqual(self.comandos[-1], "freeze")

    def test_quem_posta_entra_no_intervalo_e_erro_congela_de_novo(self):
        entrou = []

        def intervalo(_):
            with vps_chrome._chrome_livre(self.persona / "tranca") as livre:
                entrou.append(livre)

        posse = vps_trava.Posse(self.persona / "tranca", intervalo, self.servico)
        self.assertTrue(posse.pegar())
        self.assertTrue(posse.respirar(0))
        self.assertEqual((entrou, self.comandos), ([True], ["show", "thaw", "freeze", "show", "thaw"]))
        posse.largar()
        self.assertEqual(self.ler(Aba({})), "com falha")
        self.assertEqual((self.comandos[-1], self.posse.arquivo), ("freeze", None))

    def test_ocupado_nao_toca_no_chrome_e_desiste_sem_fechar_aba(self):
        contexto = contexto_falso()
        posse = vps_trava.Posse(self.persona / "tranca", lambda _: None, self.servico)
        self.assertTrue(posse.pegar())
        with vps_chrome._aba(contexto, "", posse):
            posse.largar()
            self.comandos.clear()
            with vps_chrome._chrome_livre(self.persona / "tranca"):
                self.assertFalse(posse.respirar(0))
        self.assertEqual(self.comandos, [])
        contexto.new_page.return_value.close.assert_not_called()
        sobra = self.persona / "aba-do-leitor"
        self.assertEqual(sobra.read_text(encoding="ascii"), "minha")
        inteiro = contexto.browser.new_browser_cdp_session.return_value
        inteiro.send.return_value = {"targetInfos": [{"targetId": "alheia"}, {"targetId": "minha"}]}
        vps_chrome._fechar_sobra(contexto, posse)
        fechadas = [c.args[1] for c in inteiro.send.call_args_list if c.args[0] == "Target.closeTarget"]
        self.assertEqual((fechadas, sobra.exists()), ([{"targetId": "minha"}], False))
        inteiro.send.reset_mock()
        vps_chrome._fechar_sobra(contexto, posse)
        inteiro.send.assert_not_called()

    def test_aba_fechada_direito_nao_deixa_marca(self):
        posse = vps_trava.Posse(self.persona / "tranca", lambda _: None, self.servico)
        self.assertTrue(posse.pegar())
        contexto = contexto_falso()
        with vps_chrome._aba(contexto, "", posse):
            self.assertTrue((self.persona / "aba-do-leitor").exists())
        posse.largar()
        contexto.new_page.return_value.close.assert_called_once()
        self.assertFalse((self.persona / "aba-do-leitor").exists())

    def test_aviso_do_robo_da_vps_impede_a_leitura(self):
        (self.persona / "posts/PARADO-vps").touch()
        self.assertEqual((self.ler(Aba()), self.aberturas, self.comandos), ("adiado", [], []))


class Porta(unittest.TestCase):
    def entrar(self, estado, aberta):
        porta = mock.patch.object(vps_chrome, "porta_aberta", return_value=aberta)
        with mock.patch.object(vps_chrome, "login_sh", return_value=estado) as login, porta:
            vps_chrome._conferir_porta()
        return [chamada.args[0] for chamada in login.call_args_list]

    def test_sem_login_para_e_com_a_pagina_ligada_adia_sem_abrir(self):
        with self.assertRaises(vps_chrome.Adiar):
            self.entrar("logado no X: sim\npágina: active", False)
        with self.assertRaises(vps_chrome.Parar):
            self.entrar("logado no X: não\npágina: inactive", False)

    def test_porta_muda_adia_e_nunca_reinicia_o_chrome(self):
        estado = "logado no X: sim\npágina: inactive"
        self.assertEqual(self.entrar(estado, True), ["estado"])
        with (
            mock.patch.object(vps_chrome, "porta_aberta", return_value=False),
            mock.patch.object(vps_chrome, "login_sh", return_value=estado) as login,
        ):
            self.assertRaises(vps_chrome.Adiar, vps_chrome._conferir_porta)
        login.assert_called_once_with("estado")

    def test_usa_a_aba_fixa_sem_fechar_e_devolve_ao_lugar(self):
        fixa = mock.Mock(url="https://x.com/notifications")
        contexto = contexto_falso([fixa])
        with vps_chrome._aba(contexto, "notifications", mock.Mock()) as aba:
            self.assertIs(aba, fixa)
            fixa.url = "https://x.com/i/timeline"
        fixa.goto.assert_called_once_with("https://x.com/notifications", wait_until="domcontentloaded")
        with vps_chrome._aba(contexto, "", mock.Mock()) as outra:
            self.assertIs(outra, contexto.new_page.return_value)
        outra.close.assert_called_once()
        fixa.close.assert_not_called()
        salvos = mock.Mock(url="https://x.com/i/history")
        with vps_chrome._aba(mock.Mock(pages=[salvos]), "i/bookmarks", mock.Mock()) as aba:
            self.assertIs(aba, salvos)
        salvos.goto.assert_not_called()
        salvos.close.assert_not_called()

    def test_tela_history_so_vale_com_a_aba_bookmarks_escolhida(self):
        for aba, ok in (("Bookmarks", True), ("Likes", False)):
            sessao = mock.Mock(aba=mock.Mock(url="https://x.com/i/history"))
            sessao.abrir.return_value = {"aba": aba}
            with mock.patch.object(leitor_vps, "_guardar_secao", return_value=(1, True)) as guardar:
                if ok:
                    leitor_vps.ler_bookmarks(sessao)
                else:
                    self.assertRaises(vps_chrome.Parar, leitor_vps.ler_bookmarks, sessao)
                    guardar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
