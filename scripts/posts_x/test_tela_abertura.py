import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import app, casca, test_tela_pagina


class Versao(unittest.TestCase):
    def test_troca_toda_a_tela_se_mudar_um_arquivo_ou_a_barra_mas_nao_por_dados(self):
        with tempfile.TemporaryDirectory() as pasta:
            casa = Path(pasta)
            telas = shutil.copytree(Path(__file__).with_name("telas"), casa / "telas")
            sw = telas / "sw.js"
            anterior = casca.ler(casa, sw)
            (telas / "dados.json").write_text("{}", encoding="utf-8")
            self.assertEqual(casca.ler(casa, sw), anterior)
            for nome in (
                "app.mjs",
                "envio.mjs",
                "base.css",
                "index.html",
                "franklin.woff2",
                "icone.png",
                "manifest.webmanifest",
            ):
                arquivo = telas / nome
                arquivo.write_bytes(arquivo.read_bytes() + b" ")
                nova = casca.ler(casa, sw)
                self.assertNotEqual(anterior, nova, nome)
                anterior = nova
            (casa / "barra.json").write_text('{"script":"/barra.js"}', encoding="utf-8")
            self.assertNotEqual(anterior, casca.ler(casa, sw))
            self.assertIn(b"/barra.js", casca.ler(casa, telas / "index.html"))
            for nome in ("app.mjs", "base.css"):
                trecho = b"/* </body> */"
                (telas / nome).write_bytes(trecho)
                self.assertEqual(casca.ler(casa, telas / nome), trecho)

    @unittest.skipUnless(shutil.which("node"), "precisa do node")
    def test_adianta_a_consulta_e_nunca_repete_postar_agora(self):
        programa = """
        import assert from 'node:assert/strict';
        globalThis.document = {};
        Object.defineProperty(globalThis.navigator, 'onLine', {value: true});
        const pedidos = [];
        globalThis.fetch = async (url, {method = 'GET'}) => {
          pedidos.push([method, url]);
          if (pedidos.length !== 2) throw new TypeError('queda');
          return Response.json({posts: []});
        };
        const {sincronizar, pedir} = await import('./envio.mjs');
        const leitura = ['GET', 'dados.json'];
        assert.deepEqual(pedidos[0], leitura);
        assert.deepEqual((await sincronizar()).dados, {posts: []});
        assert.equal((await pedir('agora', {})).caiu, true);
        assert.deepEqual(pedidos, [leitura, leitura, ['POST', 'agora']]);
        """
        subprocess.run(
            ["node", "--input-type=module", "-e", programa],
            cwd=Path(__file__).with_name("telas"),
            check=True,
            timeout=10,
        )


class Abertura(test_tela_pagina.Tela):
    def instalar(self):
        self.lembrar("api")
        self.abrir()
        self.pagina.wait_for_function("navigator.serviceWorker.controller", timeout=20000)

    def test_as_duas_entradas_trocam_html_e_modulo_juntos_sem_perder_a_consulta(self):
        telas = shutil.copytree(self.servidor.telas, self.pasta / "telas")
        self.servidor.telas = telas
        self.instalar()
        aba = self.pagina
        raiz = aba.url
        consulta = "?so=a&origem=teste%20local"

        def conferir(pagina, versao):
            for nome in ("", "index.html"):
                url = raiz + nome + consulta
                pagina.goto(url)
                pagina.wait_for_selector(".mesa")
                self.assertEqual(pagina.url, url)
                par = pagina.evaluate("[document.title, document.body.dataset.versao ?? 'antes']")
                self.assertEqual(par, versao, nome)

        html = telas / "index.html"
        titulo = aba.title()
        self.assertTrue(titulo)
        html.write_text(html.read_text(encoding="utf-8").replace(titulo, "Outra tela"), encoding="utf-8")
        with (telas / "app.mjs").open("a", encoding="utf-8") as modulo:
            modulo.write('\ndocument.body.dataset.versao = "nova";\n')
        aba.evaluate("navigator.serviceWorker.ready.then(r => r.update()).then(() => null)")
        aba.wait_for_function(
            'async () => (await navigator.serviceWorker.getRegistration()).waiting?.state === "installed"',
            timeout=23000,
        )
        outra = self.contexto.new_page()
        conferir(outra, [titulo, "antes"])
        outra.goto(raiz.replace("/app/", "/teste"))
        aba.close()
        outra.wait_for_function(
            """async () => { const r = await navigator.serviceWorker.getRegistration('/app/');
            return !r.waiting && r.active.state === 'activated'; }""",
            timeout=20000,
        )
        conferir(outra, ["Outra tela", "nova"])
        self.assertEqual(self.enviados(), [])

    def test_se_so_a_primeira_leitura_cair_a_segunda_ja_abre_o_post(self):
        self.pagina.route("**/dados.json", lambda rota: rota.abort(), times=1)
        self.abrir()
        self.ve(".papel", "A thread about my home agents.")
        self.assertEqual(self.enviados(), [])

    def test_se_a_leitura_cair_tenta_uma_vez_e_depois_oferece_o_botao(self):
        falhas = []

        def interromper(rota):
            falhas.append(rota.request.method)
            rota.abort()

        self.pagina.route("**/dados.json", interromper)
        self.pagina.goto(f"http://127.0.0.1:{self.servidor.server_port}/app/")
        self.ve("#app", "Sem internet ou servidor sem resposta.")
        self.assertEqual(falhas, ["GET", "GET"])
        self.pagina.unroute("**/dados.json")
        self.pagina.locator('#app button[data-a="tentar"]').tap()
        self.ve(".papel", "A thread about my home agents.")
        self.assertEqual(self.enviados(), [])

    def test_reabre_sem_buscar_a_tela_e_espera_a_lista_nova_para_liberar(self):
        self.instalar()
        self.versao(texto="Another text that he never read.")
        liberar = threading.Event()
        buscar = app.Pedido.do_GET
        pedidos = []

        def rede(pedido):
            pedidos.append(pedido.path)
            if pedido.path == "/app/dados.json":
                liberar.wait(10)
            buscar(pedido)

        with patch.object(app.Pedido, "do_GET", rede):
            try:
                self.pagina.goto(self.pagina.url + "?so=a", wait_until="commit")
                self.ve(".papel", "A thread about my home agents.")
                self.assertFalse(set(pedidos) & {"/app/?so=a", "/app/app.mjs", "/app/mesa.mjs", "/app/base.css"})
                self.ve("body", "Atualizando")
                self.assertTrue(self.pagina.locator(".mesa").evaluate("m => !!m.closest('[inert]')"))
                self.foto("abertura-atualizando")
            finally:
                liberar.set()
            self.ve(".papel", "Another text that he never read.")
            self.tocar("marcar")
            self.aviso("Não marquei nem postei")
            self.assertIsNone(self.estado_na_fila())
