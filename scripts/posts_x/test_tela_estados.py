import json
from datetime import timedelta
from unittest import mock

from scripts.posts_x import app, destino, marcas_do_robo, revisar, robo_pc, test_tela_pagina
from scripts.posts_x.test_tela_pagina import TEXTOS

LARGO = {"viewport": {"width": 1440, "height": 900}}
COMECOS = [
    {"text": "A thread about my home agents.", "sentido": "direto"},
    {"text": "My home agents argued all night.", "sentido": "cena"},
    {"text": "I run eleven agents at home.", "sentido": "número"},
]

ATRASADO = """() => {
  window.atrasados = 0;
  const alvo = document.querySelector('#app');
  const olho = new MutationObserver(() => {
    if (alvo.inert) return;
    olho.disconnect();
    for (const antes of [30, 0]) {
      const toque = new MouseEvent('click', { bubbles: true, cancelable: true });
      Object.defineProperty(toque, 'timeStamp', { value: performance.now() - antes });
      document.querySelector('.mando [data-a="recusar"]').dispatchEvent(toque);
      window.atrasados += 1;
    }
  });
  olho.observe(alvo, { attributes: true, attributeFilter: ['inert'] });
}"""


class Estados(test_tela_pagina.Tela):
    def com_robo(self, falta=""):
        pasta = self.pasta / robo_pc.SIMULADO
        (pasta / "postar.py").write_text("", encoding="utf-8")
        (pasta / "partes.py").write_text('print("selo-do-robo []")\n', encoding="utf-8")
        (pasta / "sonda.txt").write_text(falta, encoding="utf-8")
        self.lembrar("site")

    def com_comecos(self, quantos):
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["opcoes"]["textos"] = COMECOS[:quantos]
        revisar.gravar(self.pasta, dados)

    def comentarios(self, numero="a"):
        post = next(p for p in revisar.ler(self.pasta)["posts"] if p["id"] == numero)
        return [(c["alvo"], c["comentario"]) for c in post["comentarios"]]

    def test_vazio_diz_o_que_falta_e_pede_tres_posts(self):
        dados = revisar.ler(self.pasta)
        dados["posts"] = []
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.ve("h1", "Nada para decidir")
        self.ve(".acabou", "Faltam posts para 7 dias")
        self.cabe("40-vazio")
        self.tocar("novos")
        self.aviso("Pedido feito ao agente")

    def test_saindo_pelo_robo_nao_deixa_repetir(self):
        self.com_robo()
        with mock.patch.object(robo_pc, "lancar", lambda *_: True):
            self.pedir("agora", caminho="site")
            self.abrir()
            self.ve(".ordem", "Saindo agora, pelo Robô")
            self.ve(".recado", destino.FRASES["largue"])
            self.assertEqual(self.pagina.locator('.mando [data-a="marcar"], .mando [data-a="agora"]').count(), 0)
            self.cabe("41-saindo")

    def abrir_com_duvida(self):
        self.com_robo()
        with mock.patch.object(robo_pc, "lancar", lambda *_: True):
            self.pedir("agora", caminho="site")
        robo_pc._anotar(self.pasta, "a", fase="duvida", motivo="não vi o post no perfil")
        self.abrir()
        self.ve(".ordem", "Não sei se saiu")

    def test_duvida_nao_prende_a_rodada_e_o_alerta_continua(self):
        self.abrir_com_duvida()
        self.tocar("segue")
        for numero in "bcd":
            self.pagina.wait_for_selector(f'.papel[data-rola="{numero}"]')
            self.ve(".faixa.parada", "Fila travada")
            self.tocar("depois")
        self.ve(".acabou", "Fim da rodada")
        self.ve(".acabou", "3 para decidir")
        self.ve(".faixa.parada", "Fila travada")
        self.pagina.click('.faixa.parada [data-a="focar"]')
        self.ve(".ordem", "Não sei se saiu")
        self.tocar("segue")
        self.pagina.wait_for_selector('.papel[data-rola="b"]')
        self.ve(".faixa.parada", "Fila travada")
        self.assertEqual(self.x.no_ar, [])

    def test_robo_em_duvida_trava_e_manda_conferir(self):
        self.abrir_com_duvida()
        self.ve(".mando .principal", "Abrir o X")
        self.ve(".recado", "não repita")
        self.cabe("42-nao-sei-robo")
        self.abrir_o("b")
        self.ve(".faixa.parada", "Fila travada")
        self.cabe("42-fila-travada")

    def test_api_em_duvida_oferece_conferir(self):
        self.lembrar("api")
        self.x.falhas["post"] = ["cai_depois"]
        self.pedir("agora", caminho="api")
        self.abrir()
        self.ve(".ordem", "Não sei se saiu")
        self.ve(".mando .principal", "Conferir no X")
        self.cabe("43-nao-sei-api")

    def test_falhou_mostra_o_motivo_e_tenta_de_novo(self):
        self.lembrar("api")
        self.x.falhas["post"] = [(403, "not allowed")]
        self.pedir("agora", caminho="api")
        self.abrir()
        self.ve(".recado.ruim", "Não saiu")
        self.ve(".mando .principal", "Tentar de novo")
        self.cabe("44-falhou")

    def test_vps_fora_do_ar_avisa_no_post_marcado(self):
        self.com_robo("a VPS não está pronta")
        quando = app.marcar.agora_no_fuso(self.pasta) + timedelta(minutes=10)
        self.pedir("agendar", caminho="site", dia=f"{quando:%Y-%m-%d}", hora=f"{quando:%H:%M}")
        robo_pc._anotar(self.pasta, "a", falta="a VPS não está pronta")
        self.abrir()
        self.abrir_o("a")
        self.ve(".ordem", "Marcado para")
        self.ve(".papel", "Sai sem precisar do seu PC")
        self.ve(".papel", "Agora falta: a VPS não está pronta")
        self.cabe("45-vps-fora")

    def test_robo_que_desistiu_volta_para_decidir_com_o_motivo(self):
        self.com_robo()
        with mock.patch.object(robo_pc, "lancar", lambda *_: True):
            self.pedir("agora", caminho="site")
        robo_pc._anotar(self.pasta, "a", fase="nao_saiu", motivo="a VPS não ficou pronta em 10 minutos")
        self.abrir()
        self.ve(".recado.ruim", "Não saiu, porque a VPS não ficou pronta")
        self.cabe("46-robo-nao-saiu")

    def test_robo_com_hora_reserva_e_cancela(self):
        self.com_robo()
        self.abrir()
        self.ve(".ordem", "pelo Robô")
        self.tocar("marcar")
        self.aviso("Reservado")
        self.assertEqual(marcas_do_robo.ler(self.pasta)["a"]["fase"], "marcado")
        self.abrir_o("a")
        self.cabe("47-reservado")
        self.tocar("tirar")
        self.aviso("Fora da agenda")
        self.assertEqual(marcas_do_robo.ler(self.pasta), {})

    def dois_toques(self, seletor):
        caixa = self.pagina.locator(seletor).bounding_box()
        x, y = caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2
        self.pagina.mouse.click(x, y)
        self.pagina.mouse.click(x, y, delay=30)
        self.pagina.wait_for_timeout(150)
        self.pagina.mouse.click(x, y)

    def test_toque_duplo_marca_um_so(self):
        self.lembrar("api")
        self.abrir()
        self.dois_toques('.mando [data-a="marcar"]')
        self.aviso("Marcado: sai")
        self.pagina.wait_for_timeout(700)
        self.assertEqual([self.estado_na_fila(n) for n in "abcd"], ["marcado", None, None, None])

    def test_toque_duplo_em_agora_nao_posta_duas_vezes(self):
        self.lembrar("api")
        self.abrir()
        self.tocar("quando")
        self.tocar("usarAgora")
        self.pagina.wait_for_timeout(500)
        self.dois_toques('.mando [data-a="agora"]')
        self.pagina.wait_for_timeout(7000)
        self.assertLessEqual(len(self.x.no_ar), 1)

    def test_agora_escolhido_vira_a_proxima_vaga_se_outro_sair_antes(self):
        self.lembrar("api")
        self.abrir()
        self.tocar("quando")
        self.tocar("usarAgora")
        self.ve(".mando .principal", "Postar agora")
        self.pedir("agora", id="d", caminho="api")
        self.pagina.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.ve(".mando .principal", "Marcar para")
        vaga = self.dados()["vaga"]
        botao = self.pagina.locator('.mando [data-a="marcar"]')
        dela = (botao.get_attribute("data-dia"), botao.get_attribute("data-hora"))
        self.assertEqual(dela, (vaga["dia"], vaga["hora"]))

    def test_toque_duplo_em_recusar_recusa_um_so(self):
        self.abrir()
        self.dois_toques('.mando [data-a="recusar"]')
        self.aviso("Recusado")
        self.pagina.wait_for_timeout(700)
        self.assertEqual([p["id"] for p in app.dados(self.pasta)["recusados"]], ["a"])

    def test_toque_dado_com_a_tela_presa_nao_vale_no_post_seguinte(self):
        self.abrir()
        self.pagina.evaluate(ATRASADO)
        self.tocar("recusar")
        self.pagina.wait_for_function("window.atrasados === 2")
        self.pagina.wait_for_timeout(700)
        self.assertEqual([p["id"] for p in app.dados(self.pasta)["recusados"]], ["a"])
        self.tocar("recusar")
        self.aviso("Recusado")
        self.pagina.wait_for_timeout(500)
        self.assertEqual([p["id"] for p in app.dados(self.pasta)["recusados"]], ["a", "b"])

    def test_fechar_a_folha_prende_a_tela_no_mesmo_instante(self):
        self.abrir()
        jeitos = {
            "botão": "folha.querySelector('[data-a=fechar]').click()",
            "Esc": "folha.dispatchEvent(new Event('cancel', { cancelable: true }))",
        }
        for nome, fechar in jeitos.items():
            self.tocar("lista")
            preso = f"() => {{ const folha = document.querySelector('#folha'); {fechar}; return [folha.open, document.querySelector('#app').inert]; }}"
            self.assertEqual(self.pagina.evaluate(preso), [False, True], nome)
            self.pagina.wait_for_function("!document.querySelector('#app').inert")
        self.tocar("lista")
        self.pagina.evaluate("import('./nucleo.mjs').then(({ S }) => { S.enviando = true; })")
        self.pagina.keyboard.press("Escape")
        self.assertTrue(self.pagina.evaluate("document.querySelector('#folha').open"))
        self.pagina.evaluate("import('./nucleo.mjs').then(({ S }) => { S.enviando = false; })")
        self.pagina.keyboard.press("Escape")
        self.pagina.wait_for_function("!document.querySelector('#folha').open && !document.querySelector('#app').inert")
        self.tocar("recusar")
        self.aviso("Recusado")

    def test_pagina_velha_nao_marca_o_que_ja_foi_recusado(self):
        self.lembrar("api")
        self.abrir()
        self.pedir("recusar")
        self.tocar("marcar")
        self.pagina.wait_for_selector("#aviso:not([hidden])")
        self.assertIsNone(self.estado_na_fila())

    def test_troca_de_comeco_com_dois_e_com_tres(self):
        self.lembrar("api")
        for quantos in (2, 3):
            self.com_comecos(quantos)
            self.abrir()
            self.ve(".ordem", f"gancho 1 de {quantos}")
            self.tocar("comecos")
            self.assertEqual(self.pagina.locator(".comecos section").count(), quantos)
            self.foto(f"48-comecos-{quantos}")
            self.tocar("fechar", " >> nth=0")
        self.tocar("comecos")
        self.tocar("usarComeco", '[data-n="2"]')
        self.aviso("Ficou o gancho 3")
        self.ve(".papel", COMECOS[2]["text"])
        self.ve(".ordem", "gancho 3 de 3")
        self.assertEqual(self.dados()["partes"][0]["texto"], COMECOS[2]["text"])

    def test_notas_se_juntam_e_vao_num_toque(self):
        self.lembrar("api")
        self.abrir()
        self.tocar("anotar", ".linha")
        self.foto("49-anotar")
        self.tocar("notaPronta", ':text-is("Gancho fraco")')
        self.ve(".mando .principal", "Mandar 1 nota e refazer")
        self.assertEqual(self.comentarios(), [])
        self.pagina.locator(".papel .midia").click()
        self.tocar("anotarNaCheia")
        self.pagina.locator("#folha .quadro").click(position={"x": 30, "y": 20})
        self.pagina.fill("#escrever textarea", "tira esta faixa")
        self.pagina.click("#escrever .principal")
        self.ve(".mando .principal", "Mandar 2 notas e refazer")
        self.cabe("50-duas-notas")
        self.pagina.reload()
        self.ve(".mando .principal", "Mandar 2 notas e refazer")
        self.tocar("mandarNotas")
        self.aviso("2 notas indo para o escritor")
        self.assertEqual(self.comentarios(), [("texto", "Gancho fraco"), ("imagem", "tira esta faixa")])
        self.assertEqual(self.dados()["estado"], "mudando")
        self.abrir_o("a")
        self.ve(".ordem", "Sendo refeito")
        self.cabe("51-sendo-refeito")

    def test_apagar_as_notas_tem_volta(self):
        self.abrir()
        self.tocar("anotar", ".linha")
        self.tocar("notaPronta", " >> nth=0")
        self.tocar("limparNotas")
        self.aviso("Nota apagada")
        self.tocar("desfazer")
        self.ve(".mando .principal", "Mandar 1 nota e refazer")

    def test_depois_passa_ao_proximo_sem_decidir(self):
        self.abrir()
        self.tocar("depois")
        self.ve(".papel", TEXTOS["b"].split("\n")[0])
        self.assertEqual(len(app.dados(self.pasta)["recusados"]), 0)

    def test_mudar_eu_mesmo_guarda_versao_nova(self):
        self.abrir()
        self.pagina.click('.saidas [data-a="anotar"]')
        self.tocar("editar")
        self.pagina.fill('#folha textarea[data-parte="0"]', "Typed by hand.")
        self.foto("52-mudar-eu-mesmo")
        self.tocar("salvar")
        self.aviso("Versão nova guardada")
        self.ve(".papel", "Typed by hand.")

    def test_rodada_termina_sem_repetir_nem_decidir(self):
        self.abrir()
        for numero in "abcd":
            self.assertEqual(self.pagina.locator(".papel").get_attribute("data-rola"), numero)
            self.tocar("depois")
        self.ve(".acabou", "Fim da rodada")
        self.ve(".acabou", "4 para decidir")
        self.assertEqual(self.x.no_ar, [])
        self.assertEqual(app.dados(self.pasta)["recusados"], [])
        self.assertFalse(any(self.estado_na_fila(n) for n in "abcd"))
        self.tocar("segue")
        self.ve(".papel", "A thread about my home agents.")

    def test_a_retomada_fica_separada_e_o_primeiro_texto_nao_e_revisao(self):
        pasta = self.pasta / "guardados"
        pasta.mkdir(exist_ok=True)
        (pasta / "a.voltou").write_text("2026-12-26")
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = "para revisar"
        (pasta / "a.json").write_text(json.dumps(dados["posts"][0]))
        dados["posts"][1]["versoes"][0]["mudou"] = "First draft"
        revisar.gravar(self.pasta, dados)
        self.abrir()
        self.ve(".papel", TEXTOS["b"].split("\n")[0])
        self.assertNotIn("Mudou:", self.pagina.inner_text(".papel"))
        self.tocar("lista")
        self.ve(".lista", "Retomar 1")
        self.assertEqual(self.pagina.locator(".lista h3").first.inner_text(), "Para decidir 3")
        self.pagina.click('#folha [data-a="focar"][data-id="a"]')
        self.ve(".papel", "De volta")

    def test_setas_param_no_fim_e_permitem_voltar(self):
        self.abrir()
        for _ in range(4):
            self.pagina.keyboard.press("ArrowRight")
        self.ve(".acabou", "Fim da rodada")
        self.pagina.keyboard.press("ArrowRight")
        self.ve(".acabou", "Fim da rodada")
        self.pagina.keyboard.press("ArrowLeft")
        self.ve(".papel", TEXTOS["d"].split("\n")[0])

    def test_depois_e_setas_na_mesma_rodada(self):
        for posicao in (0, 3):
            with self.subTest(posicao=posicao):
                self.abrir()
                for _ in range(posicao):
                    self.pagina.keyboard.press("ArrowRight")
                self.tocar("depois")
                self.pagina.wait_for_function("!document.querySelector('#app').inert")
                for _ in range(3 - posicao):
                    self.pagina.keyboard.press("ArrowRight")
                self.ve(".acabou", "Fim da rodada")

    def falhar_o_a(self):
        self.lembrar("api")
        self.x.falhas["post"] = [(403, "not allowed")]
        self.pedir("agora", caminho="api")

    def ate_o_fim(self, gesto):
        self.abrir()
        for numero in "abcd":
            self.pagina.wait_for_selector(f'.papel[data-rola="{numero}"]')
            self.pagina.wait_for_function("!document.querySelector('#app').inert")
            gesto()
        self.ve(".acabou", "4 para decidir")

    def test_com_um_que_falhou_a_rodada_tambem_acaba(self):
        self.falhar_o_a()
        self.ate_o_fim(lambda: self.tocar("depois"))
        self.tocar("segue")
        self.ve(".recado.ruim", "Não saiu")
        self.ate_o_fim(lambda: self.pagina.keyboard.press("ArrowRight"))

    def test_decidir_outro_nao_traz_de_volta_a_falha_adiada(self):
        self.falhar_o_a()
        self.abrir()
        self.tocar("depois")
        self.pagina.wait_for_selector('.papel[data-rola="b"]')
        self.tocar("recusar")
        self.aviso("Recusado")
        self.assertEqual(self.pagina.get_attribute(".papel", "data-rola"), "c")

    def test_adiar_antes_de_falhar_nao_esconde_a_falha(self):
        self.abrir()
        self.tocar("depois")
        self.pagina.wait_for_selector('.papel[data-rola="b"]')
        self.falhar_o_a()
        self.tocar("recusar")
        self.aviso("Recusado")
        self.ve(".recado.ruim", "Não saiu")

    def test_voltar_ao_que_falta_nao_repete_o_adiado(self):
        self.lembrar("api")
        self.marcar_para("d", 24)
        self.abrir()
        self.tocar("depois")
        self.ve(".papel", TEXTOS["b"].split("\n")[0])
        self.abrir_o("d")
        self.tocar("segue")
        self.ve(".papel", TEXTOS["b"].split("\n")[0])
        self.tocar("lista")
        self.ve(".lista", "Retomar 1")

    def test_lista_traz_de_volta_o_recusado(self):
        self.pedir("recusar")
        self.marcar_para("b", 24)
        self.abrir()
        self.tocar("lista")
        self.ve(".lista", "Recusados 1")
        self.assertFalse(self.pagina.locator(".fora").is_visible())
        self.pagina.click(".lista summary:has-text('Recusados')")
        self.assertTrue(self.pagina.locator(".fora").is_visible())
        self.foto("53-lista")
        self.tocar("trazer")
        self.aviso("De volta para decidir")
        self.assertEqual(app.dados(self.pasta)["recusados"], [])


class EstadosNoPC(Estados):
    APARELHO = LARGO
