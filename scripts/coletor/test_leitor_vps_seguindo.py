import importlib.util
import shutil
import time
import unittest

from scripts.coletor import leitor_vps, robo_x_assuntos, rotina_vps, vps_chrome
from scripts.coletor.test_leitor_vps import (
    AGORA,
    Aba,
    Base,
    bruto,
    dia_comum,
)

MONTAR_DE_VERDADE = robo_x_assuntos.montar
NAVEGADOR = shutil.which("google-chrome") if importlib.util.find_spec("playwright") else None
FALSA = """<nav aria-label="Primary"><a aria-label="Profile" href="/fromvinicius">Profile</a></nav>
<main><div role="tablist"><button role="tab">Following</button></div><div id="fio"></div></main>
<script>
let n = 0, cliques = 0;
const artigo = i => `<article style="display:block;height:300px"><a href="/ana/status/${100000 + i}">1h</a></article>`;
const mais = q => { for (; q > 0 && n < 60; q--) document.getElementById('fio').insertAdjacentHTML('beforeend', artigo(n++)); };
mais(6);
document.querySelector('[role=tab]').onclick = () => {
  if (++cliques === 2) document.body.insertAdjacentHTML('beforeend', '<div role="menu"><div role="menuitem">Popular</div><div role="menuitem">Latest</div></div>');
};
addEventListener('wheel', e => { if (document.querySelector('[role=menu]')) e.preventDefault(); }, {passive: false});
addEventListener('scroll', () => mais(6));
addEventListener('keydown', e => { if (e.key === 'Escape' && !window.teimoso) document.querySelector('[role=menu]')?.remove(); });
</script>"""


class Parada(Aba):
    def __init__(self, fundo, quantos):
        super().__init__(dia_comum() | {"home": [bruto(300000 + n, "duda") for n in range(quantos)]})
        self.fundo = fundo

    def evaluate(self, roteiro):
        if roteiro == vps_chrome.POSICAO:
            return [0, self.fundo if self.onde == "home" else 0]
        return super().evaluate(roteiro)


class Rolagem(Base):
    def secao(self):
        return [r for r in self.jsonl("bruto/x-robo.jsonl") if r["secao"] == "seguindo"]

    def test_item_10_rolagem_presa_vira_falha_de_tela_e_guarda_o_lido(self):
        self.assertEqual(self.ler(Parada(5000, 6)), "com falha")
        anotada = leitor_vps._ler_json(self.persona / "robo-coleta/falhas.json")["seguindo"]
        self.assertEqual((anotada["motivo"], len(self.secao())), ("tela (Parar)", 6))

    def test_item_10_fim_da_pagina_com_pouco_nao_e_falha_e_sai_como_pouco(self):
        self.assertEqual(self.ler(Parada(0, 6)), "ok")
        self.assertIn("seguindo 6 (pouco),", self.avisos[-1])

    def test_item_10_na_rotina_a_medida_diz_pouco(self):
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA.replace(day=30))
        for _ in range(3):
            rotina_vps.rodada(self.persona, self.mundo(Parada(0, 9)), self.fail, lambda: 0.0)
        medidas = [m for m in self.jsonl("robo-coleta/medidas.jsonl") if m["parte"] == "seguindo"]
        self.assertEqual([m["resultado"] for m in medidas], ["pouco"])

    @unittest.skipUnless(NAVEGADOR, "sem Chrome ou Playwright")
    def test_item_10_o_menu_aberto_e_fechado_e_o_seguindo_chega_a_40(self):
        ficha = self.na_pagina_falsa(FALSA)
        self.assertEqual((ficha["posts"], len(self.secao())), (40, 40))
        self.assertEqual(ficha["menu"], ["Popular", "Latest"])

    @unittest.skipUnless(NAVEGADOR, "sem Chrome ou Playwright")
    def test_item_10_menu_que_nao_fecha_e_falha_de_tela(self):
        with self.assertRaisesRegex(vps_chrome.Parar, "tela"):
            self.na_pagina_falsa(FALSA.replace("let n", "window.teimoso = true; let n"))

    def na_pagina_falsa(self, html):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as motor:
            navegador = motor.chromium.launch(executable_path=NAVEGADOR)
            aba = navegador.new_page()
            aba.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html; charset=utf-8"))
            try:
                mundo = self.mundo(aba)._replace(dormir=lambda _: time.sleep(0.2))
                return leitor_vps.ler_passo("seguindo", self.persona, mundo)
            finally:
                navegador.close()


class SemModelo(Base):
    def test_item_11_texto_de_terceiro_nao_vai_ao_modelo(self):
        self.ler(Aba())
        self.assertGreater(MONTAR_DE_VERDADE(self.persona, AGORA), 0)
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA.replace(day=30))
        self.assertEqual(rotina_vps.rodada(self.persona, self.mundo(Aba()), self.fail, lambda: 0.0), "ok")
        self.assertEqual(self.modelo.call_count, 0)
        self.assertTrue((self.persona / "robo-coleta/candidatos.json").exists())


if __name__ == "__main__":
    unittest.main()
