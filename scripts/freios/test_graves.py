import ast
import unittest
from pathlib import Path

from scripts.freios.graves import grave

RAIZ = Path(__file__).resolve().parents[2]


def dependencias(nome):
    arvore = ast.parse((RAIZ / nome).read_text(encoding="utf-8"))
    for no in ast.walk(arvore):
        if not isinstance(no, (ast.Import, ast.ImportFrom)):
            continue
        modulo = getattr(no, "module", "") or ""
        for item in no.names:
            caminho = ".".join(filter(None, (modulo, item.name))).replace(".", "/")
            if caminho.startswith(("scripts/aprender/", "scripts/coletor/")):
                yield caminho + ".py" if (RAIZ / (caminho + ".py")).is_file() else modulo.replace(".", "/") + ".py"


class Graves(unittest.TestCase):
    def test_importacoes_da_trava(self):
        fila = {"scripts/aprender/vazamento.py", "scripts/aprender/apoio_vazamento.py"}
        vistos = set()
        while fila:
            nome = fila.pop()
            vistos.add(nome)
            with self.subTest(nome=nome):
                self.assertTrue(grave([nome]))
            fila.update(set(dependencias(nome)) - vistos)

    def test_decisao_e_escrita(self):
        for nome in (
            "passo.py",
            "laco.py",
            "porteiro.py",
            "entrada.py",
            "atualiza_pr.py",
            "apoio_atualiza_pr.py",
            "registro_do_revisor.py",
            "porta.py",
            "porta_crew.py",
            "ligar.py",
            "ligar_agente.py",
            "blindar.sh",
            "claude-gerenciado.json",
            "chamada.yml",
            "chamada-agente.yml",
            "lista.json",
            "fila.py",
            "achado.py",
            "atualiza_git.py",
        ):
            self.assertTrue(grave(["scripts/fabrica/" + nome]), nome)
        for nome in (
            "ensaio.py",
            "medicao.py",
            "novo.py",
            "__main__.py",
            "passo_do_mapa.py",
            "meta.py",
            "fila_extra.py",
        ):
            self.assertFalse(grave(["scripts/fabrica/" + nome]), nome)

    def test_excecoes(self):
        for nome in (
            "scripts/freios/test_graves.py",
            "scripts/posts_x/LEIAME.md",
            ".sandcastle/agent-workflows/implement/implement.test.ts",
            "scripts/crew_filtro.py",
            "scripts/crew_ciclo_recursos.py",
            "scripts/crew_cota.py",
        ):
            self.assertFalse(grave([nome]), nome)
        for nome in (
            ".github/workflows/test_x.yml",
            ".githooks/test_x",
            ".github/actions/a.test.ts",
            ".github/workflows/x.md",
            "scripts/crew_mesclar.py",
            ".pi/extensions/crew-trava.ts",
        ):
            self.assertTrue(grave([nome]), nome)
        self.assertTrue(grave(["scripts/freios/test_graves.py", "scripts/aprender/vazamento.py"]))
        self.assertTrue(grave([]))
