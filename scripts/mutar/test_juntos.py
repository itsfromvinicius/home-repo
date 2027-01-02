import os
import tempfile
import time
import unittest
from pathlib import Path

from scripts.mutar import aqui
from scripts.mutar.apoio_de_teste_mutar import Repo

CASO = "import unittest\nimport {0}\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        {0}.x\n"


def esperar(condicao):
    fim = time.monotonic() + 20
    while not condicao():
        if time.monotonic() > fim:
            return False
        time.sleep(0.05)
    return True


class Juntos(Repo):
    def preparar(self, *nomes):
        self.commitar(**{n: "x = 1\n" for n in nomes}, **{f"test_{n}": CASO.format(n) for n in nomes})
        for nome in nomes:
            self.escrever(f"{nome}.py", "x = 2\n")
        self.marcas = Path(tempfile.mkdtemp(dir=self.pasta))

    def rodar(self, motor, processos):
        limites = aqui.Limites(processos=processos, avisar=lambda _: None)
        return aqui.rodar(self.raiz, "HEAD", motor, limites)

    def marcar(self, pedido):
        copias = ",".join(c.name for c in pedido.copias)
        (self.marcas / pedido.arquivo).write_text(copias, encoding="utf-8")

    def morto(self, pedido, **extra):
        mutante = {"arquivo": pedido.arquivo, "linha": 1, "operador": "op", "codigo": "c", "mutacao": "d"}
        return 1, [mutante | {"estado": "morto"} | extra]

    def test_arquivos_diferentes_rodam_ao_mesmo_tempo_em_copias_separadas(self):
        self.preparar("m", "n")

        def motor(pedido):
            self.marcar(pedido)
            juntos = esperar(lambda: len(list(self.marcas.iterdir())) == 2)
            return self.morto(pedido, juntos=juntos)

        dados = self.rodar(motor, 4)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual([(m["arquivo"], m["juntos"]) for m in dados["mutantes"]], [("m.py", True), ("n.py", True)])
        self.assertEqual([i["medido"] for i in dados["arquivos"]], [True, True])
        usadas = [set((self.marcas / n).read_text().split(",")) for n in ("m.py", "n.py")]
        self.assertEqual([len(u) for u in usadas], [2, 2])
        self.assertEqual(usadas[0] & usadas[1], set())

    def test_um_arquivo_ou_menos_de_quatro_nucleos_mede_no_proprio_processo(self):
        for nomes, processos in ((("m",), 4), (("n", "o"), 3)):
            with self.subTest(nomes=nomes, processos=processos):
                self.preparar(*nomes)
                dados = self.rodar(lambda pedido: self.morto(pedido, processo=os.getpid()), processos)
                self.assertEqual({m["processo"] for m in dados["mutantes"]}, {os.getpid()})

    def test_com_mais_arquivos_que_nucleos_nunca_passa_do_numero_de_nucleos(self):
        self.preparar("m", "n", "o")

        def motor(pedido):
            ativos = [self.marcas / f"{os.getpid()}-{c.name}" for c in pedido.copias]
            for ativo in ativos:
                ativo.touch()
            time.sleep(0.5)
            quantos = len(list(self.marcas.iterdir()))
            for ativo in ativos:
                ativo.unlink()
            return self.morto(pedido, ativos=quantos)

        dados = self.rodar(motor, 4)
        self.assertEqual([m["arquivo"] for m in dados["mutantes"]], ["m.py", "n.py", "o.py"])
        self.assertLessEqual(max(m["ativos"] for m in dados["mutantes"]), 4)

    def test_arquivo_com_quase_todas_as_linhas_usa_todos_os_nucleos(self):
        self.preparar("m", "n")
        self.escrever("n.py", "x = 2\n" * 14)
        dados = self.rodar(lambda pedido: self.morto(pedido, copias=len(pedido.copias)), 4)
        self.assertEqual([(m["arquivo"], m["copias"]) for m in dados["mutantes"]], [("m.py", 4), ("n.py", 4)])

    def test_cota_segue_as_linhas_e_nunca_deixa_um_nucleo_solto(self):
        casos = {(4, 1, 2): 2, (4, 5, 8): 4, (8, 5, 8): 5, (8, 1, 8): 2, (3, 1, 9): 3, (2, 1, 9): 2, (8, 7, 8): 8}
        for (livres, peso, resto), cota in casos.items():
            with self.subTest(livres=livres, peso=peso, resto=resto):
                self.assertEqual(aqui.juntos.cota(livres, peso, resto), cota)

    def test_teste_que_nao_roda_duas_vezes_ao_mesmo_tempo_mede_cada_arquivo_sozinho(self):
        self.preparar("m", "n")
        uso = self.pasta / "em-uso"
        for nome in ("m", "n"):
            corpo = f"os.mkdir({str(uso)!r})\n        time.sleep(0.5)\n        os.rmdir({str(uso)!r})\n"
            self.escrever(f"test_{nome}.py", CASO.format(nome).replace("import unittest", "import os, time, unittest"))
            with (self.raiz / f"test_{nome}.py").open("a") as teste:
                teste.write(f"        {corpo}")
        dados = self.rodar(lambda pedido: self.morto(pedido, processo=os.getpid(), copias=len(pedido.copias)), 4)
        self.assertEqual(dados["problemas"], [])
        medidos = [(m["arquivo"], m["processo"], m["copias"]) for m in dados["mutantes"]]
        self.assertEqual(medidos, [("m.py", os.getpid(), 1), ("n.py", os.getpid(), 1)])

    def test_vizinho_comum_que_nao_roda_junto_continua_na_medicao(self):
        uso = self.pasta / "em-uso"
        self.escrever(
            "test_dos_dois.py",
            "import os, time, unittest\nimport m, n\n\n\nclass T(unittest.TestCase):\n    def test_b(self):\n"
            f"        os.mkdir({str(uso)!r})\n        time.sleep(1)\n        os.rmdir({str(uso)!r})\n",
        )
        self.preparar("m", "n")
        dados = self.rodar(self.morto, 4)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual([i.get("fora") for i in dados["arquivos"]], [None, None])
        self.assertEqual([m["arquivo"] for m in dados["mutantes"]], ["m.py", "n.py"])

    def test_processo_que_morre_reprova_e_nao_perde_o_outro_arquivo(self):
        self.preparar("m", "n")

        def motor(pedido):
            if pedido.arquivo == "m.py":
                os._exit(3)
            return self.morto(pedido)

        dados = self.rodar(motor, 4)
        self.assertEqual([m["arquivo"] for m in dados["mutantes"]], ["n.py"])
        self.assertIn("m.py morreu sem devolver", dados["problemas"][0])

    def test_copia_suja_em_um_arquivo_descarta_so_ele_e_interrompe(self):
        self.preparar("m", "n", "o")

        def motor(pedido):
            self.marcar(pedido)
            if pedido.arquivo == "m.py":
                (pedido.copia / "m.py").write_text("x = 3\n")
            else:
                time.sleep(1)
            return self.morto(pedido)

        dados = self.rodar(motor, 4)
        self.assertEqual([m["arquivo"] for m in dados["mutantes"]], ["n.py"])
        self.assertIn("medição interrompida em m.py", dados["problemas"][0])
        self.assertFalse((self.marcas / "o.py").exists())


if __name__ == "__main__":
    unittest.main()
