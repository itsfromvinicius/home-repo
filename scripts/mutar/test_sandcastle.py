import os
import unittest
from pathlib import Path
from unittest import mock

from scripts.mutar import aqui, ordem, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo

RAIZ = Path(__file__).resolve().parents[2]
PASTA = ".sandcastle/agent-workflows/spec"
PROMPT = f"{PASTA}/prompt.ts"
TESTE = f"{PASTA}/prompt.test.ts"
ANTES = "export const menor = (a: number) => a;\nexport const maior = (a: number) => a;\n"
DEPOIS = "export const menor = (a: number) => a < 2;\nexport const maior = (a: number) => a > 5;\n"
CASO = (
    'import { expect, it } from "vitest";\nimport { menor } from "./prompt";\n\n'
    'it("borda", () => {\n  expect(menor(2)).toBe(false);\n  expect(menor(1)).toBe(true);\n});\n'
)
PY_ANTES = "def vale(a, b):\n    return True\n"
PY_DEPOIS = "def vale(a, b):\n    return a < b\n"
PY_CASO = (
    "import unittest\nfrom m import vale\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
    "        self.assertTrue(vale(1, 2))\n        self.assertFalse(vale(2, 2))\n"
)
CALADO = {"avisar": lambda _: None}


def morre(pedido):
    mutante = {"arquivo": pedido.arquivo, "linha": 1, "operador": "op", "codigo": "c", "mutacao": "d"}
    return 1, [mutante | {"estado": "morto"}]


class Sandcastle(Repo):
    def preparar(self, teste=CASO, python=False):
        self.escrever(".gitignore", "node_modules\n")
        self.escrever(PROMPT, ANTES)
        if teste:
            self.escrever(TESTE, teste)
        if python:
            self.escrever("m.py", PY_ANTES)
            self.escrever("test_m.py", PY_CASO)
        self.commitar()
        self.escrever(PROMPT, DEPOIS)
        if python:
            self.escrever("m.py", PY_DEPOIS)

    def vitest_falso(self):
        programa = self.raiz / ".sandcastle/node_modules/.bin/vitest"
        self.escrever(
            ".sandcastle/node_modules/.bin/vitest",
            '#!/bin/sh\necho "$@ medida=${FABRICA_MEDIDA-} actions=${GITHUB_ACTIONS-}" > "$VISTO"\n',
        )
        programa.chmod(0o755)
        return self.pasta / "visto"

    def ligar_dependencias(self):
        for pasta in (".sandcastle/node_modules", "scripts/mutar/node_modules"):
            alvo = self.raiz / pasta
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.symlink_to(RAIZ / pasta)

    def test_so_o_teste_do_sandcastle_entra_entre_as_pastas_ocultas(self):
        self.preparar()
        fora = [
            ".agents/a.test.ts",
            ".sandcastle/.oculta/b.test.ts",
            "apoio/.sandcastle/c.test.ts",
            ".sandcastle/d.py",
            ".zeta/e.test.ts",
        ]
        with mock.patch.object(aqui.ligados, "testes_ligados", return_value={PROMPT: [TESTE, *fora]}):
            dados, _ = aqui.planejar(self.raiz, "HEAD")
        self.assertEqual(dados["arquivos"][0]["testes"], [TESTE])
        self.assertEqual(dados["problemas"], [])

    def test_os_testes_de_la_rodam_no_vitest_de_la_sem_escrever_nas_dependencias(self):
        self.preparar()
        visto = self.vitest_falso()
        ambiente = {"VISTO": str(visto), "FABRICA_MEDIDA": "x", "GITHUB_ACTIONS": "true"}
        with mock.patch.dict(os.environ, ambiente):
            dados = aqui.rodar(self.raiz, "HEAD", morre, aqui.Limites(processos=1, **CALADO))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(
            visto.read_text(encoding="utf-8").strip(),
            "run --root .sandcastle --bail 1 --no-cache --fsModuleCache=false "
            "agent-workflows/spec/prompt.test.ts medida= actions=",
        )

    def test_parte_sem_teste_nao_impede_a_outra_e_o_total_reprova(self):
        self.preparar(teste=None, python=True)
        dados = aqui.rodar(self.raiz, "HEAD", morre, aqui.Limites(processos=1, **CALADO))
        saida = relatorio.texto(dados)
        self.assertEqual([(i["nas_linhas"], i["medido"]) for i in dados["arquivos"]], [(0, False), (1, True)])
        self.assertEqual([m["arquivo"] for m in dados["mutantes"]], ["m.py"])
        self.assertIn("Nota parcial: 1 de 1 mortos", saida)
        self.assertIn("Nota Python: 1 de 1 mortos (100%)\n", saida)
        self.assertIn(f"Nota JS/TS: não medida em {PROMPT}", saida)
        self.assertIn(f"REPROVADO: nenhum teste importa o código mudado em {PROMPT}", saida)
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_so_o_teste_ponto_test_de_la_vai_ao_vitest(self):
        script = ".sandcastle/update-branch/test_update-branch.ts"
        comandos = ordem.comandos_js(["web/a.test.mjs", script, TESTE])
        self.assertEqual(comandos[0], ["node", "--test", "web/a.test.mjs", script])
        self.assertEqual(comandos[1][-1], "agent-workflows/spec/prompt.test.ts")
        self.assertEqual(len(comandos), 2)
        self.assertEqual(ordem.comandos_js([]), [])

    def test_nota_da_parte_conta_o_vivo_e_diz_o_que_faltou(self):
        def item(arquivo, medido):
            return {"arquivo": arquivo, "linhas": [(1, 1)], "testes": [], "medido": medido}

        def mutante(arquivo, estado):
            return {"arquivo": arquivo, "linha": 1, "operador": "op", "codigo": "c", "mutacao": "d", "estado": estado}

        dados = {"base": "b", "segundos": 0, "problemas": [], "avisos": [], "nao_conferidos": []}
        dados["arquivos"] = [item("a.ts", True), item("b.ts", False), item("m.py", True)]
        dados["mutantes"] = [mutante("a.ts", "morto"), mutante("a.ts", "vivo"), mutante("a.ts", "invalido")]
        saida = relatorio.texto(dados)
        self.assertIn(
            "Nota Python: nenhum mutante testado\nNota JS/TS: 1 de 2 mortos (50%), não medida em b.ts\n", saida
        )
        dados["arquivos"] = [item("a.ts", True), item("m.py", True)]
        dados["mutantes"] = [mutante("a.ts", "aceito"), mutante("m.py", "morto")]
        saida = relatorio.texto(dados)
        self.assertIn("\nNota: 1 de 2 mortos", saida)
        self.assertIn("Nota JS/TS: 0 de 1 mortos (0%)\n", saida)
        dados["arquivos"] = [item("m.py", True)]
        self.assertNotIn("Nota Python", relatorio.texto(dados))

    @unittest.skipUnless(
        (RAIZ / ".sandcastle/node_modules/.bin/vitest").exists()
        and (RAIZ / "scripts/mutar/node_modules/.bin/stryker").exists(),
        "Vitest ou Stryker não instalados",
    )
    def test_stryker_mata_o_coberto_deixa_vivo_o_outro_e_da_as_duas_notas(self):
        self.preparar(python=True)
        self.ligar_dependencias()

        def motor(pedido):
            return morre(pedido) if pedido.arquivo == "m.py" else aqui.motor(pedido)

        dados = aqui.rodar(self.raiz, "HEAD", motor, aqui.Limites(processos=1, **CALADO))
        self.assertEqual(dados["problemas"], [])
        estados = {(m["linha"], m["estado"]) for m in dados["mutantes"] if m["arquivo"] == PROMPT}
        self.assertEqual(estados, {(1, "morto"), (2, "vivo")})
        saida = relatorio.texto(dados)
        self.assertIn("Nota Python: 1 de 1 mortos (100%)", saida)
        self.assertRegex(saida, r"Nota JS/TS: [1-9]\d* de [1-9]\d* mortos")


if __name__ == "__main__":
    unittest.main()
