import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.mutar.apoio_de_teste_mutar import Repo

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT_PY = "public-skills/setup-mutation-testing/assets/mutate_diff.py"
SCRIPT_JS = "public-skills/setup-mutation-testing/assets/mutate-diff.mjs"
COSMIC_FALSO = {
    "__init__": "",
    "work_db": "WorkDB = use_db = None\n",
    "work_item": "WorkerOutcome = WorkResult = None\n",
}
LER_LINHAS = (
    "import json, mutate_diff as m; print(json.dumps({k: sorted(v) for k, v in m.changed_lines('HEAD').items()}))"
)
STRYKER_FALSO = 'console.log("MUTATE " + process.argv[process.argv.indexOf("--mutate") + 1]);\n'


class NaoRastreados:
    extensao = ""

    def setUp(self):
        super().setUp()
        self.escrever("leia.md", "antes\n")
        self.commitar()
        self.escrever("leia.md", "depois\n")
        self.fora = self.pasta / "fora"
        self.fora.mkdir()

    def rodar(self, *comando):
        ambiente = {**os.environ, "PYTHONPATH": str(self.pasta), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run(comando, cwd=self.raiz, env=ambiente, capture_output=True, text=True, timeout=60)

    def ligar(self, nome, alvo):
        (self.raiz / nome).symlink_to(alvo)

    def criar_o_que_nao_e_arquivo(self):
        self.ligar("linked", self.fora)
        self.ligar(f"pasta{self.extensao}", self.fora)
        self.ligar("quebrado", self.pasta / "sumiu")
        self.ligar(f"quebrado{self.extensao}", self.pasta / "sumiu")
        self.ligar(f"circular{self.extensao}", f"circular{self.extensao}")
        self.escrever("fechado.bin", "x\n")
        (self.raiz / "fechado.bin").chmod(0)
        aninhado = self.raiz / "aninhado"
        aninhado.mkdir()
        subprocess.run(["git", "init", "-q", str(aninhado)], check=True)

    def test_so_o_que_nao_e_arquivo_nao_deixa_nada_a_mutar(self):
        self.criar_o_que_nao_e_arquivo()
        feito = self.rodar(*self.comando())
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn("Nothing to mutate", feito.stdout)

    def test_fonte_nova_ao_lado_dos_links_continua_medida(self):
        self.criar_o_que_nao_e_arquivo()
        self.escrever(f"novo{self.extensao}", "a\nb\n")
        (self.fora / "real").write_text("a\nb\nc\n", encoding="utf-8")
        self.ligar(f"atalho{self.extensao}", self.fora / "real")
        self.escrever(f"tests/caso{self.extensao}", "a\n")
        esperado = {f"novo{self.extensao}": 2, f"atalho{self.extensao}": 3}
        self.assertEqual(self.medidas(), esperado)


class EmPython(NaoRastreados, Repo):
    extensao = ".py"

    def setUp(self):
        super().setUp()
        self.escrever("mutate_diff.py", (RAIZ / SCRIPT_PY).read_text(encoding="utf-8"))
        (self.pasta / "cosmic_ray").mkdir()
        for nome, texto in COSMIC_FALSO.items():
            (self.pasta / "cosmic_ray" / f"{nome}.py").write_text(texto, encoding="utf-8")

    def comando(self):
        return sys.executable, "mutate_diff.py"

    def medidas(self):
        feito = self.rodar(sys.executable, "-c", LER_LINHAS)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        linhas = json.loads(feito.stdout)
        self.assertTrue(all(v == list(range(1, len(v) + 1)) for v in linhas.values()), linhas)
        return {nome: len(v) for nome, v in linhas.items()}


@unittest.skipUnless(shutil.which("node"), "precisa do node")
class EmJavaScript(NaoRastreados, Repo):
    extensao = ".js"

    def setUp(self):
        super().setUp()
        self.escrever(".gitignore", "node_modules/\n")
        self.escrever("node_modules/@stryker-mutator/core/bin/stryker.js", STRYKER_FALSO)
        self.escrever("mutate-diff.mjs", (RAIZ / SCRIPT_JS).read_text(encoding="utf-8"))

    def comando(self):
        return "node", "mutate-diff.mjs"

    def medidas(self):
        feito = self.rodar(*self.comando())
        self.assertEqual(feito.returncode, 0, feito.stderr)
        trechos = feito.stdout.split("MUTATE ")[1].strip().split(",")
        pares = [trecho.split(":1-") for trecho in trechos]
        return {nome: int(fim) for nome, fim in pares}


if __name__ == "__main__":
    unittest.main()
