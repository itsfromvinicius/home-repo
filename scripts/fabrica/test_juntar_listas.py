import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore

ITENS = 'NOMES = [\n    "um",\n]\n'
REGRAS = "# Regras\n\n- Teste antes.\n"


class Listas(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.mkdir(Path(pasta) / "pr")
        os.chdir(Path(pasta) / "pr")
        self.saida = Path(pasta) / "saida"
        arvore.git("init", "-q", "-b", "main")

    def commit(self, arquivos):
        for nome, texto in arquivos.items():
            Path(nome).parent.mkdir(parents=True, exist_ok=True)
            Path(nome).write_text(texto, encoding="utf-8")
        arvore.git("add", "-A")
        arvore.git("commit", "-qm", "commit", env={**os.environ, **arvore.IDENTIDADE})
        return arvore.git("rev-parse", "HEAD")

    def juntar(self, antes, principal, ramo):
        self.commit(antes)
        arvore.git("checkout", "-qb", "ramo")
        head = self.commit(ramo)
        arvore.git("checkout", "-q", "main")
        base = self.commit(principal)
        arvore.git("checkout", "-q", "ramo")
        ambiente = {"HEAD_SHA": head, "BASE_SHA": base, "BASE_REF": "main", "BRANCH": "ramo"}
        ambiente |= {"OUTPUT_DIR": str(self.saida), "FABRICA_ATUALIZA": "tudo"}
        with patch.dict(os.environ, ambiente):
            return head, base, arvore.iniciar()

    def juntou(self, nome, antes, principal, ramo):
        head, base, estado = self.juntar({nome: antes}, {nome: principal}, {nome: ramo})
        self.assertIsNone(estado)
        self.assertEqual(f"{head} {base}", arvore.git("show", "-s", "--format=%P", "HEAD"))
        self.assertEqual("true", (self.saida / "should_push.txt").read_text())
        self.assertIn("por script", (self.saida / "comment.md").read_text(encoding="utf-8"))
        return Path(nome).read_text(encoding="utf-8")

    def recusou(self, nome, antes, principal, ramo):
        _, _, estado = self.juntar({nome: antes}, {nome: principal}, {nome: ramo})
        self.assertIsNotNone(estado)
        self.assertEqual([nome], estado["conflitos"])
        self.assertIn("<<<<<<<", Path(nome).read_text(encoding="utf-8"))


class SoAcrescentaram(Listas):
    def test_lista_do_codigo_fica_com_os_itens_dos_dois(self):
        texto = self.juntou(
            "scripts/nomes.py",
            ITENS,
            'NOMES = [\n    "um",\n    "principal",\n]\n',
            'NOMES = [\n    "um",\n    "pr",\n]\n',
        )
        self.assertEqual('NOMES = [\n    "um",\n    "principal",\n    "pr",\n]\n', texto)

    def test_lista_de_documento(self):
        antes = "# Índice\n\n- um\n"
        texto = self.juntou("wiki/index.md", antes, antes + "- principal\n", antes + "- pr\n")
        self.assertEqual(antes + "- principal\n- pr\n", texto)

    def test_lista_em_pasta_de_trava_tambem_e_juntada(self):
        antes = '{\n  "nomes": [\n    "um",\n    "fim"\n  ]\n}\n'
        principal = antes.replace('"um",\n', '"um",\n    "principal",\n')
        texto = self.juntou(
            "scripts/freios/lista.json", antes, principal, antes.replace('"um",\n', '"um",\n    "pr",\n')
        )
        self.assertIn('    "principal",\n    "pr",\n', texto)


class PrecisaDeJuizo(Listas):
    def test_regra_dos_agentes_nao_e_juntada_por_script(self):
        for nome in ("AGENTS.md", "docs/agents/decisions.md", ".agents/skills/x/SKILL.md"):
            with self.subTest(nome):
                self.setUp()
                self.recusou(nome, REGRAS, REGRAS + "- Sempre A.\n", REGRAS + "- Nunca A.\n")

    def test_regra_escrita_em_docs_ou_em_prompt_vai_ao_agente(self):
        for nome in ("docs/fabrica.md", ".sandcastle/update-branch/prompt.md", ".pi/x.md"):
            with self.subTest(nome):
                self.setUp()
                self.recusou(nome, REGRAS, REGRAS + "- Sempre A.\n", REGRAS + "- Nunca A.\n")

    def test_configuracao_vedada_ao_agente_continua_recusada(self):
        nome = ".claude/x.md"
        with self.assertRaisesRegex(arvore.Recusa, "lugar vedado"):
            self.juntar({nome: REGRAS}, {nome: REGRAS + "- Sempre A.\n"}, {nome: REGRAS + "- Nunca A.\n"})

    def test_mudar_item_que_ja_existia(self):
        self.recusou("nomes.py", ITENS, ITENS.replace("um", "dois"), ITENS.replace("um", "tres"))

    def test_argumento_de_chamada_nao_e_lista(self):
        antes = 'chamar(\n    "um",\n)\n'
        self.recusou("a.py", antes, antes.replace(")", '    "a",\n)'), antes.replace(")", '    "b",\n)'))

    def test_valor_repetido_nos_dois_lados_nao_some(self):
        antes = 'CMD = [\n    "run",\n]\n'
        principal = antes.replace("]", '    "--workers",\n    "3",\n]')
        self.recusou("a.py", antes, principal, antes.replace("]", '    "--retries",\n    "3",\n]'))

    def test_mesma_chave_com_valores_diferentes(self):
        antes = 'N = {\n    "um": 1,\n}\n'
        self.recusou("a.py", antes, antes.replace("}", '    "x": 2,\n}'), antes.replace("}", '    "x": 3,\n}'))

    def test_linha_que_nao_e_item(self):
        self.recusou("a.py", "x = 1\n", "x = 1\ny = 2\n", "x = 1\nz = 3\n")

    def test_resultado_que_nao_compila(self):
        antes = 'N = [\n    "um"\n]\n'
        self.recusou("a.py", antes, antes.replace("]", '    "a",\n]'), antes.replace("]", '    "b",\n]'))

    def test_um_arquivo_que_nao_da_leva_tudo_ao_agente(self):
        antes = {"a.py": ITENS, "b.py": "x = 1\n"}
        principal = {"a.py": ITENS.replace("]", '    "a",\n]'), "b.py": "x = 2\n"}
        ramo = {"a.py": ITENS.replace("]", '    "b",\n]'), "b.py": "x = 3\n"}
        _, _, estado = self.juntar(antes, principal, ramo)
        self.assertEqual(["a.py", "b.py"], estado["conflitos"])


class Bordas(Listas):
    def somados(self, antes, marco, nome="a.py", vezes=1):
        return [antes.replace(marco, f'    "{novo}",\n{marco}', vezes) for novo in ("principal", "pr")]

    def test_dois_trechos_no_mesmo_arquivo(self):
        antes = 'A = [\n    "um",\n\n    "dois",\n]\nx = 1\ny = 2\nz = 3\nB = (\n    "tres",\n)\n'
        lados = [
            antes.replace("]", f'    "{n}",\n]').replace('"tres",\n', f'"tres",\n    "{n}2",\n') for n in ("p", "r")
        ]
        texto = self.juntou("a.py", antes, *lados)
        self.assertIn('"dois",\n    "p",\n    "r",\n]', texto)
        self.assertIn('"tres",\n    "p2",\n    "r2",\n)', texto)

    def test_linha_em_branco_entre_os_itens_nao_esconde_a_abertura(self):
        antes = 'A = [\n    "um",\n\n]\n'
        self.assertIn('    "principal",\n    "pr",\n]', self.juntou("a.py", antes, *self.somados(antes, "]")))

    def test_item_sem_recuo_em_relacao_a_abertura(self):
        antes = 'A = [\n"um",\n]\n'
        self.recusou("a.py", antes, antes.replace("]", '"a",\n]'), antes.replace("]", '"b",\n]'))

    def test_recuos_diferentes(self):
        antes = 'A = [\n    "um",\n]\n'
        self.recusou("a.py", antes, antes.replace("]", '    "a",\n]'), antes.replace("]", '      "b",\n]'))

    def test_mesma_chave_com_o_mesmo_valor_entra_uma_vez(self):
        antes = 'N = {\n    "um": 1,\n}\n'
        principal = antes.replace("}", '    "x": 2,\n    "p": 3,\n}')
        texto = self.juntou("a.py", antes, principal, antes.replace("}", '    "x": 2,\n    "r": 4,\n}'))
        self.assertEqual(1, texto.count('"x": 2'))

    def test_arquivo_sem_fim_de_linha(self):
        antes = "- um\n- fim"
        self.recusou("n.md", antes, "- um\n- a\n- fim", "- um\n- b\n- fim")

    def test_extensao_que_nao_e_lista(self):
        self.recusou("n.txt", "- um\n", "- um\n- a\n", "- um\n- b\n")

    def test_criado_pelos_dois_lados(self):
        self.commit({"z": "z\n"})
        _, _, estado = self.juntar({"y": "y\n"}, {"n.md": "- a\n"}, {"n.md": "- b\n"})
        self.assertEqual(["n.md"], estado["conflitos"])

    def test_modo_de_execucao_e_preservado(self):
        antes = 'A = [\n    "um",\n]\n'
        Path("a.py").write_text(antes, encoding="utf-8")
        os.chmod("a.py", 0o755)
        self.juntou("a.py", antes, *self.somados(antes, "]"))
        self.assertTrue(arvore.git("ls-files", "-s", "a.py").startswith("100755"))


if __name__ == "__main__":
    unittest.main()
