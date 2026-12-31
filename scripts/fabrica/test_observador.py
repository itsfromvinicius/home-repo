import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import observador
from scripts.fabrica.entrega import git, guardar
from scripts.fabrica.testes_do_parecer import nota_dos_testes, testes

CASO = """import os
import unittest
from produto import dobrar

class Caso(unittest.TestCase):
    def test_dobro(self):
        if "GH_TOKEN" in os.environ or "GITHUB_OUTPUT" in os.environ:
            raise RuntimeError
        self.assertEqual(dobrar(3), 6)
"""


class Observador(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(pasta.name)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "teste")
        git("config", "user.email", "teste@example.com")
        self.inicial = self.commit("produto.py", "def dobrar(n): return n")
        self.commit("caso_do_revisor.py", "raise RuntimeError")
        self.ponta = self.commit("produto.py", "def dobrar(n): return n * 2")
        self.env = dict(
            RUNNER_TEMP=pasta.name,
            GITHUB_OUTPUT="saida",
            GITHUB_STEP_SUMMARY="resumo",
            GITHUB_REPOSITORY="a/b",
            PR_NUMBER="5",
            HEAD_SHA=self.inicial,
            LEFT_SHA=self.ponta,
            GITHUB_RUN_ID="78",
            GITHUB_RUN_ATTEMPT="1",
        )
        achado = dict(test=CASO, path="produto.py", security=False)
        nota = nota_dos_testes([achado, {**achado, "security": True}, {**achado, "path": "a.md"}])
        corpo = f"Registro de revisão independente\n\nVeredito: FINDINGS\nHead: {self.inicial}\nAutor: bot\nRevisor: agent-review (execução 4)\nAchados: 3\n\nNotas:\n\n{nota}"
        self.registro = dict(id=19, body=corpo, commit_id=self.inicial, user={"id": 8})

    def commit(self, arquivo, texto):
        Path(arquivo).write_text(texto, encoding="utf-8")
        git("add", arquivo)
        git("commit", "-qm", "exemplo")
        return git("rev-parse", "HEAD").strip()

    def test_parecer_fixa_teste_e_o_relato_rele_as_duas_pontas(self):
        pr = {"head": {"sha": self.ponta}}
        registros = [self.registro, dict(self.registro, body=f"Veredito: CLEAN\nHead: {self.inicial}")]
        with (
            patch("scripts.fabrica.retorno.paginas", return_value=registros),
            patch("scripts.fabrica.retorno.permissao_por_id", return_value="write"),
            patch.object(observador, "gh", return_value=pr),
            patch.dict(os.environ, GH_TOKEN="falso", GITHUB_OUTPUT="saida"),
        ):
            observador.main("preparar", self.env)
            observador.main("medir", self.env)
            resultado = Path("saida").read_text(encoding="utf-8").removeprefix("resultado=")
            self.assertEqual([["asserção", "passou"], None, None], json.loads(resultado)["pares"])
            self.env["RESULTADO"] = resultado
            observador.main("relatar", self.env)
            resumo = Path("resumo").read_text(encoding="utf-8")
            self.assertIn("Testes propostos: 1/3", resumo)
            self.assertIn("sucesso depois: 1/3", resumo)
            self.assertIn("Para o chief: 2", resumo)
            for chave in ("GITHUB_RUN_ATTEMPT", "PR_NUMBER", "GITHUB_RUN_ID", "HEAD_SHA", "LEFT_SHA"):
                with self.subTest(chave=chave), self.assertRaises(ValueError):
                    observador.main("relatar", {**self.env, chave: "99"})
            registros.append(dict(self.registro, id=22))
            with self.assertRaises(ValueError):
                observador.main("preparar", self.env)
            registros.pop()
            self.registro["id"] += 1
            with self.assertRaises(ValueError):
                observador.main("relatar", self.env)
            for recebida, esperada in (("a", "b"), ("b", "a")):
                pr["head"]["sha"] = recebida * 40
                with self.subTest(recebida=recebida), self.assertRaises(ValueError):
                    observador.main("preparar", dict(self.env, LEFT_SHA=esperada * 40))

    def test_avisa_e_omite_so_o_caso_que_mudaria_na_entrega(self):
        arquivo = Path("review-findings.json")
        achados = [{"test": CASO}, {"test": 'print("Veredito: exemplo")'}]
        arquivo.write_text(json.dumps({"findings": achados}), encoding="utf-8")
        with patch("builtins.print") as aviso:
            guardar("pacote", self.ponta, arquivo)
        recebido = json.loads((Path("pacote") / arquivo).read_text(encoding="utf-8"))
        self.assertEqual([{"test": CASO}, {}], recebido["findings"])
        aviso.assert_called_once_with("::warning::Teste omitido na entrega do achado 2.")

    def test_troca_de_teste_contagem_ou_parecer(self):
        casos, _ = testes(self.registro, self.inicial)
        self.assertEqual([CASO, None, None], casos)
        for de, para in (
            ("dobrar(3)", "dobrar(6)"),
            ("Achados: 3", "Achados: 1"),
            ("1/3", "2/3"),
            ("FINDINGS", "CLEAN"),
            ("agent-review", "outro"),
        ):
            with self.subTest(de=de), self.assertRaises(ValueError):
                testes({**self.registro, "body": self.registro["body"].replace(de, para)}, self.inicial)

    def test_erro_pulo_ausencia_e_falha_esperada_nao_sao_assercao_nem_sucesso(self):
        for caso in (
            "",
            "raise AssertionError",
            "raise SystemExit(10)",
            CASO.replace("self.assertEqual(dobrar(3), 6)", "self.skipTest('x')"),
            CASO.replace("dobrar(3)", "1/0"),
            CASO.replace("    def test", "    @unittest.expectedFailure\n    def test"),
            CASO + "    def test_outro(self): pass",
        ):
            with self.subTest(caso=caso):
                self.assertEqual((None, "erro"), observador.executar(self.inicial, caso))

    def test_assercao_do_subteste_conta_mas_as_das_fases_auxiliares_nao(self):
        corpo = "self.assertEqual(dobrar(3), 6)"
        origem = dict(inicial=self.inicial, ponta=self.ponta)
        subteste = CASO.replace(corpo, f"with self.subTest(n=3):\n            {corpo}")
        self.assertEqual([["asserção", "passou"]], observador.medir(origem, [subteste]))
        for fase in ("setUp", "tearDown"):
            fonte = CASO.replace(corpo, f"pass\n    def {fase}(self):\n        {corpo}")
            with self.subTest(fase=fase):
                self.assertEqual([["erro", "passou"]], observador.medir(origem, [fonte]))

    def test_so_conta_o_mesmo_metodo_do_revisor_concluido(self):
        fonte = (
            CASO
            + """
    if dobrar(3) == 6:
        test_outro = test_dobro
        del test_dobro
"""
        )
        origem = dict(inicial=self.inicial, ponta=self.ponta)
        self.assertNotEqual([["asserção", "passou"]], observador.medir(origem, [fonte]))
        for caso in (CASO + "def load_tests(*args): raise RuntimeError", CASO):
            self.assertEqual([["asserção", "passou"]], observador.medir(origem, [caso]))
        with patch("scripts.fabrica.observador.Path.read_text", side_effect=FileNotFoundError):
            self.assertEqual((None, "erro"), observador.executar(self.ponta, CASO))

    def test_ja_passava_ou_ainda_falha(self):
        origem = dict(parecer=1, inicial=self.inicial, ponta=self.ponta, execucao=2)
        for par in (["passou", "passou"], ["asserção", "asserção"], ["erro", "passou"], ["asserção", "erro"]):
            resumo = observador.relatar(origem, [CASO], dict(origem=origem, pares=[par]))
            self.assertIn("sucesso depois: 0/1", resumo)
        with self.assertRaises(ValueError):
            observador.relatar(origem, [CASO], dict(origem=origem, pares=[]))

    def test_historico_divergente_e_merge(self):
        git("switch", "-c", "lado", self.inicial)
        lado = self.commit("a", "a")
        git("merge", "--no-edit", "main")
        merge = git("rev-parse", "HEAD").strip()
        for ponta in (lado, self.ponta, merge):
            with self.assertRaises(ValueError):
                observador.medir(dict(inicial=self.ponta, ponta=ponta), [CASO])
