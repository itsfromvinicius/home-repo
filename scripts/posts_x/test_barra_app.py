import json
import re
import threading
from unittest.mock import patch
from urllib.parse import urlencode

from scripts.posts_x import api, mao, revisar, toque
from scripts.posts_x.test_app import ComServidor
from scripts.posts_x.test_tela_pagina import Tela

LIDA = {"tipo": "lida", "hora": "2026-01-01T12:00:00Z", "aviso": "a1"}
NOTA = {"evento": "e", "tipo": "nota", "texto": "mudar", "ponto": {"versao": "a@1"}}


PAGINA = {"caminho": ["body"], "x": 0.5, "y": 0.5, "versao": ""}
MANUAL = {"evento": "m", "tipo": "nota", "texto": "Nota manual", "ponto": PAGINA | {"versao": "a@0123456789ab"}}


class ComDiario:
    def gravar(self, *linhas):
        notas = self.pasta / "notas.jsonl"
        (self.pasta / "barra.json").write_text(json.dumps({"notas": str(notas)}))
        notas.write_text("".join(json.dumps(item) + "\n" for item in linhas))


class Diario(ComDiario, ComServidor):
    def cartao(self):
        (post,) = json.loads(self.pedir("/app/dados.json")[1])["posts"]
        return post["selo"], [c["comentario"] for c in post["comentarios"]]

    def test_ponto_vazio_nao_autoriza_nem_ao_editar(self):
        selo, _ = self.cartao()
        for anteriores in ((), (NOTA,)):
            self.gravar(LIDA, *anteriores, NOTA | {"ponto": {}})
            with self.subTest(anteriores=anteriores):
                self.assertEqual(self.agir("aprovar", selo=selo)[0], 400)
                self.assertEqual(revisar.ler(self.pasta)["posts"][0]["estado"], "para revisar")

    def test_versao_invalida_nao_autoriza(self):
        selo, _ = self.cartao()
        for alvo in (None, 1, "", "a", "@1", "a@", "a@x", "a@1@2", " a@1", "a @1", "a@0", "a@²"):
            self.gravar(LIDA, NOTA | {"ponto": {"versao": alvo}})
            with self.subTest(alvo=alvo):
                self.assertEqual(self.agir("aprovar", selo=selo)[0], 400)

    def test_outra_revisao_nao_interfere(self):
        limpo = self.cartao()
        outra = NOTA | {"ponto": {"versao": "b@2"}}
        pagina = NOTA | {"evento": "p", "ponto": PAGINA}
        externa = NOTA | {"evento": "x", "ponto": PAGINA | {"versao": "externo@1a2b3"}}
        self.gravar(LIDA, outra, pagina, externa)
        self.assertEqual(self.cartao(), limpo)
        self.assertEqual(self.agir("aprovar", selo=limpo[0])[0], 200)

    def test_edicao_nao_desvia_o_evento_para_outra_pagina(self):
        selo, _ = self.cartao()
        for destino in (PAGINA, PAGINA | {"versao": "externo@1a2b3"}, {"versao": "b@1"}):
            self.gravar(LIDA, NOTA, NOTA | {"ponto": destino})
            with self.subTest(destino=destino):
                self.assertEqual(self.agir("aprovar", selo=selo)[0], 400)

    def test_ponto_completo_nao_dispensa_versao_valida_do_proprio_post(self):
        selo, _ = self.cartao()
        self.gravar(LIDA, NOTA | {"ponto": PAGINA | {"versao": "a@x"}})
        self.assertEqual(self.agir("aprovar", selo=selo)[0], 400)

    def test_manual_e_numerica_juntas_e_edicao_depois_do_sim(self):
        self.gravar(LIDA, NOTA)
        anterior, _ = self.cartao()
        for codigo in ("0123456789ab", "123456789012"):
            manual = MANUAL | {"ponto": PAGINA | {"versao": "a@" + codigo}}
            self.gravar(LIDA, NOTA, manual)
            (post,) = json.loads(self.pedir("/app/dados.json")[1])["posts"]
            numerica, da_mao = post["comentarios"]
            self.assertEqual((numerica["versao"], numerica["comentario"]), (1, "mudar"))
            self.assertEqual(
                (da_mao["origem"], da_mao["versao"], da_mao["comentario"]), ("manual", codigo, "Nota manual")
            )
            self.assertEqual(self.agir("aprovar", selo=anterior)[0], 409)
        self.assertEqual(self.agir("aprovar", selo=post["selo"])[0], 200)
        self.agendar()
        self.gravar(LIDA, NOTA, manual, manual | {"texto": "pare"})
        self.rodar()
        self.assertEqual(self.enviados(), [])

    def test_atualizacao_sem_alvo_segura_o_agendamento_existente(self):
        self.agendar()
        self.gravar(LIDA, NOTA, NOTA | {"ponto": {}})
        self.rodar()
        self.assertEqual(self.enviados(), [])

    def test_versao_invalida_segura_o_agendamento_existente(self):
        self.agendar()
        self.gravar(LIDA, NOTA | {"ponto": PAGINA | {"versao": "a@x"}})
        self.rodar()
        self.assertEqual(self.enviados(), [])

    def test_recibos_em_branco_nao_autorizam(self):
        selo, _ = self.cartao()
        aviso = {"tipo": "aviso", "hora": LIDA["hora"], "id": "a1", "itens": [["e", 1]]}
        for vazio in (" ", "\t"):
            for recibo in (LIDA | {"aviso": vazio}, aviso | {"id": vazio}, aviso | {"itens": [[vazio, 1]]}):
                self.gravar(recibo)
                with self.subTest(recibo=recibo):
                    self.assertEqual(self.agir("aprovar", selo=selo)[0], 400)

    def test_editar_apagar_encerrar_e_reabrir(self):
        limpo = self.cartao()
        diario = [LIDA, NOTA]
        self.gravar(*diario)
        inicial, comentarios = self.cartao()
        self.assertEqual(comentarios, ["mudar"])
        diario.append(NOTA | {"texto": "editar"})
        self.gravar(*diario)
        editado, comentarios = self.cartao()
        self.assertEqual(comentarios, ["editar"])
        self.assertNotEqual(inicial, editado)
        for tipo in ("encerrar", "reabrir", "apagar"):
            diario.append({"tipo": tipo, "evento": "e"})
            self.gravar(*diario)
            self.assertEqual(self.cartao(), limpo)
            diario.append(NOTA)
            self.gravar(*diario)
            self.assertEqual(self.cartao(), (inicial, ["mudar"]))


class Postar(ComDiario, ComServidor):
    def setUp(self):
        super().setUp()
        (self.pasta / "LIGADO-api").unlink()
        self.guardar(estado="aprovado")
        for nome in ("pronto", "relogio_ligado"):
            self.enterContext(patch.object(toque, nome, lambda *_: True))
        self.servidor.caminhos = {"api": api.Api(lambda: ("42", {}), self.x.base, (self.pasta / "PARAR").exists)}

    def guardar(self, **campos):
        dados = revisar.ler(self.pasta)
        dados["posts"][0] |= campos
        revisar.gravar(self.pasta, dados)

    def abrir(self):
        return self.pedir("/postar")[1].decode()

    def tocar(self, tela):
        campos = dict(re.findall(r'name="(id|versao|selo|nonce)" value="([^"]*)"', tela))
        self.assertEqual(len(campos), 4)
        return self.pedir("/postar", urlencode(campos | {"caminho": "api", "hora": ""}).encode())[1].decode()

    def test_nota_que_chega_com_a_pagina_aberta_recusa_o_toque_e_aparece_antes_do_botao(self):
        for nota, mostrada in (
            (NOTA | {"texto": "<b>Não"}, "<b>Versão 1:</b> &lt;b&gt;Não"),
            (MANUAL, "<b>Tela manual:</b> Nota manual"),
            (NOTA | {"texto": " ", "imagens": ["f.png"]}, "<b>Versão 1:</b> (só imagem)"),
        ):
            with self.subTest(nota=nota):
                self.gravar(LIDA)
                aberta = self.abrir()
                self.assertNotIn("Suas notas", aberta)
                self.gravar(LIDA, nota)
                self.assertIn("mudou depois que a tela abriu", self.tocar(aberta))
                self.assertEqual(self.enviados(), [])
                depois = self.abrir()
                self.assertIn(mostrada, depois)
                self.assertLess(depois.index(mostrada), depois.index("<form"))
        self.assertIn("Saiu.", self.tocar(depois))
        self.assertEqual(len(self.enviados()), 2)
        self.assertNotIn("Suas notas", self.abrir())

    def test_so_diz_que_e_so_imagem_quando_ha_imagem_e_nao_ha_texto(self):
        for nota in (NOTA | {"imagens": ["f.png"]}, NOTA | {"texto": "", "imagens": []}):
            self.gravar(LIDA, nota)
            tela = self.abrir()
            with self.subTest(nota=nota):
                self.assertIn(f"<b>Versão 1:</b> {nota['texto']}</p>", tela)
                self.assertNotIn("(só imagem)", tela)

    def test_mostra_todas_as_notas_na_ordem_com_a_origem(self):
        locais = [{"versao": 1, "alvo": "texto", "comentario": "do app"}, {"versao": None, "comentario": "sem versão"}]
        self.guardar(comentarios=locais)
        self.gravar(LIDA, NOTA, MANUAL)
        notas = re.findall(r'<p class="t"><b>(.*?):</b> (.*?)</p>', self.abrir())
        self.assertEqual(
            notas,
            [("Versão 1", "do app"), ("Nota", "sem versão"), ("Versão 1", "mudar"), ("Tela manual", "Nota manual")],
        )

    def test_nota_que_chega_enquanto_a_pagina_e_montada_nao_entra_no_selo(self):
        original = revisar.mostrar

        def mostrar_e_anotar(pasta):
            dados = original(pasta)
            self.gravar(LIDA, NOTA)
            return dados

        with patch.object(revisar, "mostrar", mostrar_e_anotar):
            aberta = self.abrir()
        self.assertNotIn("mudar", aberta)
        self.assertIn("mudou depois que a tela abriu", self.tocar(aberta))
        self.assertEqual(self.enviados(), [])


class Visibilidade(ComDiario, Tela):
    def setUp(self):
        self.enterContext(patch("scripts.agy_contas.espera", return_value=None))
        super().setUp()
        self.gravar(LIDA, NOTA | {"texto": "Nota numérica", "hora": LIDA["hora"]}, MANUAL | {"hora": LIDA["hora"]})

    def test_notas_na_decisao_e_durante_a_mudanca(self):
        self.lembrar("api")
        for estado in ("para revisar", "mudando"):
            dados = revisar.ler(self.pasta)
            dados["posts"][0]["estado"] = estado
            revisar.gravar(self.pasta, dados)
            self.abrir()
            self.abrir_o("a")
            for origem, texto in (("Versão 1", "Nota numérica"), ("Tela manual", "Nota manual")):
                item = self.pagina.locator(".mesa .recado").filter(has_text=f"{origem}: “{texto}”")
                item.wait_for(state="visible")
                self.assertEqual(self.pagina.locator(".mesa").inner_text().count(texto), 1)
            self.foto("barra-" + estado.replace(" ", "-"))

    def test_notas_na_pagina_de_postar(self):
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = "aprovado"
        revisar.gravar(self.pasta, dados)
        imagem = NOTA | {"evento": "i", "texto": "", "imagens": ["f.png"], "hora": LIDA["hora"]}
        longa = NOTA | {"evento": "l", "texto": "https://exemplo.test/" + "a" * 120, "hora": LIDA["hora"]}
        self.gravar(LIDA, NOTA | {"texto": "Nota numérica", "hora": LIDA["hora"]}, MANUAL, imagem, longa)
        self.pagina.goto(f"http://127.0.0.1:{self.servidor.server_port}/postar")
        self.pagina.get_by_role("button", name="Postar pela API").scroll_into_view_if_needed()
        self.foto("barra-postar")
        botao = self.pagina.get_by_role("button", name="Postar pela API").bounding_box()
        for texto in ("Versão 1: Nota numérica", "Tela manual: Nota manual", "Versão 1: (só imagem)"):
            nota = self.pagina.get_by_text(texto)
            nota.wait_for(state="visible")
            self.assertLess(nota.bounding_box()["y"], botao["y"])
        largura = self.pagina.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(largura, self.APARELHO["viewport"]["width"])

    def test_nota_so_com_imagem_nao_fica_vazia(self):
        self.gravar(LIDA, NOTA | {"texto": "", "imagens": ["f.png"]})
        self.abrir()
        self.abrir_o("a")
        self.foto("barra-so-imagem")
        self.pagina.locator(".mesa .recado").filter(has_text="Versão 1: (só imagem)").wait_for(state="visible")

    def test_notas_na_pagina_de_revisao(self):
        servidor = mao.servidor(self.pasta, 0, lambda *_: None)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        self.pagina.goto(f"http://127.0.0.1:{servidor.server_port}/revisar/#a")
        for texto, origem in (("Nota numérica", "versão 1"), ("Nota manual", "Tela manual")):
            item = self.pagina.locator(".nota").filter(has_text=texto)
            item.wait_for(state="visible")
            self.assertIn(origem, item.inner_text())
        item.scroll_into_view_if_needed()
        self.foto("barra-revisar")
