import json
import tempfile
import unittest
from pathlib import Path

from scripts.mutar import relatorio


def mutante(estado, mutacao="if a <= b:", linha=2):
    base = {"arquivo": "x.py", "linha": linha, "operador": "op", "codigo": "if a < b:"}
    return base | {"mutacao": mutacao, "estado": estado}


def dados(*mutantes, problemas=()):
    item = {
        "arquivo": "x.py",
        "linhas": [(2, 2), (4, 6)],
        "testes": ["test_x.py"],
        "no_arquivo": 9,
        "nas_linhas": len(mutantes),
    }
    base = {"base": "abc", "arquivos": [item], "mutantes": list(mutantes), "segundos": 3.2}
    return base | {"problemas": list(problemas), "avisos": [], "nao_conferidos": []}


def entrada(**troca):
    return {"arquivo": "x.py", "codigo": "if a < b:", "mutacao": "if a <= b:", "motivo": "dá igual"} | troca


class Veredito(unittest.TestCase):
    def test_tudo_morto_aprova_e_mostra_a_nota(self):
        saida = relatorio.texto(dados(mutante("morto"), mutante("invalido")))
        self.assertIn("Nota: 1 de 1 mortos (100%), 0 mortos por tempo, 0 aceitos com motivo, 1 inválidos, 3 s", saida)
        self.assertIn("linhas 2,4-6; 2 de 9 mutantes do arquivo; testes (1): test_x.py", saida)
        self.assertTrue(saida.endswith("APROVADO"))
        self.assertEqual(relatorio.codigo_de_saida(dados(mutante("morto"))), 0)

    def test_lista_longa_de_testes_e_cortada_e_diz_quantos_sobraram(self):
        for quantos, fim in ((2, "t0, t1"), (6, "t4, t5"), (7, "t5 e mais 1"), (14, "t5 e mais 8")):
            caso = dados()
            nomes = [f"t{n}" for n in range(quantos)]
            caso["arquivos"][0]["repeticao"] = {"sobreviventes": 3, "testes": nomes}
            linha = next(x for x in relatorio.texto(caso).splitlines() if "repetição" in x)
            self.assertTrue(linha.endswith(fim), linha)
            self.assertIn(f"({quantos} a mais)", linha)

    def test_sobrevivente_reprova_e_aparece_inteiro(self):
        saida = relatorio.texto(dados(mutante("vivo"), mutante("morto")))
        self.assertIn("Sobreviveu: x.py:2 [op]\n  - if a < b:\n  + if a <= b:", saida)
        self.assertIn("Nota: 1 de 2 mortos (50%)", saida)
        self.assertIn("REPROVADO: 1 sobreviventes sem motivo", saida)
        self.assertEqual(relatorio.codigo_de_saida(dados(mutante("vivo"))), 1)

    def test_zero_testados_e_mutante_sem_rodar_reprovam(self):
        self.assertIn("zero mutantes testados", relatorio.reprovacoes(dados(mutante("invalido"))))
        motivos = relatorio.reprovacoes(dados(mutante("morto"), mutante("nao_rodado")))
        self.assertEqual(motivos, ["1 mutantes das linhas mudadas não rodaram"])

    def test_parte_sem_mutante_valido_nao_e_aprovada_pela_outra(self):
        for sem, nome, com in (("a.ts", "JS/TS", "m.py"), ("m.py", "Python", "a.ts")):
            with self.subTest(parte=nome):
                caso = dados(mutante("invalido") | {"arquivo": sem}, mutante("morto") | {"arquivo": com})
                saida = relatorio.texto(caso)
                self.assertIn(f"REPROVADO: zero mutantes testados em {nome}", saida)
                self.assertNotIn("APROVADO", saida)
                self.assertEqual(relatorio.codigo_de_saida(caso), 1)

    def test_aceito_conta_como_testado_e_parte_sem_mutante_nao_reprova(self):
        caso = dados(mutante("aceito") | {"arquivo": "a.ts"}, mutante("morto"))
        self.assertEqual(relatorio.reprovacoes(caso), [])
        caso = dados(mutante("morto"))
        caso["arquivos"].append(caso["arquivos"][0] | {"arquivo": "a.ts", "nas_linhas": 0, "medido": True})
        self.assertEqual(relatorio.reprovacoes(caso), [])

    def test_nenhuma_parte_testada_da_um_motivo_so(self):
        caso = dados(mutante("invalido") | {"arquivo": "a.ts"}, mutante("invalido"))
        self.assertEqual(relatorio.reprovacoes(caso), ["zero mutantes testados"])

    def test_sem_linha_mutavel_nao_finge_nota(self):
        saida = relatorio.texto(dados())
        self.assertIn("Sem linha de código mutável", saida)
        self.assertNotIn("Nota:", saida)
        self.assertEqual(relatorio.codigo_de_saida(dados()), 0)

    def test_problema_reprova_e_linguagem_sem_ferramenta_avisa(self):
        caso = dados(problemas=["os testes falham"]) | {"nao_conferidos": ["a.sh"]}
        saida = relatorio.texto(caso)
        self.assertIn("NÃO conferi (linguagem sem ferramenta): a.sh", saida)
        self.assertIn("REPROVADO: os testes falham", saida)
        self.assertEqual(relatorio.codigo_de_saida(caso), 1)


class Equivalentes(unittest.TestCase):
    def ler(self, conteudo):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta, "e.json")
            arquivo.write_text(conteudo, encoding="utf-8")
            return relatorio.ler_equivalentes(arquivo)

    def test_motivo_vazio_reprova(self):
        boas, ruins = self.ler(json.dumps([entrada(motivo="  "), entrada(), 3]))
        self.assertEqual(boas, [entrada()])
        self.assertIn("entrada 1: vazio ou ausente: motivo", ruins[0])
        self.assertRegex(ruins[1], r"entrada\s3")

    def test_mutacao_que_apaga_a_linha_vale(self):
        self.assertEqual(self.ler(json.dumps([entrada(mutacao="")]))[1], [])

    def test_arquivo_quebrado(self):
        self.assertIn("não é JSON", self.ler("{")[1][0])
        self.assertIn("lista", self.ler("{}")[1][0])
        self.assertEqual(relatorio.ler_equivalentes("/nao/existe"), ([], []))

    def test_aceita_o_sobrevivente_com_motivo(self):
        mutantes = [mutante("vivo"), mutante("vivo", "if a > b:")]
        avisos = relatorio.aceitar(mutantes, [entrada()], {"x.py": ["def f():", "    if a < b:"]}, {"x.py": {2}})
        self.assertEqual([m["estado"] for m in mutantes], ["aceito", "vivo"])
        self.assertEqual((mutantes[0]["motivo"], avisos), ("dá igual", []))
        self.assertIn("motivo: dá igual", relatorio.texto(dados(mutantes[0])))

    def test_avisa_entrada_que_nao_casa_mais(self):
        fontes = {"x.py": ["if a < b:"]}
        for entradas, mudadas, quantos in (
            ([entrada(codigo="sumiu()")], {}, 1),
            ([entrada(mutacao="outra")], {"x.py": {1}}, 1),
            ([entrada()], {"x.py": set()}, 0),
            ([entrada(arquivo="y.py")], {"x.py": {1}}, 0),
        ):
            self.assertEqual(len(relatorio.aceitar([], entradas, fontes, mudadas)), quantos, entradas)


if __name__ == "__main__":
    unittest.main()
