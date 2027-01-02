import base64
import difflib
import unittest

from scripts.freios.test_sim_no_pedido import CORPO, PROVA, Api, arquivo, cobre, registro
from scripts.freios import sim_no_pedido as regra
from scripts.freios.github_api import ErroDoGitHub

GRAVES = "scripts/freios/graves.py"
ANTES = 'GRAVES = (\n    "scripts/a.py",\n    "scripts/b/",\n)\nOUTRA = (\n    "x",\n)\n\n\ndef grave(n):\n    return n in GRAVES\n'
NOVA = '    "scripts/a.py",\n    "scripts/novo.py",\n'


class ComBlob(Api):
    def __init__(self, depois, **campos):
        super().__init__(**campos)
        self.depois = depois

    def pedir(self, metodo, rota):
        if rota.startswith("git/blobs/"):
            if self.depois is None:
                raise ErroDoGitHub("sem blob")
            return {"content": base64.encodebytes(self.depois.encode()).decode()}
        return super().pedir(metodo, rota)


def mudado(depois, nome=GRAVES, antes=ANTES, **campos):
    linhas = difflib.unified_diff(antes.splitlines(), depois.splitlines(), lineterm="")
    patch = "\n".join(list(linhas)[2:])
    campos = {"changes": sum(linha[:1] in ("+", "-") for linha in patch.split("\n")), **campos}
    return ComBlob(depois, arquivos=[arquivo(nome, patch, status="modified", sha="f" * 40, **campos)])


def somado(antes=ANTES):
    return antes.replace('    "scripts/a.py",\n', NOVA)


class SoAcrescentou(unittest.TestCase):
    def test_um_arquivo_a_mais_na_lista_nao_chama_o_dono(self):
        for nome, lista in (
            (GRAVES, "GRAVES"),
            ("scripts/fabrica/rigor.py", "TRAVAS"),
            ("scripts/freios/registro_da_pr.py", "CAMINHOS_SENSIVEIS"),
        ):
            antes = ANTES.replace("GRAVES", lista)
            with self.subTest(nome):
                self.assertTrue(cobre(mudado(somado(antes), nome, antes)))

    def test_qualquer_outra_mudanca_na_mesma_lista_chama(self):
        casos = {
            "tira": ANTES.replace('    "scripts/b/",\n', ""),
            "troca": ANTES.replace("scripts/b/", "scripts/c.py"),
            "soma e tira": somado().replace('    "scripts/b/",\n', ""),
            "soma pasta": ANTES.replace('    "scripts/a.py",\n', '    "scripts/a.py",\n    "scripts/",\n'),
            "soma e muda código": somado().replace("n in GRAVES", "False"),
            "outra lista": ANTES.replace('    "x",\n', '    "x",\n    "scripts/novo.py",\n'),
            "soma e troca a codificação": "# coding: utf-7\n# +AAo-x = 1\n" + somado(),
            "nada": ANTES.replace("def grave(n):", "def grave( n ):"),
        }
        for caso, depois in casos.items():
            with self.subTest(caso):
                self.assertFalse(cobre(mudado(depois)))

    def test_lista_que_nao_so_aperta_e_a_regra_do_sim_chamam(self):
        antes = ANTES.replace("GRAVES", "DECIDEM_A_MESCLA")
        self.assertFalse(cobre(mudado(somado(antes), "scripts/freios/sim_no_pedido.py", antes)))
        self.assertFalse(cobre(mudado(somado(), "scripts/fabrica/passo.py")))

    def test_renomeado_sem_blob_ou_patch_que_nao_bate_chama(self):
        self.assertFalse(cobre(mudado(somado(), previous_filename="scripts/x.py")))
        self.assertFalse(cobre(mudado(somado(), changes=9)))
        sem_blob = mudado(somado())
        sem_blob.depois = None
        self.assertFalse(cobre(sem_blob))
        outro = mudado(somado())
        outro.depois = "GRAVES = ()\n"
        self.assertFalse(cobre(outro))


class MotivoDaChamada(unittest.TestCase):
    def motivo(self, api=None, corpo=CORPO, registros=None):
        dados = {"head": "a" * 40, "corpo": corpo, "registros": registros or [registro()]}
        return regra.motivo_da_chamada(api or Api(), 12, dados)

    def test_arquivo_que_decide_vale_mais_que_a_volta_que_falta(self):
        api = Api(arquivos=[arquivo("scripts/fabrica/passo.py")])
        self.assertIn("passo.py", self.motivo(api, "- **Door:** two-way\n"))
        self.assertEqual(regra.SEM_VOLTA, self.motivo(corpo="- **Door:** two-way\n"))
        self.assertIsNone(self.motivo())

    def test_fluxo_que_confere_depois_da_mescla_decide(self):
        self.assertFalse(cobre(arquivos=[arquivo(".github/workflows/agent-conferir.yml")]))
        self.assertFalse(cobre(arquivos=[arquivo("scripts/fabrica/prova_pedida.py")]))


class AdiaAProva(unittest.TestCase):
    def test_pedido_aprovado_com_a_volta_no_cartao_nao_pede_sim(self):
        corpo = CORPO + PROVA.splitlines()[0] + "\n"
        self.assertTrue(regra.adia_prova(Api(), 12, {"head": "a" * 40, "corpo": corpo, "registros": [registro()]}))


if __name__ == "__main__":
    unittest.main()
