import json
import os
import subprocess
import sys
import unittest
from importlib.util import find_spec
from unittest import mock

from scripts.mutar import aqui, ordem
from scripts.mutar.apoio_de_teste_mutar import Repo

TESTES = """import subprocess
import sys
import unittest

import m


def anotar(nome):
    with open("rodou", "a") as saida:
        saida.write(nome + "\\n")


class A(unittest.TestCase):
    def test_nada(self):
        self.assertTrue(sys.dont_write_bytecode)
        anotar("nada")


class B(unittest.TestCase):
    def test_dobro(self):
        anotar("dobro")
        self.assertEqual(m.dobro(2), 4)


class C(unittest.TestCase):
    def test_por_fora(self):
        anotar("por_fora")
        feito = subprocess.run([sys.executable, "-c", "import m; print(m.triplo(2))"], capture_output=True, text=True)
        self.assertEqual(feito.stdout, "6\\n")
"""
CODIGO = "def dobro(x):\n    return x * 2\n\n\ndef triplo(x):\n    return x * 3\n"


class Ordem(Repo):
    def setUp(self):
        super().setUp()
        self.commitar(m=CODIGO, test_m=TESTES)
        self.mapas = self.pasta / "mapas"
        self.mapas.mkdir()

    def rodar(self, coletar=False, sem_herdar=False):
        self.escrever(".git/mutar-origem", self.git("rev-parse", "HEAD").strip())
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **{ordem.PASTA: str(self.mapas)})
        if sem_herdar:
            env.pop("PYTHONDONTWRITEBYTECODE")
        env.pop(ordem.COLETAR, None)
        if coletar:
            env[ordem.COLETAR] = "1"
        comando = aqui.comando_em_ordem("m.py", ["test_m.py"])
        feito = subprocess.run(
            ["sh", "-c", comando], cwd=self.raiz, env=env, capture_output=True, text=True, timeout=90
        )
        rodou = self.raiz / "rodou"
        return feito.returncode, rodou.read_text().split() if rodou.exists() else []

    def test_modulos_rodam_em_ordem_sem_gravar_bytecode(self):
        self.assertEqual(self.rodar(sem_herdar=True), (0, ["nada", "dobro", "por_fora"]))

    def test_entre_mutantes_o_cache_do_filho_nao_inverte_a_nota(self):
        alvo = self.raiz / "m.py"
        instante = alvo.stat().st_mtime_ns
        for antes, agora, esperado in (("x * 3", "x + 2", 0), ("x + 2", "x * 3", 1)):
            with self.subTest(antes=antes, agora=agora):
                instante += 1_000_000_000
                self.mudar("x * 2", antes)
                os.utime(alvo, ns=(instante, instante))
                subprocess.run([sys.executable, "-c", "import m"], cwd=self.raiz, env={}, check=True)
                self.mudar("x * 2", agora)
                os.utime(alvo, ns=(instante, instante))
                self.assertEqual(self.rodar()[0], esperado)

    def test_falha_ao_apagar_bytecode_deixa_sinal_para_o_medidor(self):
        with (
            mock.patch.dict(os.environ, {ordem.PASTA: str(self.mapas)}),
            mock.patch.object(ordem, "restaurar", side_effect=PermissionError("negado")),
            self.assertRaises(PermissionError),
        ):
            ordem.main(["m.py", "test_m.py"])
        self.assertIn("negado", (self.mapas / "falha-restauracao").read_text())

    def test_lista_vazia_nao_aprova_a_medicao(self):
        self.assertEqual(ordem.rodar_testes([], {}), 5)

    def mudar(self, de, para):
        self.escrever("m.py", CODIGO.replace(de, para))

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_coleta_ve_a_linha_que_so_o_subprocesso_executa(self):
        with mock.patch.dict(os.environ, {ordem.TESTE: "teste_externo"}):
            self.assertEqual(self.rodar(coletar=True)[0], 0)
        linhas = json.loads((self.mapas / ordem.nome_do_mapa("m.py")).read_text())["linhas"]
        self.assertEqual((linhas["2"], linhas["6"]), (["test_m.B.test_dobro"], ["test_m.C.test_por_fora"]))

    def mapa(self, **dados):
        (self.mapas / ordem.nome_do_mapa("m.py")).write_text(json.dumps(dados))

    def test_mutante_roda_so_quem_passa_pela_linha(self):
        self.mapa(linhas={"6": ["test_m.C.test_por_fora"]})
        self.mudar("x * 3", "x * 4")
        self.assertEqual(self.rodar(), (1, ["por_fora"]))
        self.mudar("x * 3", "3 * x")
        self.assertEqual(self.rodar(), (0, ["por_fora"]))

    def test_linha_que_a_cobertura_nao_ve_ou_roda_solta_roda_o_arquivo_todo(self):
        todos = ["nada", "dobro", "por_fora"]
        self.mudar("x * 3", "3 * x")
        for dados in (
            {},
            {"linhas": {"6": ["test_m.A.test_nada"]}, "soltas": ["6"]},
            {"linhas": {"6": ["test_m.A.test_nada"]}, "tudo": True},
        ):
            with self.subTest(dados):
                self.mapa(**dados)
                self.assertEqual(self.rodar(), (0, todos))

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_filho_sem_site_mata_o_mutante_que_o_teste_direto_nao_percebe(self):
        direto = TESTES.split("class C")[0].replace("m.dobro(2), 4", "m.dobro(0), 0")
        filho = """class C(unittest.TestCase):
    def test_por_fora(self):
        anotar("por_fora")
        codigo = "import sys; sys.path.insert(0, '.'); import m; print(m.dobro(2))"
        valor = subprocess.check_output([sys.executable, "-B", "-I", "-S", "-c", codigo])
        self.assertEqual(int(valor), 4)
"""
        self.commitar(test_m=direto + filho)
        self.assertEqual(self.rodar(coletar=True)[0], 0)
        mapa = ordem.ler_mapa(self.mapas, "m.py")
        self.assertEqual(mapa["linhas"]["2"], ["test_m.B.test_dobro"])
        self.mudar("x * 2", "x * 3")
        self.assertEqual(self.rodar(), (1, ["dobro", "por_fora"]))

    def test_teste_que_abre_processo_sem_a_cobertura_entra_sempre(self):
        mapa = {"linhas": {"6": ["test_m.A.test_nada"]}, "cegos": ["test_m.C.test_por_fora"]}
        self.assertEqual(
            ordem.selecionar(mapa, self.raiz / "m.py", [6]), {"test_m.A.test_nada", "test_m.C.test_por_fora"}
        )

    def test_so_a_opcao_do_interpretador_desliga_site(self):
        for opcoes in (["-S"], ["-IS"], ["-W", "ignore", "-S"], [b"-B", b"-S"]):
            self.assertTrue(ordem._sem_site(sys.executable, ["python", *opcoes, "-c", "pass"]))
        for inicio in (["a.py"], ["--"], ["-"], ["-m", "m"], ["-c", "pass"], ["-Bcpass"], ["-X"]):
            self.assertFalse(ordem._sem_site(sys.executable, ["python", *inicio, "-S"]))
        self.assertFalse(ordem._sem_site(sys.executable, ["python", "-WSpam"]))
        self.assertFalse(ordem._sem_site("git", ["git", "-S"]))

    def test_filho_que_nao_grava_a_cobertura_deixa_o_teste_cego(self):
        abrir = "p = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE{}); "
        casos = {
            "pid = os.fork(); pid or os._exit(0); os.waitpid(pid, 0)": ["t"],
            abrir.format("") + "p.terminate(); p.wait()": ["t"],
            abrir.format(", start_new_session=True") + "os.killpg(p.pid, 9); p.wait()": ["t"],
            abrir.format(", env={}") + "p.communicate(b'x\\n')": ["t"],
            abrir.format("") + "p.communicate(b'x\\n')": [],
        }
        for corpo, cegos in casos.items():
            with self.subTest(corpo):
                programa = (
                    "import os, subprocess, sys; from scripts.mutar import ordem; vistos = set(); "
                    f"os.environ[ordem.TESTE] = 't'; ordem._vigiar_filhos(vistos)\n{corpo}\nprint(*vistos)"
                )
                feito = subprocess.run([sys.executable, "-c", programa], capture_output=True, text=True, timeout=30)
                self.assertEqual((feito.stdout.split(), feito.stderr), (cegos, ""))

    def test_comando_de_varias_linhas_leva_quem_passa_por_qualquer_uma(self):
        self.escrever("m.py", "def f(a, b):\n    return (\n        a\n        or b\n    )\n")
        mapa = {"linhas": {"2": ["x"], "3": ["x"], "4": ["y"]}}
        self.assertEqual(ordem.selecionar(mapa, self.raiz / "m.py", [4]), {"x", "y"})

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_coleta_ve_a_linha_que_o_teste_roda_numa_copia(self):
        copia = TESTES.replace("import m\n", "import shutil\nimport tempfile\n").split("class A")[0]
        copia += """class D(unittest.TestCase):
    def test_copia(self):
        with tempfile.TemporaryDirectory() as pasta:
            shutil.copy("m.py", pasta)
            subprocess.run([sys.executable, "-c", "import m; m.triplo(2)"], cwd=pasta, check=True)
"""
        self.commitar(test_m=copia)
        self.assertEqual(self.rodar(coletar=True)[0], 0)
        linhas = json.loads((self.mapas / ordem.nome_do_mapa("m.py")).read_text())["linhas"]
        self.assertEqual(linhas["6"], ["test_m.D.test_copia"])

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_teste_quebrado_fora_da_linha_mudada_reprova(self):
        self.commitar(test_n="import m\nimport modulo_que_nao_existe\n")
        self.mudar("x * 2", "2 * x")
        with mock.patch.dict(os.environ):
            dados = aqui.rodar(self.raiz, "HEAD", lambda _: (0, []), aqui.Limites(60, 1, lambda _: None))
        self.assertIn("os testes de m.py falham sem mutante", " ".join(dados["problemas"]))
        self.assertIn("modulo_que_nao_existe", " ".join(dados["problemas"]))

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_nao_publicar_mapa_parcial(self):
        self.mudar("x * 2", "x * 5")
        self.assertEqual(self.rodar(coletar=True)[0], 1)
        self.assertFalse((self.mapas / ordem.nome_do_mapa("m.py")).exists())

    def test_parar_apos_falha(self):
        self.commitar(test_n="import m\nimport modulo_que_nao_existe\n")
        self.mudar("x * 2", "2 * x")
        with (
            mock.patch.dict(os.environ),
            mock.patch.object(aqui, "_medir_com_a_carga_dos_mutantes", return_value=None) as medir,
        ):
            dados = aqui.rodar(self.raiz, "HEAD", limites=aqui.Limites(60, 1, lambda _: None))
        medir.assert_not_called()
        self.assertIn("modulo_que_nao_existe", " ".join(dados["problemas"]))

    def test_quem_matou_na_linha_roda_primeiro_no_proximo_mutante(self):
        self.mudar("x * 2", "x * 5")
        self.assertEqual(self.rodar(), (1, ["nada", "dobro"]))
        self.mudar("x * 2", "x * 7")
        self.assertEqual(self.rodar(), (1, ["dobro"]))


if __name__ == "__main__":
    unittest.main()
