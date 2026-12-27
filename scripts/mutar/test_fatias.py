import json
import unittest

from scripts.mutar import aqui, fatias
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
        "avisos": ["um aviso"],
        "nao_conferidos": [],
        "segundos": len(mutantes),
    }


class Fatias(Repo):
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
        self.assertEqual((dados["avisos"], dados["problemas"]), (["um aviso"], []))

    def test_maquina_sem_relatorio_reprova(self):
        dados = self.juntar(parte([mutante(1, "morto")]))
        self.assertEqual(dados["problemas"], ["a máquina 2 de 2 não devolveu o relatório"])


if __name__ == "__main__":
    unittest.main()
