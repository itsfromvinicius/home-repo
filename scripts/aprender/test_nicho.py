import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from scripts.aprender import nicho


def _post(numero, perfil, texto, curtidas=10, **mais):
    return {
        "id": str(numero),
        "perfil": perfil,
        "texto": texto,
        "data": "2026-12-25T00:00:00Z",
        "lido_em": "2026-12-26T00:00:00Z",
        "formato": "texto",
        "link": f"https://x.com/{perfil}/status/{numero}",
        "numeros": {"curtidas": curtidas},
    } | mais


def _persona(pasta, perfis, robo=()):
    for nome, registros in (("referencias-x/posts.jsonl", perfis), ("bruto/x-robo.jsonl", robo)):
        (pasta / nome).parent.mkdir(parents=True, exist_ok=True)
        (pasta / nome).write_text("".join(json.dumps(r) + "\n" for r in registros), encoding="utf-8")


class NichoTest(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)
        self.pedidos = []

    def perguntar(self, _pasta, _dia, pedido):
        self.pedidos.append(pedido)
        itens = json.loads(pedido[len(nicho.PEDIDO) :])
        return json.dumps({"itens": [{"n": i["n"], "t": "chave" if i["e"] == "opus" else "comum"} for i in itens]})

    def rodar(self):
        return nicho.rodar(self.pasta, datetime(2026, 12, 27, tzinfo=UTC), self.perguntar)

    def test_gasto_so_marca_bordao_e_modelo_nao_repete_expressao(self):
        _persona(self.pasta, [_post(n, f"p{n}", "opus. wild") for n in range(5)])
        self.rodar()
        self.rodar()
        linhas = (self.pasta / "posts/palavras-do-nicho.md").read_text(encoding="utf-8").split("\n")
        self.assertIn("gasto", next(linha for linha in linhas if linha.startswith("| wild ")))
        self.assertNotIn("gasto", next(linha for linha in linhas if linha.startswith("| opus ")))
        self.assertEqual(len(self.pedidos), 1)

    def test_duas_contas_nao_bastam(self):
        _persona(self.pasta, [_post(n, f"p{n % 2}", "opus") for n in range(6)])
        self.assertEqual(self.rodar()["chave"], 0)

    def test_leitura_do_robo_entra_e_bookmark_nao(self):
        robo = [
            {
                **_post(n, "x", "opus"),
                "perfil": None,
                "autor": f"a{n}",
                "secao": secao,
                "visto_em": "2026-12-27T00:00:00Z",
                "lido_em": None,
            }
            for n, secao in enumerate(("seguindo", "bookmarks"))
        ]
        _persona(self.pasta, [], robo)
        self.assertEqual(self.rodar()["posts"], 1)
        self.assertTrue((self.pasta / "nicho/licao-2026-12-27.md").exists())


if __name__ == "__main__":
    unittest.main()
