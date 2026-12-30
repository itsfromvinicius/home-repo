import json
import unittest

from scripts.poda.test_poda import Frente

REGRA = "Toda mudança de guia passa pelo teste comparativo antes de entrar."
MAPA = {
    "prefixos": {"scripts/crew": "crew"},
    "prefixos_js": {"web/calmo": ["web/calmo", "web/lib/calmo"]},
    "entradas": {
        "scripts/x": ["porta"],
        "scripts/crew": ["crew"],
        "web/calmo": ["calmo.ts"],
        "web/lib": ["porta.ts"],
    },
}


class Arquitetura(Frente):
    def setUp(self):
        super().setUp()
        self.escrever(
            {
                "scripts/freios/fronteiras.json": json.dumps(MAPA),
                "scripts/x/porta.py": "pass\n",
                "scripts/x/dentro.py": "pass\n",
                "scripts/usa.py": "from scripts.x import porta\n",
                "scripts/usa_ponto.py": "import scripts.x.porta\n",
                "scripts/outro.py": "import scripts.x.porta_extra\n",
                "scripts/crew_y.py": "pass\n",
                "docs/fonte.md": f"{REGRA}\n",
                "docs/copia.md": f"{REGRA}\nVeja [a fonte](fonte.md).\n",
            }
        )
        self.commitar()

    def arquitetura(self, *arquivos):
        return self.laudo(*arquivos, "--cenario", "arquitetura")

    def test_aponta_fronteira_e_consumidores(self):
        saida = self.arquitetura("scripts/x/porta.py", "scripts/x/dentro.py", "scripts/crew_y.py")
        self.assertIn(
            "scripts/x/porta.py: módulo scripts/x, entrada pública\n"
            "    consumidores: scripts/usa.py, scripts/usa_ponto.py\n",
            saida,
        )
        self.assertIn(
            "scripts/x/dentro.py: módulo scripts/x, não é entrada pública\n    consumidores: nenhum achado", saida
        )
        self.assertIn("scripts/crew_y.py: módulo scripts/crew, não é entrada pública", saida)

    def test_aponta_sobreposicao_e_canonica_candidata(self):
        saida = self.arquitetura("docs/copia.md")
        self.assertIn("Sobreposição (só linha igual entre guias): 1\n  docs/copia.md, docs/fonte.md: 1 linha(s)", saida)
        self.assertIn("fonte canônica: docs/fonte.md (candidata: a mais citada)", saida)
        self.assertIn("docs/copia.md: inconclusivo, o mapa", saida)

    def test_fronteira_segue_a_regra_do_freio(self):
        casos = {
            "scripts/x/sub/porta.py": "módulo scripts/x/sub, não é entrada pública",
            "scripts/x/__init__.py": "módulo scripts/x, entrada pública",
            "scripts/crew.py": "módulo scripts/crew, entrada pública",
            "scripts/solto.py": "inconclusivo, o mapa",
            "web/calmo.ts": "módulo web/calmo, entrada pública",
            "web/lib/calmo-cor.ts": "módulo web/calmo, não é entrada pública",
            "web/lib/porta.ts": "módulo web/lib, entrada pública",
            "web/lib/outro.ts": "módulo web/lib, não é entrada pública",
            "raiz.js": "inconclusivo, o mapa",
            "web/fora.py": "inconclusivo, o mapa",
        }
        self.escrever(dict.fromkeys(casos, "\n"))
        saida = self.arquitetura(*casos)
        for arquivo, fronteira in casos.items():
            with self.subTest(arquivo=arquivo):
                self.assertIn(f"  {arquivo}: {fronteira}", saida)

    def test_import_em_varias_linhas_e_consumidor(self):
        self.escrever(
            {
                "scripts/varias.py": "from scripts.x import (\n    dentro,\n    porta,\n)\n",
                "scripts/de_outro.py": "from scripts.x import (\n    dentro,\n)\nfrom scripts.y import porta\n",
                "scripts/sem_import.py": "from scripts.x import dentro\nporta = 1\n",
            }
        )
        self.git("add", "-A")
        saida = self.arquitetura("scripts/x/porta.py")
        self.assertIn("consumidores: scripts/usa.py, scripts/usa_ponto.py, scripts/varias.py\n", saida)

    def test_consumidor_do_pacote_e_quem_importa_dele(self):
        self.escrever(
            {
                "scripts/x/__init__.py": "\n",
                "scripts/do_pacote.py": "from scripts import (\n    x,\n)\n",
                "scripts/usa.py": "import scripts.x.porta\n\n\nclass A:\n    def __init__(self):\n        pass\n",
                "scripts/usa_ponto.py": "from scripts.x import porta\n",
            }
        )
        self.git("add", "-A")
        saida = self.arquitetura("scripts/x/__init__.py")
        self.assertIn("consumidores: scripts/do_pacote.py, scripts/usa_ponto.py\n", saida)

    def test_consumidor_em_fim_de_frase_fora_do_stage_e_sem_contar_a_si(self):
        self.escrever({"docs/fonte.md": f"{REGRA}\nEste é docs/fonte.md\n", "docs/b.md": "Leia docs/fonte.md.\n"})
        saida = self.arquitetura("docs/fonte.md")
        self.assertIn("consumidores: docs/b.md, docs/copia.md\n", saida)

    def test_sobreposicao_so_do_que_foi_recebido_e_repetido(self):
        outra = "Outra regra bem comprida que só existe neste par de guias."
        unica = "Uma frase bem comprida que não se repete em guia nenhum do repo."
        self.escrever({"docs/copia.md": f"{REGRA}\n{unica}\n", "docs/c.md": f"{outra}\n", "docs/d.md": f"{outra}\n"})
        self.git("add", "-A")
        self.assertIn("(só linha igual entre guias): 1\n", self.arquitetura("docs/copia.md"))

    def test_mais_citadas_empatadas_ficam_inconclusivas(self):
        self.escrever({"docs/c.md": "Veja [a cópia](copia.md) e [a fonte](fonte.md).\n"})
        self.git("add", "-A")
        self.escrever({"docs/copia.md": f"{REGRA}\n"})
        self.assertIn("fonte canônica: inconclusiva", self.arquitetura("docs/copia.md"))

    def test_empate_fica_inconclusivo(self):
        self.escrever({"docs/copia.md": f"{REGRA}\n"})
        self.assertIn("fonte canônica: inconclusiva", self.arquitetura("docs/copia.md"))

    def test_mapa_invalido_e_recusado(self):
        casos = (
            "{bad",
            "",
            "[" * 200_000,
            '{"x": ' + "9" * 5_000 + "}",
            "[]",
            "null",
            '{"entradas": []}',
            '{"prefixos": []}',
            '{"prefixos_js": null}',
            '{"prefixos": {"scripts/x": 1}}',
            '{"entradas": {"scripts/x": 1}}',
            '{"entradas": {"scripts/x": [1]}}',
            '{"prefixos_js": {"web/x": "web/x"}}',
        )
        for texto in casos:
            with self.subTest(mapa=texto[:40]):
                self.escrever({"scripts/freios/fronteiras.json": texto})
                codigo, saida, erro = self.rodar("scripts/x/porta.py", "--cenario", "arquitetura")
                self.assertEqual((2, ""), (codigo, saida))
                self.assertIn("recusado: scripts/freios/fronteiras.json: mapa inválido", erro)

    def test_mapa_com_secoes_de_menos_ou_de_mais_e_aceito(self):
        for mapa in ({}, {"entradas": {"scripts/x": []}}, {"prefixos_js": {"web/x": []}}, {"extra": 3}):
            with self.subTest(mapa=mapa):
                self.escrever({"scripts/freios/fronteiras.json": json.dumps(mapa)})
                saida = self.arquitetura("scripts/x/porta.py")
                self.assertIn("scripts/x/porta.py: módulo scripts/x, não é entrada pública", saida)

    def test_sem_mapa_a_fronteira_fica_inconclusiva(self):
        (self.raiz / "scripts/freios/fronteiras.json").unlink()
        saida = self.arquitetura("scripts/x/porta.py")
        self.assertIn("scripts/x/porta.py: inconclusivo, sem scripts/freios/fronteiras.json", saida)

    def test_cenario_de_guia_nao_traz_arquitetura(self):
        self.assertNotIn("Sobreposição", self.laudo("docs/copia.md"))


if __name__ == "__main__":
    unittest.main()
