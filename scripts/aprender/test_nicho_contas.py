import contextlib
import io
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from scripts.aprender import nicho


def _cru(numero, autor="a", curtidas=10, **mais):
    horas = mais.pop("horas", 12)
    return {
        "id": str(numero),
        "perfil": autor,
        "texto": "texto",
        "data": "2026-12-25T00:00:00Z",
        "lido_em": f"2026-12-25T{horas:02d}:00:00Z",
        "formato": "texto",
        "link": f"https://x.com/{autor}/status/{numero}",
        "numeros": {"curtidas": curtidas},
    } | mais


def _medido(numero, x, **mais):
    campos = {"texto": "curto", "formato": "artigo", "autor": "a"} | mais
    return _cru(numero, **campos) | {"x": x, "maduro": x is not None}


class Pasta(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    def gravar(self, nome, *linhas):
        arquivo = self.pasta / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(
            "\n".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in linhas), encoding="utf-8"
        )


class LeituraTest(Pasta):
    def test_linha_ruim_e_pulada_e_separador_unicode_fica_no_texto(self):
        self.gravar("a.jsonl", "quebrada", {"t": "um dois"}, "", {"t": 2})
        self.assertEqual(nicho._linhas(self.pasta / "a.jsonl"), [{"t": "um dois"}, {"t": 2}])
        self.assertEqual(nicho._linhas(self.pasta / "nada.jsonl"), [])

    def test_limpo_e_tem(self):
        self.assertEqual(nicho._limpo("  Here’s\n\n HOW "), "here's how")
        self.assertTrue(nicho._tem("ship", "we ship."))
        self.assertFalse(nicho._tem("ship", "shipping"))
        self.assertFalse(nicho._tem("ship", "worship"))
        self.assertTrue(nicho._tem("a.b", "a.b"))
        self.assertFalse(nicho._tem("a.b", "axb"))

    def test_so_entra_post_completo_e_o_primeiro_vale(self):
        sem = [{k: v for k, v in _cru(f"sem-{c}").items() if k != c} for c in ("perfil", "lido_em", "texto", "data")]
        self.gravar(
            "referencias-x/posts.jsonl",
            _cru(1, secao="bookmarks"),
            _cru(2, repost=True),
            *sem,
            _cru(3, texto="primeiro"),
            _cru(3, texto="segundo"),
            _cru(4, horas=11),
            _cru(5, fixado=True),
            _cru(7, horas=13),
        )
        self.gravar("bruto/x-robo.jsonl", _cru(6, autor=None) | {"autor": "b"})
        posts = nicho.ler_posts(self.pasta)
        self.assertEqual(
            [(p["id"], p["perfil"], p["maduro"]) for p in posts],
            [("3", "a", True), ("4", "a", False), ("5", "a", False), ("7", "a", True), ("6", "b", True)],
        )
        self.assertEqual(posts[0]["texto"], "primeiro")

    def test_normal_pede_cinco_maduros_com_curtidas(self):
        def posts(autor, valores, **mais):
            return [_cru(f"{autor}{i}", autor, curtidas=v) | {"maduro": True} | mais for i, v in enumerate(valores)]

        cinco = posts("a", [10, 20, 30, 40, 90])
        verde = posts("a", [60])[0] | {"maduro": False}
        sem_numero = posts("a", ["muitas"])[0]
        quatro = posts("b", [1, 1, 1, 1])
        zerados = posts("c", [0, 0, 0, 0, 0])
        baixos = posts("d", [1] * 6)
        todos = nicho.medir([*cinco, verde, sem_numero, *quatro, *zerados, *baixos])
        self.assertEqual([p["x"] for p in todos[:5]], [10 / 30, 20 / 30, 1.0, 40 / 30, 3.0])
        self.assertEqual({p["x"] for p in todos[5:16]}, {None})
        self.assertEqual({p["x"] for p in todos[16:]}, {1.0})


class ExpressoesTest(unittest.TestCase):
    def test_palavra_sozinha(self):
        for palavra, vale in (("sol", True), ("ai", False), ("the", False), ("2026", False), ("x1y", True)):
            self.assertEqual(nicho._vale([palavra]), vale, palavra)

    def test_grupo_de_palavras(self):
        self.assertTrue(nicho._vale(["agent", "loop"]))
        self.assertTrue(nicho._vale(["agent", "the", "loop"]))
        self.assertFalse(nicho._vale(["of", "the"]))
        self.assertFalse(nicho._vale(["the", "loop"]))
        self.assertFalse(nicho._vale(["agent", "my"]))

    def test_links_mencoes_e_pontuacao_separam(self):
        achadas = nicho._expressoes("Zig rocks https://x.com/abc @fulano #tag Nim|Go’s won't")
        self.assertEqual(achadas, {"zig", "rocks", "zig rocks", "nim", "go's", "won't", "go's won't"})

    def test_ate_quatro_palavras(self):
        achadas = nicho._expressoes("um1 dois tres quatro cinco")
        self.assertIn("um1 dois tres quatro", achadas)
        self.assertIn("dois tres quatro cinco", achadas)
        self.assertNotIn("um1 dois tres quatro cinco", achadas)
        self.assertEqual(len(achadas), 5 + 4 + 3 + 2)


class RepetidasTest(unittest.TestCase):
    def posts(self, *textos):
        return [{"id": str(i), "perfil": autor, "texto": texto} for i, (autor, texto) in enumerate(textos)]

    def test_tres_contas_e_pedaco_contido_some(self):
        achadas = nicho.repetidas(self.posts(("a", "agent loop"), ("b", "agent loop"), ("c", "agent loop")))
        self.assertEqual(list(achadas), ["agent loop"])
        self.assertEqual(nicho.repetidas(self.posts(("a", "nim"), ("b", "nim"), ("b", "nim"))), {})

    def test_pedaco_com_mais_posts_fica_e_vem_antes(self):
        achadas = nicho.repetidas(
            self.posts(("a", "agent loop"), ("b", "agent loop"), ("c", "agent loop"), ("c", "agent"))
        )
        self.assertEqual(list(achadas), ["agent", "agent loop"])

    def test_ordem_contas_posts_nome(self):
        textos = [(a, "zeta. alfa. beta") for a in "abc"] + [("a", "beta"), ("d", "omega")]
        textos += [(a, "omega") for a in "bc"] + [("e", "omega")]
        self.assertEqual(list(nicho.repetidas(self.posts(*textos))), ["omega", "beta", "alfa", "zeta"])

    def test_bordao_que_termina_em_palavra_fraca(self):
        achadas = nicho.repetidas(self.posts(*[(a, "the future of") for a in "abc"]))
        self.assertIn("the future of", achadas)

    def test_pedaco_de_bordao_partido_em_linhas_continua(self):
        inteiro, partido = "let that sink in", "let that sink\nin"
        textos = [(a, inteiro) for a in "abc"] + [("d", f"sink in. {partido}"), ("f", partido)]
        self.assertIn("sink in", nicho.repetidas(self.posts(*textos)))

    def test_bordao_contido_continua(self):
        achadas = nicho.repetidas(self.posts(*[(a, "You’re  NOT ready today") for a in "abc"]))
        self.assertIn("not ready", " ".join(achadas))
        self.assertIn("you're not ready", achadas)
        self.assertEqual(len(achadas["you're not ready"]), 3)


class ClassificarTest(Pasta):
    def setUp(self):
        super().setUp()
        self.lotes = []

    def perguntar(self, pasta, dia, pedido):
        itens = json.loads(pedido.removeprefix(nicho.PEDIDO))
        self.assertTrue(pedido.startswith(nicho.PEDIDO))
        self.lotes.append((pasta, dia, itens, pedido))
        return "antes " + json.dumps({"itens": [{"n": i["n"], "t": "chave"} for i in itens]}) + "depois"

    def test_respostas_tortas_sao_ignoradas(self):
        itens = [{"n": n, "t": "chave"} for n in (-1, 2, 5, "0", None)]
        itens += [{"n": 0, "t": "outro"}, {"n": 0, "t": "comum"}]
        self.assertEqual(nicho._lidos(json.dumps({"itens": itens}), ["é", "b"]), {"é": "comum"})

    def test_em_lotes_guarda_e_nao_pergunta_de_novo(self):
        expressoes = [f"é{i}" for i in range(nicho.LOTE + 1)] + ["wild"]
        tipos = nicho.classificar(self.pasta, "dia", expressoes, self.perguntar)
        self.assertEqual([len(lote[2]) for lote in self.lotes], [200, 1])
        self.assertEqual(self.lotes[1][2], [{"n": 0, "e": "é200"}])
        self.assertEqual(self.lotes[0][:2], (self.pasta, "dia"))
        self.assertIn('"é0"', self.lotes[0][3])
        self.assertEqual(
            (tipos["é0"], tipos["é200"], tipos["wild"], tipos["slop"]), ("chave", "chave", "bordao", "bordao")
        )
        guardado = (self.pasta / "tipos.json").read_text(encoding="utf-8")
        self.assertTrue(guardado.startswith('{\n "é0": "chave",'))
        self.assertNotIn("wild", guardado)
        self.assertEqual(nicho.classificar(self.pasta, "dia", expressoes, self.perguntar)["é1"], "chave")
        self.assertEqual(len(self.lotes), 2)


class LinhaTest(unittest.TestCase):
    def usos(self, *valores, autores="abcdef"):
        return [_medido(i, v, autor=autores[i % len(autores)]) for i, v in enumerate(valores)]

    def test_linha_inteira(self):
        dele = [("22/12", "um nim aqui"), ("21/12", "nim"), ("22/12", "nim"), ("23/12", "nimble")]
        self.assertEqual(
            nicho._linha("nim", self.usos(None, 0.5, 3.0, 1.0), True, dele),
            "| nim | 4 | 4 | 1.00x (3) | já em post do dono de 21/12, 22/12 | "
            "https://x.com/c/status/2 https://x.com/d/status/3 |",
        )

    def test_sem_medida_e_so_link_do_x(self):
        usos = self.usos(None, None, None)
        usos[0]["link"] = "http://exemplo.test/1"
        self.assertEqual(
            nicho._linha("nim", usos, False, []), "| nim | 3 | 3 | sem medida |  | https://x.com/b/status/1 |"
        )

    def test_sem_medida_vale_zero_na_ordem(self):
        linha = nicho._linha("nim", self.usos(None, 0.5, 0.2), False, [])
        self.assertTrue(linha.endswith("https://x.com/b/status/1 https://x.com/c/status/2 |"), linha)

    def test_gasto(self):
        def gasto(expressao, contas, bordao=True):
            return "gasto" in nicho._linha(expressao, self.usos(*[1.0] * contas), bordao, [])

        self.assertTrue(gasto("frase nova", 5))
        self.assertTrue(gasto("frase nova", 6))
        self.assertFalse(gasto("frase nova", 4))
        self.assertTrue(gasto("wild", 3))
        self.assertFalse(gasto("wild", 3, bordao=False))
        self.assertFalse(gasto("frase nova", 5, bordao=False))
        linha = nicho._linha("wild", self.usos(1.0), True, [("01/12", "wild")])
        self.assertIn("| gasto (todo mundo usa); já em post do dono de 01/12 |", linha)


class PalavrasTest(unittest.TestCase):
    def test_arquivo_inteiro(self):
        posts = [_medido(i, 1.0, texto="wild nim", autor=a) for i, a in enumerate("abc")]
        posts += [_medido(3, None, texto="cooked", autor="a") | {"lido_em": "2026-12-27T00:00:00Z"}]
        achadas = {"wild": posts[:3], "nim": posts[:3], "resto": posts[:3]}
        texto = nicho.palavras(posts, achadas, {"wild": "bordao", "nim": "chave", "resto": "comum"}, [])
        links = "https://x.com/a/status/0 https://x.com/b/status/1"
        fora = ", ".join(
            f"{b} ({1 if b == 'cooked' else 3 if b == 'wild' else 0})" for b in nicho.BORDOES if b != "wild"
        )
        self.assertEqual(
            texto.split("\n"),
            [
                "# Palavras e bordões do nicho (lido até 2026-12-27, privado)",
                "",
                "Opções de gancho, na voz do dono. Nunca obrigação; nunca copiar a frase de outra pessoa; não repetir o mesmo em posts seguidos.",
                "Base: 4 posts de 3 contas. Contagem por código; só entra com 3+ contas. «x» = mediana de curtidas sobre o normal de quem escreveu; não prova que a expressão causa o resultado.",
                "«Gasto» vale só para bordão (5+ contas ou na lista fixa de batidos). Nome de produto e palavra-chave não levam a marca.",
                "",
                "## Bordões e ganchos",
                "",
                *nicho.TABELA.split("\n"),
                f"| wild | 3 | 3 | 1.00x (3) | gasto (todo mundo usa) | {links} |",
                "",
                "## Termos do nicho",
                "",
                *nicho.TABELA.split("\n"),
                f"| nim | 3 | 3 | 1.00x (3) |  | {links} |",
                "",
                "## Bordões procurados com menos de 3 contas (não recomendados; entre parênteses, contas)",
                "",
                fora,
                "",
            ],
        )


class LicaoTest(unittest.TestCase):
    def tracos(self, alto, baixo):
        posts = [_medido(1, 2.0, **alto), _medido(2, 1.9, **baixo)]
        return [
            linha for linha in nicho.licao("d", posts).split("\n") if linha.startswith("- ") and "http" not in linha
        ]

    def so(self, nome):
        return [f"- {nome}: 1 de 1 altos, contra 1 de 2 no dia"]

    def test_cada_traco(self):
        nada = ["- nada se destacou"]
        for nome, formato in (
            ("é citação de outro post", "citacao"),
            ("tem imagem", "imagem"),
            ("é só texto", "texto"),
        ):
            for outro in ("artigo", "video"):
                self.assertEqual(self.tracos({"formato": formato}, {"formato": outro}), self.so(nome))
                self.assertEqual(self.tracos({"formato": outro}, {"formato": outro}), nada)
        for formato in ("citacao", "imagem", "texto"):
            self.assertEqual(self.tracos({"formato": "artigo"}, {"formato": formato}), nada)
        numero = self.so("tem número na primeira linha")
        self.assertEqual(self.tracos({"texto": "7 x"}, {}), numero)
        self.assertEqual(self.tracos({"texto": "x\n7"}, {"texto": "x\ny"}), nada)
        tamanho = self.so("tem 101 a 200 letras")
        for letras, dentro in ((100, False), (101, True), (200, True), (201, False)):
            self.assertEqual(self.tracos({"texto": "a" * letras}, {}), tamanho if dentro else nada, letras)
        self.assertEqual(self.tracos({"texto": "a\nb"}, {"texto": "ab\n"}), self.so("tem mais de uma linha"))

    def test_dois_tracos_de_maior_sobra(self):
        posts = [_medido(i, 5.0, formato="imagem", texto="7\nb") for i in range(2)]
        posts += [_medido(2, 1.0, formato="imagem"), _medido(3, 1.0, texto="7 a"), _medido(4, 1.0, texto="7 b")]
        posts += [_medido(5, 1.0)]
        self.assertEqual(
            nicho.licao("d", posts).split("\n")[3:6],
            [
                "- tem mais de uma linha: 2 de 2 altos, contra 2 de 6 no dia",
                "- tem imagem: 2 de 2 altos, contra 3 de 6 no dia",
                "",
            ],
        )

    def test_ordem_pela_sobra_sobre_o_resto(self):
        posts = [_medido(0, 5.0, formato="texto", texto="7"), _medido(1, 5.0, formato="texto")]
        posts += [_medido(i, 1.0, formato="texto") for i in (2, 3, 4)] + [_medido(5, 1.0)]
        self.assertEqual(
            nicho.licao("d", posts).split("\n")[3:5],
            [
                "- tem número na primeira linha: 1 de 2 altos, contra 1 de 6 no dia",
                "- é só texto: 2 de 2 altos, contra 5 de 6 no dia",
            ],
        )

    def test_texto_inteiro_com_tres_links_dos_mais_altos(self):
        posts = [_medido(i, x) for i, x in enumerate((2.0, 9.0, None, 3.0, 4.0, 1.0))]
        self.assertEqual(
            nicho.licao("2026-12-26", posts),
            "# Lição do que foi lido em 2026-12-26 (pista, não regra)\n\n"
            "6 posts, 5 medidos, 4 com 2x ou mais o normal de quem escreveu. O que mais aparece nos altos:\n"
            "- nada se destacou\n\nOs mais acima do normal (para olhar, não copiar):\n"
            "- https://x.com/a/status/1\n- https://x.com/a/status/4\n- https://x.com/a/status/3\n",
        )

    def test_sem_nenhum_alto(self):
        texto = nicho.licao("d", [_medido(1, 1.0, formato="imagem"), _medido(2, None)])
        self.assertIn("2 posts, 1 medidos, 0 com", texto)
        self.assertIn("- nada se destacou", texto)
        self.assertIn("- nada se destacou", nicho.licao("d", [_medido(1, None)]))


class RodarTest(Pasta):
    def perguntar(self, pasta, dia, pedido):
        self.dias.append(dia)
        itens = json.loads(pedido.removeprefix(nicho.PEDIDO))
        tipos = {"nim": "chave", "zig": "chave", "velho": "bordao"}
        return json.dumps({"itens": [{"n": i["n"], "t": tipos.get(i["e"], "comum")} for i in itens]})

    def test_de_ponta_a_ponta(self):
        self.dias = []
        posts = [_cru(i, a, texto="nim. zig. velho") for i, a in enumerate("abc")]
        posts[2]["lido_em"] = "2026-12-26T12:00:00Z"
        self.gravar("referencias-x/posts.jsonl", *posts)
        self.gravar(
            "posts/saiu.jsonl",
            {"rede": "x", "quando": "2026-12-20", "chave": "NIM"},
            {"rede": "x", "quando": "2026-12-26T08:00:00Z", "chave": "nim"},
            {"rede": "x", "quando": "2026-12-19T23:00:00Z", "chave": "zig"},
            {"rede": "w", "quando": "2026-12-26T00:00:00Z", "chave": "zig"},
            {"rede": "a", "quando": "2026-12-26T00:00:00Z", "chave": "zig"},
            {"quando": "2026-12-26T00:00:00Z", "chave": "zig"},
        )
        resultado = nicho.rodar(self.pasta, datetime(2026, 12, 27, tzinfo=UTC), self.perguntar)
        self.assertEqual(resultado, {"posts": 3, "contas": 3, "dias": 2, "bordao": 1, "chave": 2})
        self.assertEqual(self.dias, ["2026-12-27"])
        texto = (self.pasta / "nicho/palavras-do-nicho.md").read_text(encoding="utf-8")
        self.assertEqual(texto, (self.pasta / "posts/palavras-do-nicho.md").read_text(encoding="utf-8"))
        linhas = {linha.split(" | ")[0]: linha for linha in texto.split("\n") if linha.startswith("| ")}
        self.assertIn("já em post do dono de 20/12, 26/12 |", linhas["| nim"])
        self.assertNotIn("já em post", linhas["| zig"])
        self.assertIn("2 posts, 0 medidos", (self.pasta / "nicho/licao-2026-12-25.md").read_text(encoding="utf-8"))
        self.assertIn("1 posts", (self.pasta / "nicho/licao-2026-12-26.md").read_text(encoding="utf-8"))

    def test_sem_posts_nao_cria_nada(self):
        self.assertEqual(nicho.rodar(self.pasta, datetime(2026, 12, 27, tzinfo=UTC), None), {"posts": 0})
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_main_usa_a_pasta_pedida_e_a_padrao(self):
        for argumentos, pasta in ((["--pasta", str(self.pasta)], self.pasta), ([], nicho.PERSONA)):
            saida = io.StringIO()
            with (
                mock.patch.object(nicho, "rodar", return_value={"posts": 7}) as rodar,
                contextlib.redirect_stdout(saida),
            ):
                self.assertEqual(nicho.main(argumentos), 0)
            self.assertEqual(rodar.call_args.args[0], pasta)
            self.assertEqual(rodar.call_args.args[1].tzinfo, UTC)
            self.assertEqual(saida.getvalue(), "{'posts': 7}\n")


if __name__ == "__main__":
    unittest.main()
