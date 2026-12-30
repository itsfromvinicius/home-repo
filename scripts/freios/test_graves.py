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
            if caminho.startswith(("scripts/aprender/", "scripts/coletor/", "scripts/fabrica/")):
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

    def test_permissoes_do_porteiro_e_entrada(self):
        for arquivo in ("porteiro.py", "entrada.py"):
            imports = set(dependencias("scripts/fabrica/" + arquivo))
            self.assertIn("scripts/fabrica/agente.py", imports)
            for nome in imports:
                self.assertTrue(grave([nome]), nome)

    def test_decisao_e_escrita(self):
        for nome in (
            "scripts/fabrica/passo.py",
            "scripts/fabrica/laco.py",
            "scripts/fabrica/porteiro.py",
            "scripts/fabrica/entrada.py",
            "scripts/fabrica/atualiza_pr.py",
            "scripts/fabrica/apoio_atualiza_pr.py",
            "scripts/fabrica/registro_do_revisor.py",
            "scripts/fabrica/porta.py",
            "scripts/fabrica/porta_crew.py",
            "scripts/fabrica/ligar.py",
            "scripts/fabrica/ligar_agente.py",
            "scripts/fabrica/blindar.sh",
            "scripts/fabrica/claude-gerenciado.json",
            "scripts/fabrica/chamada.yml",
            "scripts/fabrica/chamada-agente.yml",
            "scripts/fabrica/lista.json",
            "scripts/fabrica/fila.py",
            "scripts/fabrica/achado.py",
            "scripts/fabrica/atualiza_git.py",
        ):
            self.assertTrue(grave([nome]), nome)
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
