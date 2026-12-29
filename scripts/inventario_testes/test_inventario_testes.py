import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.inventario_testes import __main__ as comando
from scripts.inventario_testes import defeitos, inventario

TESTE = """import unittest

from alvo.soma import soma


class T(unittest.TestCase):
    def test_controle(self):
        self.assertEqual(soma(1, 2), soma(2, 1))

    def test_valor(self):
        self.assertEqual(soma(1, 2), 3)
"""


class ComRepo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name).resolve()
        self.escrever("alvo/__init__.py", "")
        self.escrever("alvo/soma.py", "def soma(a, b):\n    return a + b\n")
        self.escrever("alvo/test_soma.py", TESTE)
        self.escrever("alvo/tela.test.mjs", "")
        self.escrever("alvo/tela.test.cjs", "")

    def escrever(self, nome, texto):
        caminho = self.raiz / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")


class Inventario(ComRepo):
    def candidatas(self):
        return inventario.inventariar(self.raiz, ["alvo"])

    def test_sem_tempo_medido_e_sem_dado_e_nao_zero(self):
        dados = self.candidatas()
        (unica,) = dados["candidatas"]
        self.assertEqual((unica["arquivo"], unica["linha"], unica["sinal"]), ("alvo/test_soma.py", 8, "mesma-funcao"))
        self.assertEqual(unica["custo_do_modulo_s"], "sem dado")
        self.assertIn("1 de 1 módulos sem tempo", dados["omissoes"][0])
        self.assertIn("2 arquivos de teste em JS/TS não são lidos", dados["omissoes"])
        self.assertGreaterEqual(dados["leitura_s"], 0)

    def test_usa_o_tempo_medido_e_diz_o_que_falhou_na_medicao(self):
        medidas = {"modulos": {"alvo.test_soma": 2.5}, "falharam_na_medicao": ["alvo.test_soma", "fora"]}
        self.escrever(inventario.TEMPOS, json.dumps(medidas))
        dados = self.candidatas()
        self.assertEqual(dados["candidatas"][0]["custo_do_modulo_s"], 2.5)
        self.assertIn("0 de 1 módulos sem tempo", dados["omissoes"][0])
        self.assertIn("alvo.test_soma: falhou quando o tempo foi medido", dados["omissoes"])
        self.assertFalse(any(o.startswith("fora:") for o in dados["omissoes"]))

    def test_arquivo_quebrado_vira_omissao_e_nada_e_alterado(self):
        self.escrever("alvo/test_quebrado.py", "def (\n")
        antes = {a: a.read_bytes() for a in self.raiz.rglob("*") if a.is_file()}
        dados = self.candidatas()
        self.assertIn("alvo/test_quebrado.py: não foi lido (SyntaxError)", dados["omissoes"])
        self.assertEqual({a: a.read_bytes() for a in self.raiz.rglob("*") if a.is_file()}, antes)


class Comando(ComRepo):
    def rodar(self, *argv):
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = comando.main(list(argv), raiz=self.raiz)
        return codigo, saida.getvalue(), erro.getvalue()

    def test_relatorio_chama_de_candidata_e_nao_manda_apagar(self):
        codigo, saida, _ = self.rodar("alvo")
        self.assertEqual(codigo, 0)
        self.assertIn("Candidata não é defeito nem permissão para apagar", saida)
        self.assertIn("alvo/test_soma.py:8 [mesma-funcao] test_controle", saida)
        self.assertIn("(módulo: sem dado)", saida)
        self.assertNotIn("Defeitos conhecidos", saida)

    def test_alvo_que_nao_existe_e_erro(self):
        codigo, saida, erro = self.rodar("nada")
        self.assertEqual((codigo, saida), (2, ""))
        self.assertIn("alvo não existe: nada", erro)

    def test_alvo_fora_do_repo_e_erro(self):
        codigo, saida, erro = self.rodar("..")
        self.assertEqual((codigo, saida), (2, ""))
        self.assertIn("alvo fora do repo: ..", erro)
        self.assertEqual(self.rodar("alvo/../alvo")[0], 0)

    def test_json_com_defeitos(self):
        medido = {"medidos": [], "total_s": 1}
        with mock.patch.object(defeitos, "medir", return_value=medido):
            codigo, saida, _ = self.rodar("alvo", "--defeitos", "--json")
        self.assertEqual((codigo, json.loads(saida)["defeitos"]), (0, medido))


class Veredito(unittest.TestCase):
    def frase(self, base=(), com_defeito=(), pulados=(), rodados=("c", "o")):
        antes = {"rodados": list(rodados), "falhas": list(base), "pulados": list(pulados)}
        depois = {"rodados": ["c", "o"], "falhas": list(com_defeito), "pulados": []}
        return defeitos.veredito("c", antes, depois)

    def test_cobertura_marginal(self):
        self.assertEqual(self.frase(com_defeito=["c"]), ("só o controle pega", []))
        self.assertEqual(self.frase(com_defeito=["c", "o"]), ("o controle e mais 1 pegam", ["o"]))
        self.assertEqual(self.frase(com_defeito=["o"]), ("o controle não pega; outros 1 pegam", ["o"]))
        self.assertEqual(self.frase(base=["o"], com_defeito=["o"]), ("ninguém pega nos módulos rodados", []))

    def test_controle_que_nao_passa_antes_nao_mede(self):
        for caso in ({"base": ["c"]}, {"pulados": ["c"]}, {"rodados": ["o"]}):
            self.assertIn("sem medida", self.frase(com_defeito=["c"], **caso)[0])
        self.assertIn("não terminou", defeitos.veredito("c", None, None)[0])

    def test_controle_que_o_defeito_impede_de_rodar_nao_mede(self):
        antes = {"rodados": ["c"], "falhas": [], "pulados": []}
        importacao_quebrada = {"rodados": ["carga"], "falhas": ["carga"], "pulados": []}
        pulado = {"rodados": ["c"], "falhas": [], "pulados": ["c"]}
        for depois in (importacao_quebrada, pulado):
            self.assertEqual(
                defeitos.veredito("c", antes, depois), ("sem medida: o controle não roda com o defeito", [])
            )
        falhou_e_pulou = {"rodados": ["c"], "falhas": ["c"], "pulados": ["c"]}
        self.assertEqual(defeitos.veredito("c", antes, falhou_e_pulou), ("só o controle pega", []))


class Plantio(ComRepo):
    def setUp(self):
        super().setUp()
        aqui = Path(defeitos.__file__).parent
        for nome in ("__init__.py", "executa.py"):
            destino = self.raiz / "scripts/inventario_testes" / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(aqui / nome, destino)
        ambiente = {n: v for n, v in os.environ.items() if not n.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=self.raiz, env=ambiente, check=True)

    def defeito(self, de, para):
        return {
            "nome": "d",
            "arquivo": "alvo/soma.py",
            "de": de,
            "para": para,
            "controle": "alvo.test_soma.T.test_controle",
            "modulos": ["alvo.test_soma"],
        }

    def test_planta_na_copia_e_o_original_fica_igual(self):
        original = (self.raiz / "alvo/soma.py").read_bytes()
        lista = [self.defeito("a + b", "a * 10 + b"), self.defeito("a + b", "a + b + 1"), self.defeito("sumiu", "x")]
        dados = defeitos.medir(self.raiz, lista)
        primeiro, segundo, terceiro = dados["medidos"]
        self.assertEqual(primeiro["veredito"], "o controle e mais 1 pegam")
        self.assertEqual(segundo["veredito"], "o controle não pega; outros 1 pegam")
        self.assertIn("o trecho do defeito mudou", terceiro["veredito"])
        self.assertGreater(primeiro["segundos"], 0)
        self.assertEqual((self.raiz / "alvo/soma.py").read_bytes(), original)

    def test_controle_que_falha_num_subteste_e_depois_pula_pega_o_defeito(self):
        direto = "        self.assertEqual(soma(1, 2), soma(2, 1))\n"
        em_subteste = """        with self.subTest():
            self.assertEqual(soma(1, 2), soma(2, 1))
        if soma(1, 2) != 3:
            self.skipTest("soma errada")
"""
        self.escrever("alvo/test_soma.py", TESTE.replace(direto, em_subteste))
        (medido,) = defeitos.medir(self.raiz, [self.defeito("a + b", "a * 10 + b")])["medidos"]
        self.assertEqual(medido["veredito"], "o controle e mais 1 pegam")

    def test_teste_que_trava_fica_sem_medida(self):
        with mock.patch.object(defeitos, "LIMITE_S", 0.001):
            (medido,) = defeitos.medir(self.raiz, [self.defeito("a + b", "a")])["medidos"]
        self.assertEqual(medido["veredito"], "sem medida: a execução não terminou")
