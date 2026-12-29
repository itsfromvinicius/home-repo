import importlib.util
import json
import shutil
import unittest
from datetime import timedelta
from unittest import mock

from scripts.coletor import refs_x_campos, refs_x_pagina, rotina_vps, vps_chrome
from scripts.coletor.test_leitor_vps import AGORA, Aba, Base, bruto, dia_comum

ERRO_NA_TELA = "Something went wrong. Try reloading. texto alheio"
NAVEGADOR = shutil.which("google-chrome") if importlib.util.find_spec("playwright") else None


class Quebrada(Aba):
    def __init__(self, *ruins, erro=None, telas=None):
        super().__init__(telas)
        self.ruins, self.erro = ruins, erro

    def evaluate(self, roteiro):
        if self.onde in self.ruins:
            if self.erro:
                raise self.erro("texto alheio")
            if roteiro == refs_x_pagina.PAGINA:
                return super().evaluate(roteiro) | {"fora": ERRO_NA_TELA}
        return super().evaluate(roteiro)


class Falhas(Base):
    def anotadas(self):
        return json.loads((self.persona / "robo-coleta/falhas.json").read_text(encoding="utf-8"))

    def parado(self):
        return (self.persona / "robo-coleta/PARADO").exists()

    def estado(self):
        return json.loads((self.persona / "robo-coleta/leitura-vps.json").read_text(encoding="utf-8"))

    def test_item_1_o_que_e_do_x_ou_da_conta_para_tudo_na_hora(self):
        casos = ({"fora": "Rate limit"}, {"captcha": True}, {"login": True}, {"conta": "/outra"}, {"caixa": True})
        for estado in casos:
            (self.persona / "robo-coleta/PARADO").unlink(missing_ok=True)
            (self.persona / "robo-coleta/leitura-vps.json").unlink(missing_ok=True)
            (self.persona / "robo-coleta/visitas.json").unlink(missing_ok=True)
            aba = Aba(estado=estado)
            self.assertEqual((self.ler(aba), aba.visitas, self.parado()), ("parou", ["notifications"], True), estado)
        self.assertEqual(len(self.avisos), len(casos))
        self.assertFalse((self.persona / "robo-coleta/falhas.json").exists())

    def test_item_1_depois_de_uma_falha_de_parte_o_captcha_ainda_para_tudo(self):
        class ComCaptcha(Quebrada):
            def evaluate(self, roteiro):
                visto = super().evaluate(roteiro)
                return visto | {"captcha": True} if self.onde == "home" and roteiro == refs_x_pagina.PAGINA else visto

        aba = ComCaptcha("i/bookmarks", erro=OSError)
        self.assertEqual((self.ler(aba), self.parado()), ("parou", True))
        self.assertEqual(aba.visitas, ["notifications", "i/bookmarks", "home"])
        self.assertEqual(len(self.avisos), 1)

    def test_item_2_tela_e_erro_anotam_a_parte_e_seguem_para_a_proxima(self):
        for erro, motivo in ((TimeoutError, "erro (TimeoutError)"), (None, "tela (Parar)")):
            (self.persona / "robo-coleta/leitura-vps.json").unlink(missing_ok=True)
            (self.persona / "robo-coleta/visitas.json").unlink(missing_ok=True)
            (self.persona / "referencias-x/perfis.json").unlink(missing_ok=True)
            telas = dia_comum() if erro else dia_comum() | {"i/bookmarks": []}
            aba = Quebrada(*(["i/bookmarks"] if erro else []), erro=erro, telas=telas)
            self.assertEqual((self.ler(aba), self.parado()), ("com falha", False))
            self.assertEqual(aba.visitas, ["notifications", "i/bookmarks", "home", "fromvinicius", "rui"])
            self.assertEqual(self.anotadas()["bookmarks"]["motivo"], motivo)
            self.assertEqual(sorted(self.anotadas()["bookmarks"]), ["dia", "motivo", "quando", "vezes"])
            self.assertNotIn("alheio", json.dumps(self.anotadas()))

    def test_item_3_um_erro_do_x_e_da_parte_e_dois_na_mesma_visita_param_tudo(self):
        aba = Quebrada("i/bookmarks")
        self.assertEqual((self.ler(aba), self.parado(), self.avisos), ("com falha", False, []))
        self.assertEqual(self.anotadas()["bookmarks"]["motivo"], "tela (QuebrouNoX)")
        (self.persona / "robo-coleta/leitura-vps.json").unlink()
        (self.persona / "robo-coleta/visitas.json").unlink()
        aba = Quebrada("i/bookmarks", "home")
        self.assertEqual((self.ler(aba), self.parado()), ("parou", True))
        self.assertEqual(aba.visitas, ["notifications", "i/bookmarks", "home"])
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("aviso ou limite", self.avisos[0])

    def test_item_6_a_visita_nao_fecha_com_parte_a_tentar_e_nao_rele(self):
        self.assertEqual(self.ler(Quebrada("i/bookmarks", erro=OSError)), "com falha")
        self.assertEqual((self.estado()["fim"], self.montar.call_count), (False, 0))
        aba = Aba()
        self.assertEqual((self.ler(aba), aba.visitas), ("ok", ["i/bookmarks"]))
        self.assertEqual((self.estado()["fim"], self.montar.call_count), (True, 1))

    def test_item_6_a_visita_fecha_quando_so_sobra_parte_descansando(self):
        resultados = [self.ler(Quebrada("i/bookmarks", erro=OSError)) for _ in range(3)]
        self.assertEqual(resultados, ["com falha", "com falha", "ok"])
        self.assertTrue(self.estado()["fim"])

    def test_item_7_a_falha_fecha_a_aba_e_solta_a_trava(self):
        self.ler(Quebrada("rui", erro=OSError))
        self.assertEqual((self.aberturas[-1], self.posse.arquivo, self.comandos[-1]), ("fechou", None, "freeze"))


class Limite(Base):
    def test_429_seguido_de_timeout_antes_da_conferencia_para_tudo(self):
        class Limitada(Aba):
            def on(self, _, ouvir):
                self.ouvir = ouvir

            def goto(self, endereco, **resto):
                super().goto(endereco, **resto)
                if self.onde == "i/bookmarks":
                    self.ouvir(mock.Mock(status=429, url="https://x.com/i/api"))
                    raise TimeoutError

        aba = Limitada()
        self.assertEqual(self.ler(aba), "parou")
        self.assertEqual(aba.visitas, ["notifications", "i/bookmarks"])
        self.assertIn("aviso ou limite", self.avisos[-1])


class NaRotina(Base):
    def setUp(self):
        super().setUp()
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA + timedelta(days=3))
        self.desligados = []

    def rodada(self, aba):
        antes = len(aba.visitas)
        resultado = rotina_vps.rodada(self.persona, self.mundo(aba), lambda _: self.desligados.append(1), lambda: 0.0)
        self.agora += timedelta(minutes=30)
        return resultado, aba.visitas[antes:]

    def test_item_4_volta_na_rodada_seguinte_ate_3_vezes_e_descansa_ate_amanha(self):
        visitas = [self.rodada(Quebrada("fromvinicius", erro=OSError))[1] for _ in range(4)]
        self.assertEqual(visitas, [["fromvinicius"]] * 3 + [["i/bookmarks"]])
        self.agora += timedelta(days=1)
        self.assertEqual(self.rodada(Aba()), ("ok", ["fromvinicius"]))
        self.assertEqual(self.desligados, [])

    def test_item_4_o_sininho_tambem_descansa(self):
        def sininho(aba):
            return rotina_vps.sininho(self.persona, self.mundo(aba), self.fail, lambda: 0.0)

        for _ in range(3):
            sininho(Quebrada("notifications", erro=OSError))
        aba = Aba()
        self.assertEqual((sininho(aba), aba.visitas), ("ok", []))

    def test_item_5_falha_isolada_cala_e_a_terceira_avisa_uma_vez(self):
        for vezes, avisos in ((1, 0), (2, 0), (3, 1), (4, 1)):
            self.rodada(Quebrada("fromvinicius", erro=OSError))
            self.assertEqual(len(self.avisos), avisos, vezes)
        self.assertIn("parte meus da leitura do X pela VPS falhou 3 vezes", self.avisos[0])
        self.assertNotIn("alheio", self.avisos[0])

    def test_item_5_todas_as_partes_falhando_avisam_um_so(self):
        with mock.patch.object(rotina_vps, "devidas", return_value=["bookmarks", "meus"]):
            for vezes in (1, 2, 3):
                self.rodada(Quebrada("i/bookmarks", "fromvinicius", erro=OSError))
                self.assertEqual(len(self.avisos), vezes)
        self.assertIn("todas as partes", self.avisos[-1])

    def test_item_5_terceira_falha_avisa_mesmo_se_a_rodada_adia_depois(self):
        teste = self

        class PostChegando(Quebrada):
            def evaluate(self, roteiro):
                if self.onde == "fromvinicius":
                    teste.reservar(teste.agora, "robo-pc.json")
                return super().evaluate(roteiro)

        with mock.patch.object(rotina_vps, "devidas", return_value=["bookmarks"]):
            for _ in range(2):
                self.rodada(Quebrada("i/bookmarks", erro=OSError))
        self.avisos.clear()
        self.reservar(AGORA + timedelta(days=3), "robo-pc.json")
        with mock.patch.object(rotina_vps, "devidas", return_value=["bookmarks", "meus"]):
            self.assertEqual(self.rodada(PostChegando("i/bookmarks", erro=OSError))[0], "adiado")
        self.assertEqual(len(self.avisos), 1)
        self.assertIn("parte bookmarks", self.avisos[0])


class Interrompida(Base):
    def numeros(self):
        return [r["id"].rsplit(":", 1)[1] for r in self.jsonl("bruto/x-robo.jsonl") if r["secao"] == "bookmarks"]

    def test_item_8_o_lido_fica_e_a_retomada_completa_sem_duplicar(self):
        teste, todos = self, [bruto(200000 + n, "caio") for n in range(12)]

        class Rolando(Aba):
            def __init__(self, para_em=0):
                super().__init__()
                self.rolagens, self.para_em = 0, para_em

            def wheel(self, *_):
                self.rolagens += 1

            def goto(self, endereco, **resto):
                super().goto(endereco, **resto)
                self.rolagens = 0

            def evaluate(self, roteiro):
                if self.onde != "i/bookmarks" or roteiro != refs_x_pagina.ARTIGOS:
                    return super().evaluate(roteiro)
                if self.rolagens + 1 == self.para_em:
                    teste.reservar(AGORA + timedelta(minutes=5), "robo-pc.json")
                return todos[self.rolagens * 3 : self.rolagens * 3 + 3]

        for para_em, gravados in ((2, 6), (3, 9)):
            self.reservar(AGORA + timedelta(hours=4), "robo-pc.json")
            self.assertEqual(self.ler(Rolando(para_em)), "adiado")
            self.assertEqual(self.numeros(), [str(200000 + n) for n in range(gravados)])
            self.assertNotIn(
                "bookmarks",
                json.loads((self.persona / "robo-coleta/leitura-vps.json").read_text(encoding="utf-8"))["feitas"],
            )
        self.reservar(AGORA + timedelta(hours=4), "robo-pc.json")
        parciais = self.persona / "robo-coleta/parciais.json"
        antes = json.loads(parciais.read_text(encoding="utf-8"))
        parciais.write_text(json.dumps(antes | {"outra": ["1"]}), encoding="utf-8")
        self.assertEqual(self.ler(Rolando()), "ok")
        self.assertEqual(self.numeros(), [str(200000 + n) for n in range(12)])
        self.assertEqual(json.loads(parciais.read_text(encoding="utf-8")), {"bookmarks": [], "outra": ["1"]})


def celula(*posts):
    artigos = "".join(
        f'<div><article role="none"><a href="/{autor}/status/{numero}">1h</a>{dentro}</article></div>'
        for autor, numero, dentro in posts
    )
    return f"<li>{artigos}</li>"


class Continuacao(unittest.TestCase):
    def test_item_9_a_continuacao_da_propria_thread_aponta_a_primeira(self):
        item = refs_x_campos.post(bruto(100002, continua="/ana/status/100001"), "ana", "")
        self.assertEqual(
            (item["thread"], item["formato"]),
            ({"parte": None, "primeira": "https://x.com/ana/status/100001"}, "thread"),
        )
        self.assertIsNone(refs_x_campos.post(bruto(100002, continua=""), "ana", "")["thread"])

    @unittest.skipUnless(NAVEGADOR, "sem Chrome ou Playwright")
    def test_item_9_a_pagina_marca_so_a_continuacao_do_mesmo_autor(self):
        from playwright.sync_api import sync_playwright

        citado = '<div role="link"><article><a href="/ana/status/100009">2h</a></article></div>'
        html = (
            celula(("ana", 100001, ""), ("Ana", 100002, citado))
            + celula(("bia", 100003, ""), ("ana", 100004, ""))
            + celula(("ana", 100005, ""))
        )
        with sync_playwright() as motor:
            navegador = motor.chromium.launch(executable_path=NAVEGADOR)
            aba = navegador.new_page()
            aba.set_content(f"<main><ul>{html}</ul></main>")
            achados = aba.evaluate(refs_x_pagina.ARTIGOS)
            navegador.close()
        self.assertEqual([a["continua"] for a in achados], ["", "/ana/status/100001", "", "", ""])


class Impedimento(unittest.TestCase):
    def test_item_3_o_aviso_de_erro_do_x_deixou_de_ser_alerta(self):
        self.assertIsNone(vps_chrome.ALERTA.search("algo deu errado"))


if __name__ == "__main__":
    unittest.main()
