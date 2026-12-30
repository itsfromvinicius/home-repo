import importlib.util
import json
import shutil
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from scripts.video.escrita import neon
from scripts.coletor import (
    rascunhos_x,
    refs_x,
    refs_x_campos,
    refs_x_pagina,
    rotina_vps,
    sugestoes_x_checks,
)
from scripts.coletor.test_leitor_vps import AGORA, Aba, Base, bruto

NAVEGADOR = shutil.which("google-chrome") if importlib.util.find_spec("playwright") else None


class Rascunhos(Base):
    def guardar(self):
        def linha(chave, texto, horas, curtidas):
            secao, numero, autor = chave.split()
            data = (AGORA - timedelta(hours=horas)).isoformat()
            base = {
                "id": f"x-robo:{secao}:{numero}",
                "fonte": "x-robo",
                "secao": secao,
                "autor": autor,
                "texto": texto,
                "data": data,
            }
            return base | {
                "link": f"https://x.com/{autor}/status/{numero}",
                "numeros": {"curtidas": curtidas},
                "visto_em": data,
            }

        linhas = [linha("marcados 1 ana", "agentes rodando sozinhos", 2, 10), linha("marcados 2 ana", "bom dia", 30, 1)]
        linhas += [
            linha("marcados 3 ana", "outro dia qualquer", 40, 1),
            linha("marcados 4 bia", "meus agentes falharam", 5, 3),
        ]
        linhas += [
            linha("seguindo 5 caio", "agentes por todo lado", 3, 0),
            linha("marcados 6 duda", "assunto velho", 100, 99),
        ]
        linhas += [linha("bookmarks 7 eva", "como montar agentes", 10, 0)]
        (self.persona / "bruto").mkdir(exist_ok=True)
        (self.persona / "bruto/x-robo.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in linhas), encoding="utf-8"
        )

    def linhas(self, *posts):
        linhas = []
        for chave, texto, horas in posts:
            secao, numero, autor = chave.split()
            data = (AGORA - timedelta(hours=horas)).isoformat()
            base = {
                "id": f"x-robo:{secao}:{numero}",
                "fonte": "x-robo",
                "secao": secao,
                "autor": autor,
                "texto": texto,
                "data": data,
            }
            linhas.append(base | {"link": f"https://x.com/{autor}/status/{numero}", "visto_em": data})
        (self.persona / "bruto").mkdir(exist_ok=True)
        (self.persona / "bruto/x-robo.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in linhas), encoding="utf-8"
        )

    def responder(self, papel, pedido):
        self.pedidos.append(pedido)
        dados = json.loads(pedido[pedido.index('{"voz"') :])
        if papel == "revisor":
            return json.dumps(
                {
                    "pareceres": [
                        dict(chave=p["chave"], texto=True, voz=True, contribuicao=True) for p in dados["propostas"]
                    ]
                }
            )
        textos = {"reply": "quantos falharam?", "quote": "o difícil é saber onde parou", "ideia": "Onde travam?"}
        return json.dumps(
            {
                "sugestoes": [
                    dict(n=p["n"], tipo=t, texto=s, fonte=self.fonte, motivo="Tem teste próprio")
                    for p in dados["posts"]
                    for t, s in textos.items()
                ]
            }
        )

    def do_dia(self):
        return json.loads((self.persona / "robo-coleta/rascunhos/2026-12-27.json").read_text(encoding="utf-8"))

    def setUp(self):
        super().setUp()
        self.pedidos = []
        self.fonte = "https://x.com/fromvinicius/status/90"
        registro = dict(id="90", fonte="x-meu", link=self.fonte, data=AGORA.isoformat(), texto="Prova de cache")
        pasta = self.persona / "robo-coleta"
        pasta.mkdir(exist_ok=True)
        (pasta / "meus-posts.jsonl").write_text(json.dumps(registro) + "\n", encoding="utf-8")

    def test_so_post_fresco_do_sininho_que_cruza_os_assuntos_dele_vira_rascunho_na_hora(self):
        posts = [("marcados 1 ana", "agentes rodando sozinhos", 1), ("marcados 2 bia", "receita de bolo", 1)]
        posts += [("marcados 3 caio", "agentes velhos", 30), ("seguindo 4 duda", "agentes por todo lado", 1)]
        self.linhas(*posts, ("bookmarks 5 eva", "como montar agentes", 10))
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 1)
        [item] = self.do_dia()["sininho"]
        self.assertEqual(
            (item["id"], item["reply"], item["cruza"], item["modelo"]),
            ("1", "quantos falharam?", ["agentes"], neon.MODELO),
        )
        material = self.pedidos[0]
        self.assertTrue(all(fora not in material for fora in ("receita", "velhos", "por todo lado", "como montar")))
        [ideia] = self.jsonl("robo-coleta/ideias-do-sininho.jsonl")
        self.assertEqual((ideia["id"], ideia["texto"]), ("1", "Onde travam?"))
        self.assertEqual((rascunhos_x.rascunhar(self.persona, AGORA, self.fail), len(self.pedidos)), (0, 2))
        self.assertEqual(
            rascunhos_x.medianas(self.persona / "robo-coleta"), ["do post ao rascunho: mediana 60 min em 1"]
        )

    def test_teto_de_dez_por_dia_e_o_que_tem_link_arroba_ou_hashtag_e_recusado(self):
        interesse = ("bookmarks 99 eva", "como montar agentes", 10)
        self.linhas(*[(f"marcados {n} p{n}", "agentes novos", 1) for n in range(1, 9)], interesse)
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 8)
        self.linhas(*[(f"marcados {n} p{n}", "agentes novos", 1) for n in range(1, 16)], interesse)
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.responder), 2)
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)
        self.assertEqual(sum(bool(i["quote"]) for i in self.do_dia()["sininho"]), 10)
        ruins = {"n": 0, "reply": "veja https://x", "quote": "@ana isso", "ideia": "#tema"}
        self.assertEqual([sugestoes_x_checks._texto(ruins[c]) for c in ("reply", "quote", "ideia")], ["", "", ""])

    def test_o_teto_de_resposta_e_o_de_citacao_contam_separados(self):
        self.linhas(("marcados 50 ana", "agentes um", 1), ("bookmarks 9 eva", "montar agentes", 10))
        (self.persona / "robo-coleta/rascunhos").mkdir(parents=True)
        cheios = [{"reply": "ja foi", "quote": "", "id": str(n)} for n in range(10)]
        dia = {"sininho": cheios, "tentados": []}
        (self.persona / "robo-coleta/rascunhos/2026-12-27.json").write_text(json.dumps(dia), encoding="utf-8")
        rascunhos_x.rascunhar(self.persona, AGORA, self.responder)
        novo = self.do_dia()["sininho"][-1]
        self.assertEqual((novo["reply"], novo["quote"]), ("", "o difícil é saber onde parou"))

    def test_nao_serve_tira_o_autor_e_usei_passa_na_frente(self):
        self.linhas(
            ("marcados 1 ana", "agentes um", 1),
            ("marcados 2 bia", "agentes dois", 5),
            ("marcados 3 caio", "agentes três", 2),
            ("bookmarks 9 eva", "montar agentes", 10),
        )
        toques = [{"autor": "Ana", "o_que": "nao_serve"}] * 3 + [{"autor": "bia", "o_que": "usei"}]
        (self.persona / "robo-coleta").mkdir(exist_ok=True)
        (self.persona / "robo-coleta/retorno.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in toques) + "lixo\n", encoding="utf-8"
        )
        rascunhos_x.rascunhar(self.persona, AGORA, self.responder)
        self.assertEqual([i["autor"] for i in self.do_dia()["sininho"]], ["bia", "caio"])

    def test_de_madrugada_guarda_calado_e_as_oito_sai_um_aviso_so(self):
        self.linhas(
            ("marcados 1 ana", "agentes um", 1),
            ("marcados 2 bia", "agentes dois", 2),
            ("bookmarks 9 eva", "montar agentes", 10),
        )
        madrugada = AGORA.replace(hour=9, minute=0)
        rascunhos_x.rascunhar(self.persona, madrugada, self.responder)
        self.assertEqual(rascunhos_x.avisar(self.persona, madrugada), 0)
        self.assertFalse((self.persona / "robo-coleta/aviso.json").exists())
        oito = AGORA.replace(hour=11, minute=0)
        self.assertEqual(
            (rascunhos_x.avisar(self.persona, oito), rascunhos_x.avisar(self.persona, oito + timedelta(minutes=10))),
            (2, 0),
        )
        aviso = json.loads((self.persona / "robo-coleta/aviso.json").read_text(encoding="utf-8"))
        self.assertEqual((sorted(aviso["ids"]), aviso["quando"]), (["1", "2"], oito.isoformat()))
        self.assertEqual(rascunhos_x.avisar(self.persona, oito + timedelta(days=2)), 0)

    def test_falha_nao_marca_tentativa_mas_resposta_valida_vazia_marca(self):
        self.linhas(("marcados 1 ana", "agentes um", 1), ("bookmarks 9 eva", "montar agentes", 10))

        def cair(*_):
            raise OSError("teto")

        self.assertRaises(OSError, rascunhos_x.rascunhar, self.persona, AGORA, cair)
        self.assertRaises(ValueError, rascunhos_x.rascunhar, self.persona, AGORA, lambda *_: "sem json")
        self.assertFalse((self.persona / "robo-coleta/rascunhos").exists())
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, lambda *_: '{"sugestoes":[]}'), 0)
        self.assertEqual(rascunhos_x.rascunhar(self.persona, AGORA, self.fail), 0)

    def test_sininho_rascunha_na_mesma_visita_sem_ferramentas_e_falha_do_modelo_nao_para(self):
        self.linhas(("marcados 1 ana", "agentes um", 1), ("bookmarks 9 eva", "montar agentes", 10))
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA + timedelta(days=2))
        with (
            mock.patch("scripts.agy_contas.espera", return_value=None),
            mock.patch.object(neon, "perguntar", side_effect=neon.SemCotaAgora("teto")) as neon_falso,
        ):
            self.assertEqual(rotina_vps.sininho(self.persona, self.mundo(Aba()), self.fail, lambda: 0.0), "ok")
        self.assertFalse((self.persona / "robo-coleta/PARADO").exists())
        self.assertEqual(neon_falso.call_count, 1)
        self.modelo.assert_not_called()


class Campos(unittest.TestCase):
    def post(self, **troca):
        return refs_x_campos.post(bruto(12345, **troca), "Ana", "2026-12-27T09:30:00+00:00")

    def test_numero_que_a_pagina_nao_mostra_fica_nulo(self):
        achados = self.post(metricas="12 replies, 1,234 likes, 9 bookmarks, 12,345 views")["numeros"]
        self.assertEqual(
            achados, {"respostas": 12, "reposts": None, "curtidas": 1234, "salvos": 9, "visualizacoes": 12345}
        )
        self.assertEqual(self.post(metricas="3 respostas, 2 reposts, 1 curtida")["numeros"]["respostas"], 3)
        self.assertEqual(
            (refs_x_campos.numero("12,3 mil Seguidores"), refs_x_campos.numero("1.2M"), refs_x_campos.numero("")),
            (12300, 1200000, None),
        )

    def test_texto_quebrado_cortado_e_formatos(self):
        item = self.post(texto="1/ primeiro\n\nsegundo bloco", cortado=True)
        self.assertEqual(
            (item["texto"], item["texto_inteiro"], item["formato"]), ("1/ primeiro\n\nsegundo bloco", False, "thread")
        )
        self.assertEqual(item["thread"], {"parte": 1, "primeira": "https://x.com/ana/status/12345"})
        casos = {
            "artigo": {"artigo": "Título"},
            "enquete": {"enquete": True},
            "video": {"video": True, "duracao": "1:05"},
            "texto": {},
        }
        casos |= {
            "imagem": {"alts": ["Image"]},
            "citacao": {"citado": {"autor": "@b", "texto": "x"}},
            "cartao-de-link": {"cartao": True},
        }
        for formato, troca in casos.items():
            self.assertEqual(self.post(**troca)["formato"], formato)

    def test_endereco_estranho_nao_entra(self):
        self.assertIsNone(refs_x_campos.post(bruto(1, link='/a"]/status/12345'), "a", ""))


ARTIGO = """<article data-testid="tweet">
<div data-testid="socialContext">Pinned</div>
<div data-testid="User-Name"><a href="/ana"><span>Ana</span></a><a href="/ana/status/12345"><time datetime="2026-12-20T10:00:00.000Z">Dec 20</time></a></div>
<div data-testid="tweetText"><span>linha um
linha dois </span><img alt="🙂"><br><a href="/x">@outro</a></div>
<a data-testid="tweet-text-show-more-link">Show more</a>
<div data-testid="tweetPhoto"><img alt="um gráfico"></div>
<div role="link"><div data-testid="User-Name"><span>Bia</span><span>@bia</span></div><div data-testid="tweetText">citado</div>
<div data-testid="tweetPhoto"><img alt="do citado"></div></div>
<div role="group" aria-label="2 replies, 30 likes"></div></article>"""
PERFIL = f"""<nav><a data-testid="AppTabBar_Profile_Link" href="/fromvinicius">Profile</a></nav>
<div data-testid="UserDescription">rate limit na bio</div><a href="/ana/verified_followers">1,234 Followers</a>{ARTIGO}"""
ESTREITA = """<button data-testid="SideNav_AccountSwitcher_Button"><div data-testid="UserAvatar-Container-fromvinicius"></div></button>
<div role="dialog">termos novos</div>"""

NOVO = """<nav aria-label="Primary"><a aria-label="Profile" href="/fromvinicius">Profile</a></nav><aside>rate limit nos assuntos</aside><main>
<article><span dir="auto">New post notifications for <a href="/ana">Ana</a></span></article>
<article role="none"><div><span>Pinned</span></div><a href="/ana"><span dir="ltr">@ana</span></a><a href="/ana/status/2003600000000000000">3h</a>
<div dir="auto" lang="en"><span>linha um\n\nlinha dois</span><button type="button">Show more</button></div>
<a aria-label="Image" href="/ana/status/2003600000000000000/photo/1"><img alt="um gráfico"></a>
<div role="link"><a href="/bia/status/2003500000000000000"></a><article><span dir="ltr">@bia</span><span>12h</span><a href="/bia/status/2003500000000000000/photo/1"><img alt="do citado"></a><div dir="auto" lang="en">citado</div></article></div>
<div role="group" aria-label="2 likes, 3 bookmarks"><button aria-label="0 Replies. Reply"></button><button aria-label="1,154 reposts. Repost"></button><button aria-label="2 Likes. Like"></button><button aria-label="Explain this post"></button></div></article>
<article role="none"><a href="/ana/status/2003600000000000001">4h</a><div dir="auto" lang="en">com video</div>
<div role="group" aria-label="Video"><video></video><span>04:56</span></div><div role="group" aria-label="5 replies, 172 likes"></div></article></main>"""


@unittest.skipUnless(NAVEGADOR, "sem playwright ou Chrome")
class PaginaFalsa(unittest.TestCase):
    def abrir(self, motor, corpo):
        navegador = motor.chromium.launch(executable_path=NAVEGADOR)
        aba = navegador.new_page()
        aba.route("**/*", lambda rota: rota.fulfill(body=corpo, content_type="text/html; charset=utf-8"))
        aba.goto("https://x.com/ana")
        return aba

    def test_o_extrator_le_a_arvore_sem_clicar(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as motor:
            aba = self.abrir(motor, PERFIL)
            aba.evaluate(
                "() => { window.cliques = 0; document.addEventListener('click', () => window.cliques++, true) }"
            )
            visto, achado = aba.evaluate(refs_x_pagina.PAGINA), aba.evaluate(refs_x_pagina.ARTIGOS)[0]
            cliques = aba.evaluate("() => window.cliques")
            estreita = self.abrir(motor, ESTREITA).evaluate(refs_x_pagina.PAGINA)
        item = refs_x_campos.post(achado, "ana", "")
        self.assertEqual(
            (item["texto"], item["texto_inteiro"], item["fixado"]), ("linha um\nlinha dois 🙂\n@outro", False, True)
        )
        self.assertEqual(
            (item["imagens"], item["citado"]),
            ({"quantas": 1, "alts": ["um gráfico"]}, {"autor": "@bia", "texto": "citado"}),
        )
        self.assertEqual(
            (item["numeros"]["respostas"], item["numeros"]["curtidas"], item["numeros"]["reposts"]), (2, 30, None)
        )
        self.assertEqual(
            (visto["conta"], refs_x_campos.numero(visto["seguidores"]), visto["caixa"], cliques),
            ("/fromvinicius", 1234, False, 0),
        )
        self.assertNotIn("rate limit", visto["fora"])
        self.assertEqual((estreita["conta"], estreita["caixa"]), ("/fromvinicius", True))

    def test_print_espera_a_imagem_e_nao_sai_em_branco(self):
        from playwright.sync_api import sync_playwright

        corpo = '<article><a href="/ana/status/12345">3h</a><img width="50" height="50"></article>'
        ponto = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
        with tempfile.TemporaryDirectory() as pasta, sync_playwright() as motor:
            aba = self.abrir(motor, corpo)
            aba.evaluate("fim => setTimeout(() => { document.querySelector('img').src = fim }, 700)", ponto)
            self.assertTrue(refs_x._fotografar(aba, "/ana/status/12345", Path(pasta, "prints/certa.jpg")))
            self.assertTrue(aba.evaluate("() => document.querySelector('img').naturalWidth > 0"))
            aba.evaluate("() => { document.querySelector('img').src = 'data:image/gif;base64,AAAA' }")
            with mock.patch.object(refs_x, "IMAGENS_PRONTAS", refs_x.IMAGENS_PRONTAS.replace("vez < 40", "vez < 2")):
                self.assertIsNone(refs_x._fotografar(aba, "/ana/status/12345", Path(pasta, "prints/quebrada.jpg")))

    def test_cadeado_marca_a_conta_protegida_nas_duas_paginas(self):
        from playwright.sync_api import sync_playwright

        cadeados = (
            '<svg data-testid="icon-lock"></svg>',
            '<svg aria-label="Protected account"></svg>',
            '<svg role="img" aria-label="Conta protegida"></svg>',
            "<svg><title>Protected account</title></svg>",
        )
        post = '<article><a href="/ana/status/1234{0}">3h</a>{1}<div dir="auto" lang="en">Protected account</div>{2}</article>'
        citado = f'<div role="link"><article><a href="/bia/status/99999">1h</a>{cadeados[1]}</article></div>'
        paginas = [post.format(n, cadeado, "") for n, cadeado in enumerate((*cadeados, ""))]
        with sync_playwright() as motor:
            aba = self.abrir(motor, "".join([*paginas, post.format(9, "", citado)]))
            achados = aba.evaluate(refs_x_pagina.ARTIGOS)
        self.assertEqual([a["protegido"] for a in achados], [True, True, True, True, False, False])

    def test_pagina_de_dezembro_sem_nomes_internos(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as motor:
            aba = self.abrir(motor, NOVO)
            visto, achados = aba.evaluate(refs_x_pagina.PAGINA), aba.evaluate(refs_x_pagina.ARTIGOS)
            troca = "() => { const n = document.querySelector('nav a').cloneNode(); n.href = '/outra'; document.querySelector('nav').append(n) }"
            aba.evaluate(troca)
            duas = aba.evaluate(refs_x_pagina.PAGINA)["conta"]
        self.assertEqual(
            (visto["conta"], visto["caixa"], visto["login"], duas), ("/fromvinicius", False, False, "mais de uma")
        )
        self.assertNotIn("rate limit", visto["fora"])
        aviso, item, video = (refs_x_campos.post(achado, "ana", "") for achado in achados)
        self.assertIsNone(aviso)
        self.assertEqual(
            (item["texto"], item["texto_inteiro"], item["fixado"], item["data"][:10]),
            ("linha um\n\nlinha dois", False, True, "2025-12-23"),
        )
        self.assertEqual(
            (item["imagens"], item["citado"]),
            ({"quantas": 1, "alts": ["um gráfico"]}, {"autor": "@bia", "texto": "citado"}),
        )
        self.assertEqual(
            item["numeros"], {"respostas": 0, "reposts": 1154, "curtidas": 2, "salvos": 3, "visualizacoes": None}
        )
        self.assertEqual((video["formato"], video["duracao"], video["numeros"]["curtidas"]), ("video", "04:56", 172))


if __name__ == "__main__":
    unittest.main()
