import contextlib
import io
import unittest

from scripts.freios import contrato, principal
from scripts.freios.apoio_de_teste import RepositorioTemporario
from scripts.freios.git import montar_contexto

FLUXO = ".github/workflows/laco.yml"
CODIGO = "scripts/passo.py"
CHAMA = "env:\n  PR: 1\nrun: python -m scripts.passo\n"


class ContratoDoFluxo(unittest.TestCase):
    def setUp(self):
        self.repo = RepositorioTemporario()
        self.addCleanup(self.repo.limpar)

    def reprovados(self, antes, agora, codigo=CODIGO, fluxo=CHAMA):
        self.repo.adicionar(FLUXO, fluxo)
        self.repo.adicionar(codigo, antes)
        self.repo.commitar("um")
        self.repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.repo.adicionar(FLUXO, fluxo.replace("PR: 1", "PR: 1\n  FLUXO: x"))
        self.repo.commitar("dois")
        self.repo.adicionar(codigo, agora)
        ctx = montar_contexto(self.repo.raiz, "commit", "origin/main")
        return [achado.detalhe for achado in contrato.verificar(ctx)]

    def test_variavel_nova_que_so_o_fluxo_da_branch_manda_reprova(self):
        agora = 'def main(ambiente):\n    return ambiente["PR"], ambiente["FLUXO"]\n'
        achados = self.reprovados("def main(ambiente):\n    return 1\n", agora)
        self.assertEqual(achados, [f"exige FLUXO, que {FLUXO} da main não manda"])

    def test_o_commit_e_recusado_pelo_comando_dos_freios(self):
        self.reprovados("def main(env):\n    return 1\n", 'def main(env):\n    return env["FLUXO"]\n')
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = principal.main(["--commit", "--raiz", str(self.repo.raiz)])
        self.assertEqual(codigo, 1)
        self.assertIn(f"{CODIGO}: exige FLUXO, que {FLUXO} da main não manda", saida.getvalue())

    def test_variavel_que_o_codigo_ja_exigia_passa(self):
        antes = 'import os\nx = os.environ["FLUXO"]\n'
        self.assertEqual(self.reprovados(antes, antes + "y = 1\n"), [])

    def test_leitura_que_tolera_a_falta_passa(self):
        agora = 'def main(env):\n    if env.get("FLUXO"):\n        return env["FLUXO"]\n'
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora), [])

    def test_funcao_nova_passa_porque_o_fluxo_da_main_nao_a_chama(self):
        agora = 'def main(env):\n    return 1\n\n\ndef novo(env):\n    return env["FLUXO"]\n'
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora), [])

    def test_variavel_do_actions_e_atribuicao_passam(self):
        agora = 'def main(env):\n    env["FLUXO"] = env["GITHUB_SHA"]\n'
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora), [])

    def test_chave_que_nao_e_texto_fixo_passa(self):
        agora = "def main(env, nome):\n    return env[nome], env[0]\n"
        self.assertEqual(self.reprovados("def main(env, nome):\n    return 1\n", agora), [])

    def test_arquivo_de_teste_que_o_fluxo_chama_passa(self):
        agora = 'def main(env):\n    return env["FLUXO"]\n'
        fluxo = CHAMA.replace("scripts.passo", "scripts.test_passo")
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora, "scripts/test_passo.py", fluxo), [])

    def test_script_chamado_pelo_caminho_reprova(self):
        agora = 'def main(env):\n    return env["FLUXO"]\n'
        for chamada in ("python scripts/passo.py --tudo", 'python3 -I "$RUNNER_TEMP/fabrica/scripts/passo.py" x'):
            with self.subTest(chamada):
                fluxo = f"env:\n  PR: 1\nrun: {chamada}\n"
                achados = self.reprovados("def main(env):\n    return 1\n", agora, fluxo=fluxo)
                self.assertEqual(achados, [f"exige FLUXO, que {FLUXO} da main não manda"])

    def test_caminho_so_citado_no_fluxo_passa(self):
        agora = 'def main(env):\n    return env["FLUXO"]\n'
        fluxo = "env:\n  PR: 1\npaths: [scripts/passo.py]\nrun: python scripts/outro_scripts/passo.pyi\n"
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora, fluxo=fluxo), [])

    def test_codigo_que_nenhum_fluxo_chama_passa(self):
        agora = 'def main(env):\n    return env["FLUXO"]\n'
        fluxo = CHAMA.replace("scripts.passo", "scripts.passo_novo")
        self.assertEqual(self.reprovados("def main(env):\n    return 1\n", agora, fluxo=fluxo), [])

    def test_required_do_typescript_reprova(self):
        achados = self.reprovados(
            "x();\n", 'required("FLUXO");\n', "a/review.ts", "env:\n  PR: 1\nrun: tsx a/review.ts\n"
        )
        self.assertEqual(len(achados), 1)


if __name__ == "__main__":
    unittest.main()
