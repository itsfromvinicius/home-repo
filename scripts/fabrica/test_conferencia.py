import json
import unittest
from unittest import mock

from scripts.fabrica import comum, conferencia, conserto, evidencia, porta, test_revisar, veredito
from scripts.fabrica.test_conserto import CORPO, ROBO, Base
from scripts.fabrica.test_revisar import PORTA

HEAD, OUTRO = "a" * 40, "b" * 40
CORRIDA = {"id": 7, "status": "completed", "conclusion": "success", "html_url": "https://github.com/a/b/actions/runs/7"}


class Conferencia(unittest.TestCase):
    def test_so_vale_depois_de_um_conserto_no_commit_revisado(self):
        feito = {"user": ROBO, "body": f"x <!-- fabrica:conserto {HEAD} -->"}
        conferencia.exigir_o_conserto([feito], {"head": HEAD})
        alheio = {**feito, "user": {"login": "x", "id": 1}}
        for comentarios, anterior in (
            ([], {"head": HEAD}),
            ([feito], None),
            ([feito], {"head": OUTRO}),
            ([alheio], {"head": HEAD}),
        ):
            with self.subTest(anterior=anterior), self.assertRaises(comum.Recusa):
                conferencia.exigir_o_conserto(comentarios, anterior)

    def test_a_porta_o_risco_e_a_tela_da_revisao_completa_continuam(self):
        sem_volta = {**PORTA, "qual": "sem_volta"}
        novo = {"risco": "BAIXA", "muda_a_tela": False, "porta": PORTA, "achados": []}
        dado = conferencia.herdar(novo, {"risco": "ALTA", "muda_a_tela": True, "porta": sem_volta})
        self.assertEqual((dado["risco"], dado["muda_a_tela"], dado["porta"]), ("ALTA", True, sem_volta))
        self.assertEqual(conferencia.herdar({**novo, "porta": sem_volta}, {"porta": PORTA})["porta"], sem_volta)

    def test_a_foto_velha_so_serve_se_o_conserto_nao_mexeu_na_tela(self):
        self.assertEqual(conferencia.a_foto({"foto": "tem"}, ["a.css"], ["a.py"]), "tem")
        self.assertEqual(conferencia.a_foto({"foto": "tem"}, ["a.css"], ["a.css"]), "falta")
        self.assertEqual(conferencia.a_foto({}, ["a.css"], ["a.py"]), "falta")


class Evidencia(unittest.TestCase):
    def test_a_evidencia_fica_fora_da_marca_e_e_trocada(self):
        velho = CORPO + evidencia.bloco(OUTRO, CORRIDA, 3)
        self.assertEqual(porta.marca_do_corpo(velho), porta.marca_do_corpo(CORPO))
        self.assertNotEqual(porta.marca_do_corpo(velho + "\nDoor: x"), porta.marca_do_corpo(CORPO))
        mandado = []

        def gh(caminho, *_, entrada=None):
            if entrada:
                return mandado.append(entrada)
            return {"workflow_runs": [CORRIDA]} if "/runs?" in caminho else {"head": {"sha": HEAD}, "body": velho}

        with mock.patch.object(evidencia, "gh", gh), mock.patch.object(evidencia, "quantos", lambda *_: 12):
            evidencia.escrever({"GITHUB_REPOSITORY": "a/b", "HEAD": HEAD, "NUMERO": "5"})
            self.assertEqual((mandado[0].count("fabrica:testes"), OUTRO in mandado[0]), (1, False))
            self.assertIn(f"`{HEAD}`: 12, passaram.", mandado[0])
            with self.assertRaises(comum.Recusa):
                evidencia.escrever({"GITHUB_REPOSITORY": "a/b", "HEAD": OUTRO, "NUMERO": "5"})

    def test_soma_as_partes_da_suite(self):
        trabalhos = [{"id": n, "name": nome} for n, nome in enumerate(("Testes (1 de 4)", "Testes (2 de 4)", "Freios"))]
        with (
            mock.patch.object(evidencia, "gh", lambda _: {"jobs": trabalhos}),
            mock.patch.object(evidencia, "texto", lambda _: "2026-12-27T00:00:00.1Z Ran 5 tests in 1s\n"),
        ):
            self.assertEqual(evidencia.quantos("a/b", 7), 10)


class DoRevisor(Base):
    def test_o_revisor_nao_afrouxa_teste_para_ficar_verde(self):
        parecer = self.pasta / "v.md"
        for arquivos, passa in (
            ({"a.py": "x = 3\n", "test_novo.py": "assert 1\n"}, True),
            ({"test_a.py": "pass\n"}, False),
        ):
            novo = self.mudar(arquivos)
            ambiente = {"HEAD_SHA": self.head, "LEFT_SHA": novo, "BASE_REF": "main", "VEREDITO": str(parecer)}
            with self.subTest(arquivos=arquivos):
                if passa:
                    conserto.conferir_o_revisor(ambiente)
                    continue
                with self.assertRaisesRegex(comum.Recusa, "test_a.py"):
                    conserto.conferir_o_revisor(ambiente)
                self.assertIn("Não empurrado", parecer.read_text(encoding="utf-8"))

    def test_a_diferenca_do_conserto_nao_traz_a_main(self):
        self.assertEqual(
            conferencia.desde(self.head, "origin/main", self.mudar({"a.py": "x = 4\n"})), self.arvore(self.head)
        )

    def arvore(self, commit):
        return conserto.git("rev-parse", f"{commit}^{{tree}}").strip()


class Veredito(unittest.TestCase):
    def test_a_marca_guarda_o_que_a_conferencia_herda(self):
        registro = veredito.Registro(HEAD, "a", "b", False, "c")
        lida = veredito.ler_marca(veredito.marca({"risco": "ALTA", "foto": "tem"}, registro))
        self.assertEqual((lida["risco"], lida["foto"]), ("ALTA", "tem"))


if __name__ == "__main__":
    unittest.main()


class DePontaAPonta(test_revisar.Base):
    def consertar(self, texto):
        self.github.comentarios.append({"body": f"<!-- fabrica:conserto {self.head} -->", "user": test_revisar.ROBO})
        self.mudar_a_pr("docs/adr/b.md", texto)
        self.corrida = None

    def test_o_conserto_e_conferido_sem_outra_revisao_completa(self):
        self.mudar_a_pr("docs/adr/a.md", "ERRO-PLANTADO\n")
        self.assertEqual(self.tudo(), ["fabrica:corrigir"])
        self.consertar("conserto\n")
        self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertNotIn("a.md", visto["diff"])
        self.assertEqual(len(visto["achados_da_revisao_anterior"]), 1)

    def test_defeito_criado_pelo_conserto_ainda_reprova(self):
        self.mudar_a_pr("docs/adr/a.md", "ERRO-PLANTADO\n")
        self.tudo()
        self.consertar("ERRO-PLANTADO\n")
        self.assertEqual(self.tudo(), ["fabrica:corrigir"])

    def test_sem_conserto_da_fabrica_a_conferencia_nao_roda(self):
        self.mudar_a_pr("docs/adr/a.md", "ERRO-PLANTADO\n")
        self.tudo()
        self.mudar_a_pr("docs/adr/b.md", "outra coisa\n")
        self.corrida = None
        self.assertIsNone(self.tudo())
