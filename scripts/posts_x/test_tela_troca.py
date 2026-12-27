import hashlib
import json
import os
from unittest import mock

from scripts.posts_x import dono, fila, outras, responder, sem_alvo
from scripts.posts_x.test_tela_pagina import Tela

PENDENTES = [
    {
        "pedido": f"exemplo-{n}",
        "tipo": "quote" if n == 5 else "reply",
        "versao": 1,
        "texto": f"Exemplo inventado {n}. " + "Uma caixa azul muda de cor. " * 6 + f"\nFim do exemplo {n}.",
        "truncado": n == 4,
        "estado": "pendente",
        "revisado": True,
    }
    for n in range(1, 6)
]
FIO = {
    "partes": [{"blocos": [f"Invented part {n}.", f"End {n}."], "pt": [f"Parte {n}.", f"Fim {n}."]} for n in range(5)]
}
SEM_ESTOURO = "document.documentElement.scrollWidth - innerWidth"


class Troca:
    def setUp(self):
        super().setUp()
        arquivo = self.pasta.parent / responder.PASTA / sem_alvo.ARQUIVO
        arquivo.parent.mkdir(exist_ok=True)
        arquivo.write_text(json.dumps({"pendentes": PENDENTES}), encoding="utf-8")
        fio = self.pasta / "exemplos/r1/formatos37/fio.json"
        fio.parent.mkdir(parents=True)
        fio.write_text(json.dumps(FIO), encoding="utf-8")
        selo = hashlib.sha256(fio.read_bytes()).hexdigest()
        licenca = {"arquivo": fio.relative_to(self.pasta).as_posix(), "sha256": selo, "finalidade": "avaliar"}
        (self.pasta / outras.AUTORIZACAO).write_text(json.dumps(licenca), encoding="utf-8")
        self.servidor.real, self.servidor.recados = True, None
        self.eh_dono = True
        for troca in (
            mock.patch.object(fila, "PASTA", self.servidor.pasta.resolve()),
            mock.patch.object(dono, "e_o_dono", lambda _pedido: self.eh_dono),
            mock.patch.dict(os.environ, {outras.DIGESTO: selo}),
        ):
            troca.start()
            self.addCleanup(troca.stop)
        self.servidor.pasta = self.servidor.pasta.resolve()
        self.envios, self.erros = [], []
        self.pagina.on("request", lambda p: p.method != "GET" and self.envios.append(p.url.rsplit("/", 1)[-1]))
        self.pagina.on("pageerror", lambda erro: self.erros.append(str(erro)))

    def acionar(self, seletor):
        if self.APARELHO.get("has_touch"):
            self.pagina.tap(seletor)
        else:
            self.pagina.click(seletor)

    def ir_ao_responder(self):
        self.acionar('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("#sem-alvo")

    def conferir_pendentes(self):
        textos = self.pagina.locator("#sem-alvo .texto")
        self.assertEqual(textos.all_inner_texts(), [p["texto"] for p in PENDENTES])
        for n in range(5):
            textos.nth(n).scroll_into_view_if_needed()
            self.assertTrue(textos.nth(n).is_visible())
            self.assertTrue(textos.nth(n).evaluate("e => e.scrollHeight <= e.clientHeight + 1"))
        self.assertEqual(self.pagina.locator("#sem-alvo :text('Captura incompleta')").count(), 1)
        self.assertEqual(self.pagina.locator("#sem-alvo :is(button, a, input, textarea, select)").count(), 0)
        self.assertEqual(self.pagina.evaluate(SEM_ESTOURO), 0)

    def test_responder_mostra_cinco_pendentes_sem_acoes_e_reabre(self):
        self.abrir()
        for volta in (1, 2):
            self.ir_ao_responder()
            self.conferir_pendentes()
            self.foto(f"troca-responder-{volta}")
            self.acionar('.abas a[href="./"]')
            self.pagina.wait_for_selector(".mesa, .acabou")
        self.assertEqual((self.envios, self.erros, self.x.no_ar), ([], [], []))

    def test_outras_ideias_abre_o_fio_e_descarta_ao_fechar(self):
        self.abrir()
        for volta in (1, 2):
            self.acionar("#outras")
            self.pagina.wait_for_selector("#ideias article")
            artigos = self.pagina.locator("#ideias article")
            self.assertEqual(artigos.count(), 5)
            for n, parte in enumerate(FIO["partes"]):
                artigos.nth(n).scroll_into_view_if_needed()
                texto = artigos.nth(n).inner_text()
                for trecho in parte["blocos"] + parte["pt"]:
                    self.assertIn(trecho, texto)
            self.assertEqual(self.pagina.locator("#ideias button").count(), 1)
            self.assertEqual(self.pagina.evaluate(SEM_ESTOURO), 0)
            self.assertTrue(
                self.pagina.evaluate("(m => m.scrollWidth <= m.clientWidth)(document.querySelector('#ideias'))")
            )
            self.foto(f"troca-fio-{volta}")
            self.acionar("#ideias header button")
            self.pagina.wait_for_selector("#ideias", state="hidden")
            self.assertEqual(artigos.count(), 0)
        self.assertEqual((self.envios, self.erros, self.x.no_ar), (["ideias", "ideias"], [], []))

    def test_quem_nao_e_o_dono_nao_recebe_pendentes_nem_fio(self):
        self.eh_dono = False
        self.abrir()
        self.acionar("#outras")
        self.ve("#ideias div", "Não há fio disponível")
        self.assertEqual(self.pagina.locator("#ideias article").count(), 0)
        self.foto("troca-negado")
        self.acionar("#ideias header button")
        self.acionar('.abas a[href="responder.html"]')
        self.pagina.wait_for_selector("#app > *")
        self.assertEqual(self.pagina.locator("#sem-alvo").count(), 0)
        self.assertNotIn("Exemplo inventado", self.pagina.inner_text("body"))
        self.assertEqual((self.envios, self.erros, self.x.no_ar), (["ideias"], [], []))


class TrocaNoCelular(Troca, Tela):
    pass


class TrocaNoPC(Troca, Tela):
    APARELHO = {"viewport": {"width": 1440, "height": 844}}
