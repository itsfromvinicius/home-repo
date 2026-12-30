import json
import unittest

from scripts.mutar import aqui, fatias, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo


def mutante(linha, estado):
    return {"arquivo": "m.py", "linha": linha, "codigo": "x = 2", "mutacao": "x = 3", "estado": estado}


def parte(mutantes, problemas=()):
    item = {"arquivo": "m.py", "linhas": [[1, 1]], "testes": ["t.py"], "no_arquivo": 9, "nas_linhas": len(mutantes)}
    return {
        "base": "abc",
        "arquivos": [item],
        "mutantes": mutantes,
        "problemas": list(problemas),
        "avisos": ["aviso_x"],
        "nao_conferidos": [],
        "segundos": len(mutantes),
    }


class Fatias(Repo):
    def test_indice_da_maquina_tem_de_existir(self):
        for fatia in ((0, -1), (0, 0), (-1, 2), (2, 2), (3, 2)):
            with self.subTest(fatia=fatia), self.assertRaisesRegex(ValueError, "fatia"):
                aqui.Limites(fatia=fatia)

    def test_uma_maquina_para_mudanca_pequena_e_no_maximo_quatro(self):
        for linhas, quantas in ((1, 1), (4, 1), (5, 2), (14, 4), (400, 4)):
            self.assertEqual(fatias.quantas_maquinas({"m.py": set(range(linhas)), "n.mjs": set(range(99))}), quantas)

    def juntar(self, *partes, maquinas=2):
        self.commitar(m="x = 2\n")
        for numero, dados in enumerate(partes):
            self.escrever(f"partes/mutar-parte-{numero}.json", json.dumps(dados))
        return fatias.juntar(self.raiz, "HEAD", self.raiz / "partes", maquinas)

    def test_junta_os_mutantes_e_aceita_o_equivalente_de_qualquer_maquina(self):
        aceito = [{"arquivo": "m.py", "codigo": "x = 2", "mutacao": "x = 3", "motivo": "igual"}]
        self.escrever(aqui.EQUIVALENTES, json.dumps(aceito))
        dados = self.juntar(parte([mutante(1, "morto")]), parte([mutante(1, "vivo"), mutante(1, "morto")]))
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto", "aceito", "morto"])
        self.assertEqual((dados["arquivos"][0]["nas_linhas"], dados["segundos"]), (3, 2))
        self.assertEqual((dados["avisos"], dados["problemas"]), (["aviso_x"], []))

    def test_soma_repeticoes_sem_contar_duas_vezes_o_teste_indireto(self):
        partes = [parte([mutante(1, "morto")]) for _ in range(3)]
        for dados in partes[1:]:
            dados["arquivos"][0]["repeticao"] = {"sobreviventes": 1, "testes": ["test_porta.py"]}
        item = self.juntar(*partes, maquinas=3)["arquivos"][0]
        self.assertEqual(item["nas_linhas"], 3)
        self.assertEqual(item["repeticao"], {"sobreviventes": 2, "testes": ["test_porta.py"]})

    def test_parcial_continua_reprovado_sem_creditar_o_cortado(self):
        corte = parte([mutante(1, "nao_rodado")], ["PARCIAL: prazo interno"])
        for dados in (corte, self.juntar(parte([mutante(1, "morto")]), corte)):
            self.assertEqual(relatorio.codigo_de_saida(dados), 1)
            self.assertIn("REPROVADO: PARCIAL", relatorio.texto(dados))
            self.assertNotIn("APROVADO", relatorio.texto(dados))
        self.assertIn("1 de 1 mortos", relatorio.texto(dados))

    def test_maquina_sem_relatorio_reprova(self):
        dados = self.juntar(parte([mutante(1, "morto")]))
        self.assertEqual(dados["problemas"], ["a máquina 2 de 2 não devolveu o relatório"])

    def test_nenhuma_maquina_com_relatorio_reprova_todas(self):
        problemas = " ".join(self.juntar()["problemas"])
        self.assertIn("a máquina 1 de 2 não devolveu", problemas)
        self.assertIn("a máquina 2 de 2 não devolveu", problemas)

    def test_total_do_arquivo_vem_de_quem_mediu(self):
        sem_medida = parte([], ["os testes falham"])
        sem_medida["arquivos"][0]["no_arquivo"] = None
        dados = self.juntar(sem_medida, parte([mutante(1, "morto")]))
        self.assertEqual((dados["arquivos"][0]["no_arquivo"], dados["arquivos"][0]["nas_linhas"]), (9, 1))
        self.assertEqual(dados["problemas"], ["os testes falham"])


if __name__ == "__main__":
    unittest.main()
