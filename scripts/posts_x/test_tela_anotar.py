import threading
import unittest
from unittest.mock import patch

from scripts.posts_x import app, revisar
from scripts.posts_x.test_tela_pagina import CELULAR, Tela

LINHAS = ("Three agents, one repo, zero merge conflicts.", "The trick is boring: each one gets its own folder.")
TEXTO = "\n\n".join(LINHAS)
MARCAR = """([de, ate]) => {
  const achar = t => {
    const caminhos = document.createTreeWalker(document.querySelector('.papel .x'), NodeFilter.SHOW_TEXT);
    while (caminhos.nextNode()) { const i = caminhos.currentNode.data.indexOf(t); if (i >= 0) return [caminhos.currentNode, i]; }
    return null;
  };
  const [a, i] = achar(de), [b, j] = achar(ate);
  getSelection().setBaseAndExtent(a, i, b, j + ate.length);
}"""


class Anotar(Tela):
    def setUp(self):
        self.enterContext(patch("scripts.agy_contas.espera", return_value=None))
        super().setUp()
        self.lembrar("api")
        self.versao(texto=TEXTO)

    def notas(self):
        return revisar.ler(self.pasta)["posts"][0]["comentarios"]

    def anotar(self, frase, nota):
        self.pagina.locator(".papel .linha").filter(has_text=frase).click()
        self.escrever(nota)

    def escrever(self, nota):
        self.pagina.fill("#escrever textarea", nota)
        self.pagina.click("#escrever button")
        self.fechou()

    def fechou(self):
        self.pagina.wait_for_function("!document.querySelector('#folha').open && !document.querySelector('#app').inert")

    def no_ponto(self, x, y, nota):
        self.pagina.click(".papel .anotavel")
        self.tocar("anotarNaCheia")
        imagem = self.pagina.locator("#folha .quadro img")
        caixa = imagem.bounding_box()
        imagem.click(position={"x": caixa["width"] * x / 100, "y": caixa["height"] * y / 100})
        self.escrever(nota)

    def mandar(self, quantas):
        self.ve('[data-a="mandarNotas"]', f"Mandar {quantas} e refazer")
        self.tocar("mandarNotas")

    def aviso_acima_da_tela(self):
        self.pagina.wait_for_function("!document.querySelector('#app').inert")
        aviso, tela = (self.pagina.locator(s).bounding_box() for s in ("#aviso", "#app"))
        self.assertLessEqual(aviso["y"] + aviso["height"], tela["y"] + 1)
        largura, altura = self.pagina.evaluate("[innerWidth, innerHeight]")
        self.assertGreaterEqual(aviso["x"], 0)
        self.assertGreaterEqual(aviso["y"], 0)
        self.assertLessEqual(aviso["x"] + aviso["width"], largura)
        self.assertLessEqual(aviso["y"] + aviso["height"], altura)

    def tres(self):
        self.anotar(LINHAS[0], "gancho fraco aqui")
        self.anotar(LINHAS[1], "não entendi esta")
        self.no_ponto(25, 30, "tira isto da imagem")


class NoCelular(Anotar):
    APARELHO = CELULAR

    def test_duas_frases_e_um_ponto_da_imagem_vao_juntos_numa_vez(self):
        pedidos = []
        self.pagina.on("request", lambda p: pedidos.append(p.url) if p.url.endswith("/comentar") else None)
        self.abrir()
        self.cabe("40-antes-de-anotar")
        self.pagina.locator(".papel .linha").filter(has_text=LINHAS[0]).click()
        self.ve("#folha", LINHAS[0])
        self.foto("41-anotar-na-frase")
        self.tocar("fechar")
        self.fechou()
        self.tres()
        self.assertEqual((self.notas(), pedidos), ([], []))
        self.cabe("42-tres-notas")
        self.mandar("3 notas")
        self.aviso("3 notas indo para o escritor")
        imagem = revisar.ler(self.pasta)["posts"][0]["versoes"][-1]["imagem"]
        versao = self.dados()["versao"]
        guardadas = [(n["alvo"], n["trecho"], n["comentario"], n["versao"]) for n in self.notas()]
        self.assertEqual(
            guardadas,
            [
                ("texto", LINHAS[0], "gancho fraco aqui", versao),
                ("texto", LINHAS[1], "não entendi esta", versao),
                ("imagem", imagem, "tira isto da imagem", versao),
            ],
        )
        ponto = self.notas()[-1]
        self.assertTrue(abs(ponto["x"] - 25) <= 2 and abs(ponto["y"] - 30) <= 2, ponto)
        self.assertEqual(
            (len(pedidos), len({n["uid"] for n in self.notas()}), self.dados()["estado"]), (1, 3, "mudando")
        )
        self.tocar("focar", '[data-id="a"]')
        self.ve(".recado", "não entendi esta")
        self.ve(".recado", "Indo para o escritor")
        self.foto("43-mandadas")

    def test_trecho_marcado_com_o_dedo_vira_nota_com_o_trecho_exato(self):
        self.abrir()
        self.pagina.evaluate(MARCAR, ["zero merge", "The trick"])
        self.pagina.wait_for_selector("#marcado:not([hidden])")
        self.foto("44-trecho-marcado")
        self.pagina.click("#marcado")
        self.escrever("junta estas duas")
        self.ve(".papel .bilhete", "junta estas duas")
        self.mandar("1 nota")
        self.aviso("1 nota indo para o escritor")
        self.assertEqual([n["trecho"] for n in self.notas()], ["zero merge conflicts.\n\nThe trick"])

    def test_nota_fica_se_ele_sai_no_meio_e_se_a_versao_muda(self):
        self.abrir()
        velha = self.dados()["versao"]
        self.pagina.locator(".papel .linha").filter(has_text=LINHAS[0]).click()
        self.pagina.fill("#escrever textarea", "escrita pela metade")
        dados = revisar.ler(self.pasta)
        revisar.nova_versao(dados["posts"][0], "Another text.", "", "outro")
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.ve(".faixa", "1 nota sem mandar")
        self.pagina.click('.faixa [data-a="focar"]')
        self.ve(".papel", "Another text.")
        self.ve(".papel .bilhete", "escrita pela metade")
        self.ve(".papel .bilhete", LINHAS[0])
        self.cabe("45-nota-da-versao-anterior")
        self.mandar("1 nota")
        self.aviso("1 nota indo para o escritor")
        self.assertEqual(
            [(n["versao"], n["trecho"], n["comentario"]) for n in self.notas()],
            [(velha, LINHAS[0], "escrita pela metade")],
        )

    def test_sem_internet_as_notas_vao_uma_vez_quando_ela_volta(self):
        self.abrir()
        self.tres()
        porta = self.servidor.server_port
        self.desligar()
        self.tocar("mandarNotas")
        self.aviso("na fila deste aparelho")
        self.aviso_acima_da_tela()
        self.assertEqual(self.notas(), [])
        self.ligar(porta)
        self.pagina.evaluate("dispatchEvent(new Event('online'))")
        self.aviso("Foi a mudança guardada")
        self.assertEqual(len(self.notas()), 3)

    def test_se_o_servidor_recusa_as_notas_continuam_na_tela(self):
        self.abrir()
        self.anotar(LINHAS[0], "mais curto")
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = "recusado"
        revisar.gravar(self.pasta, dados)
        self.pagina.evaluate("""() => {
            window.avisos = [];
            const a = document.querySelector('#aviso');
            new MutationObserver(() => avisos.push(a.textContent)).observe(a, {childList: true});
        }""")
        self.tocar("mandarNotas")
        self.aviso("este post está recusado")
        self.assertNotIn("indo para o escritor", self.pagina.evaluate("avisos.join(' ')"))
        self.assertEqual(self.notas(), [])
        dados["posts"][0]["estado"] = "para revisar"
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.pagina.wait_for_selector(".faixa [data-a=focar], .bilhete")
        self.assertIn("mais curto", self.pagina.evaluate("localStorage.getItem('um-por-vez:notas')"))

    def test_marcado_so_sai_da_agenda_quando_ele_manda(self):
        self.marcar_para("a", 24)
        self.abrir()
        self.abrir_o("a")
        self.anotar(LINHAS[0], "muda o começo")
        self.ve(".ordem", "sem a sua nota. Mandar tira da agenda")
        self.assertEqual(self.estado_na_fila(), "marcado")
        self.cabe("46-marcado-com-nota")
        self.mandar_com_releitura_pendente()
        self.aviso_acima_da_tela()
        self.assertEqual((self.estado_na_fila(), self.dados()["estado"]), (None, "mudando"))

    def mandar_com_releitura_pendente(self, falhar=False):
        liberar = threading.Event()
        ler = app.Pedido.do_GET
        leituras = []

        def segurar(pedido):
            if pedido.path == "/app/dados.json":
                leituras.append(pedido.path)
                liberar.wait()
                if falhar:
                    return pedido._json(503, {"erro": "falhou a releitura"})
            return ler(pedido)

        with patch.object(app.Pedido, "do_GET", segurar):
            try:
                self.mandar("1 nota")
                self.aviso("1 nota indo para o escritor")
                self.assertTrue(self.pagina.locator("#app").evaluate("a => a.inert"))
                self.assertEqual(self.pagina.evaluate("localStorage.getItem('um-por-vez:notas')"), "{}")
            finally:
                liberar.set()
                self.pagina.wait_for_function("!document.querySelector('#app').inert")
        self.assertEqual(leituras, ["/app/dados.json"])

    def test_falha_ao_reler_nao_desfaz_o_aceite_nem_repete_o_envio(self):
        self.abrir()
        self.anotar(LINHAS[0], "mais curto")
        pedidos = []
        self.pagina.on("request", lambda p: pedidos.append(p.method) if p.url.endswith("/comentar") else None)
        self.mandar_com_releitura_pendente(falhar=True)
        self.assertTrue(self.pagina.is_visible("#aviso"))
        self.assertEqual(self.pagina.text_content("#aviso"), "1 nota indo para o escritor. O post volta para o seu sim")
        self.assertEqual(self.pagina.locator('[data-a="mandarNotas"]').count(), 0)
        self.assertEqual(pedidos, ["POST"])
        self.assertEqual(len(self.notas()), 1)

    def test_apagar_uma_nota_e_desfazer(self):
        self.abrir()
        self.anotar(LINHAS[0], "fica")
        self.anotar(LINHAS[1], "sai")
        self.pagina.click('.bilhete:text-is("sai")')
        self.tocar("apagarNota")
        self.aviso("Nota apagada")
        self.ve('[data-a="mandarNotas"]', "Mandar 1 nota")
        self.tocar("desfazer")
        self.ve('[data-a="mandarNotas"]', "Mandar 2 notas")
        self.anotar(LINHAS[0], "trocada")
        self.ve(".papel", "trocada")
        self.ve('[data-a="mandarNotas"]', "Mandar 2 notas")
        self.assertEqual(self.pagina.locator(".papel .bilhete").all_text_contents(), ["trocada", "sai"])

    def test_sequencia_anota_na_segunda_parte(self):
        dados = revisar.ler(self.pasta)
        ultima = dados["posts"][0]["versoes"][-1]
        ultima["resposta"] = {"texto": "Second part.\nWith two lines.", "imagem": ultima["imagem"]}
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.assertEqual(self.pagina.locator(".papel .contador").all_text_contents(), ["1 de 2", "2 de 2"])
        self.anotar("With two lines.", "na segunda")
        self.pagina.locator(".papel .anotavel").nth(1).click()
        self.tocar("anotarNaCheia")
        self.pagina.click("#folha .quadro")
        self.escrever("imagem da segunda")
        self.foto("47-sequencia")
        self.mandar("2 notas")
        self.aviso("2 notas indo para o escritor")
        self.assertEqual(
            [(n["alvo"], n["comentario"]) for n in self.notas()],
            [("texto", "na segunda"), ("imagem", "imagem da segunda")],
        )


class NoPC(Anotar):
    APARELHO = {"viewport": {"width": 1440, "height": 900}}

    def test_tres_notas_e_um_trecho_com_o_mouse(self):
        self.abrir()
        self.cabe("40-antes-de-anotar")
        self.tres()
        caixa = self.pagina.locator(".papel .linha").nth(1).bounding_box()
        meio = caixa["y"] + caixa["height"] / 2
        self.pagina.mouse.move(caixa["x"] + 2, meio)
        self.pagina.mouse.down()
        self.pagina.mouse.move(caixa["x"] + 90, meio, steps=6)
        self.pagina.mouse.up()
        self.pagina.wait_for_selector("#marcado:not([hidden])")
        self.assertFalse(self.pagina.evaluate("document.querySelector('#folha').open"))
        self.foto("44-trecho-marcado")
        self.pagina.click("#marcado")
        self.foto("41-anotar-no-trecho")
        self.pagina.click('[data-a="notaPronta"]:text-is("Está errado")')
        self.fechou()
        self.cabe("42-quatro-notas")
        self.mandar("4 notas")
        self.aviso("4 notas indo para o escritor")
        trecho = self.notas()[-1]["trecho"]
        self.assertTrue(trecho and trecho != LINHAS[1] and trecho in LINHAS[1], trecho)
        self.assertEqual([n["comentario"] for n in self.notas()][-1], "Está errado")


if __name__ == "__main__":
    unittest.main()
