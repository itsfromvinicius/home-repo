import unittest

from scripts.mutar import ligados
from scripts.mutar.apoio_de_teste_mutar import Repo

PACOTE = {"scripts__p____init__": "", "scripts__p__alvo": "x = 1\n"}


class Ligados(Repo):
    def ligar(self, *mudados, **arquivos):
        self.commitar(**arquivos)
        return ligados.testes_ligados(self.raiz, list(mudados))

    def test_formas_de_importar(self):
        testes = {
            "scripts__p__test_de": "from scripts.p import alvo\n",
            "scripts__p__test_ponto": "import scripts.p.alvo\n",
            "scripts__p__test_solto": "import alvo\n",
            "scripts__p__test_relativo": "from . import alvo\n",
            "scripts__p__test_nome": "A = 'alvo.py'\n",
            "scripts__p__test_modulo": "A = ['-m', 'scripts.p.alvo']\n",
            "scripts__p__test_outro": "import os\n",
        }
        achados = self.ligar("scripts/p/alvo.py", **PACOTE, **testes)["scripts/p/alvo.py"]
        self.assertEqual(
            achados, [f"scripts/p/test_{n}.py" for n in ("de", "modulo", "nome", "ponto", "relativo", "solto")]
        )

    def test_nome_solto_so_vale_de_quem_esta_acima(self):
        testes = {"scripts__test_cima": "A = 'alvo.py'\n", "scripts__q__test_lado": "A = 'alvo.py'\n"}
        arquivos = PACOTE | testes
        self.assertEqual(self.ligar("scripts/p/alvo.py", **arquivos)["scripts/p/alvo.py"], ["scripts/test_cima.py"])

    def test_apoio_de_teste_conta_e_o_modulo_do_meio_nao(self):
        arquivos = {
            "scripts__p__apoio_de_teste": "from scripts.p import alvo\n",
            "scripts__p__meio": "from scripts.p import alvo\n",
            "scripts__p__test_a": "from scripts.p import apoio_de_teste\n",
            "scripts__p__test_b": "from scripts.p import meio\n",
        }
        self.assertEqual(
            self.ligar("scripts/p/alvo.py", **PACOTE, **arquivos), {"scripts/p/alvo.py": ["scripts/p/test_a.py"]}
        )

    def test_sem_import_direto_vale_o_homonimo_que_alcanca(self):
        arquivos = {
            "scripts__p__porta": "def abrir():\n    return module('alvo')\n",
            "scripts__p__test_alvo": "from scripts.p import porta\n",
            "scripts__p__test_porta": "from scripts.p import porta\n",
        }
        achados = self.ligar("scripts/p/alvo.py", **PACOTE, **arquivos)
        self.assertEqual(achados, {"scripts/p/alvo.py": ["scripts/p/test_alvo.py"]})

    def test_sem_homonimo_sobe_ate_o_importador_mais_perto(self):
        arquivos = {
            "scripts__p__meio": "from scripts.p import alvo\n",
            "scripts__p__topo": "from scripts.p import meio\n",
            "scripts__p__test_longe": "from scripts.p import topo\n",
            "scripts__p__test_perto": "from scripts.p import meio\n",
        }
        achados = self.ligar("scripts/p/alvo.py", **PACOTE, **arquivos)
        self.assertEqual(achados, {"scripts/p/alvo.py": ["scripts/p/test_perto.py"]})

    def test_conjunto_maior_soma_os_testes_de_quem_importa_direto(self):
        arquivos = {
            "scripts__p__meio": "def levar():\n    return module('alvo')\n",
            "scripts__p__topo": "from scripts.p import meio\n",
            "scripts__p__test_alvo_borda": "from scripts.p import topo\n",
            "scripts__p__test_direto": "from scripts.p import alvo\n",
            "scripts__p__test_meio": "from scripts.p import meio\n",
            "scripts__p__test_longe": "from scripts.p import topo\n",
        }
        self.commitar(**PACOTE, **arquivos)
        achados = ligados.testes_dos_importadores(self.raiz, ["scripts/p/alvo.py"])
        esperado = [f"scripts/p/test_{n}.py" for n in ("alvo_borda", "direto", "meio")]
        self.assertEqual(achados, {"scripts/p/alvo.py": esperado})

    def test_ninguem_importa(self):
        self.assertEqual(self.ligar("scripts/p/alvo.py", **PACOTE), {"scripts/p/alvo.py": []})

    def test_teste_em_js_por_caminho_relativo(self):
        self.escrever("web/a.mjs", "export const a = 1\n")
        self.escrever("web/a.test.mjs", "import { a } from './a.mjs'\n")
        self.escrever("web/b.ts", "export const b = 1\n")
        self.escrever("web/c.test.mjs", "const b = require('./b')\n")
        achados = self.ligar("web/a.mjs", "web/b.ts")
        self.assertEqual(achados, {"web/a.mjs": ["web/a.test.mjs"], "web/b.ts": ["web/c.test.mjs"]})


if __name__ == "__main__":
    unittest.main()
