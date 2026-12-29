import os
import sys
import unittest
from contextlib import contextmanager
from types import ModuleType, SimpleNamespace
from unittest import mock

from scripts.coletor import rotina_vps, vps_chrome
from scripts.coletor.test_leitor_vps import Aba, Base


class Carga(Base):
    def test_carga_alta_nao_adia(self):
        with mock.patch.object(os, "getloadavg", return_value=(21.0, 21.0, 21.0)):
            self.assertEqual(vps_chrome.impedimento(self.persona, self.mundo(Aba())), "")

    def test_o_tempo_do_navegador_vai_para_a_medida(self):
        aba = Aba()
        mundo = self.mundo(aba)

        @contextmanager
        def navegador(endereco, posse):
            posse.navegador_ms = 640
            yield aba

        rotina_vps.sininho(self.persona, mundo._replace(navegador=navegador), self.fail, lambda: 0.0)
        [medida] = [m for m in self.jsonl("robo-coleta/medidas.jsonl") if m["parte"] == "marcados"]
        self.assertEqual(medida["navegador_ms"], 640)


class Local:
    def __init__(self, falha=None):
        self.falha, self.feito = falha, []

    def set_content(self, html, **_):
        self.feito.append("abriu")

    def click(self, *_, **__):
        if self.falha:
            raise self.falha
        self.feito.append("clicou")

    def wait_for_selector(self, *_, **__):
        self.feito.append("respondeu")

    def close(self):
        self.feito.append("fechou")


class Navegador(unittest.TestCase):
    def abrir(self, demora=0, falha=None):
        erro = type("Error", (Exception,), {})
        self.local = Local(erro() if falha else None)
        contexto = SimpleNamespace(new_page=lambda: self.local)
        motor = SimpleNamespace(
            chromium=SimpleNamespace(connect_over_cdp=lambda *_, **__: SimpleNamespace(contexts=[contexto]))
        )

        @contextmanager
        def playwright():
            yield motor

        modulo = ModuleType("playwright.sync_api")
        modulo.Error, modulo.sync_playwright = erro, playwright

        @contextmanager
        def aba(*_):
            yield "aba do X"

        medir = vps_chrome.demora_do_navegador
        relogio = iter([0, demora / 1000])
        with (
            mock.patch.dict(sys.modules, {"playwright": ModuleType("playwright"), "playwright.sync_api": modulo}),
            mock.patch.multiple(vps_chrome, _conferir_porta=lambda: None, _fechar_sobra=lambda *_: None, _aba=aba),
            mock.patch.object(vps_chrome, "demora_do_navegador", lambda c: medir(c, lambda: next(relogio))),
        ):
            posse = SimpleNamespace()
            with vps_chrome.chrome("notifications", posse) as aberta:
                return aberta, posse.navegador_ms

    def test_no_limite_segue_para_o_x(self):
        self.assertEqual(self.abrir(demora=5000), ("aba do X", 5000))
        self.assertEqual(self.local.feito, ["abriu", "clicou", "respondeu", "fechou"])

    def test_acima_do_limite_adia(self):
        with self.assertRaisesRegex(vps_chrome.Adiar, "lento: 5001 ms"):
            self.abrir(demora=5001)

    def test_clique_sem_resposta_adia_e_fecha_a_aba(self):
        with self.assertRaisesRegex(vps_chrome.Adiar, "não respondeu a tempo"):
            self.abrir(falha=True)
        self.assertEqual(self.local.feito[-1], "fechou")


if __name__ == "__main__":
    unittest.main()
