import datetime
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.fabrica import no_ar

HOJE = datetime.date(2026, 12, 26)


class NoAr(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa = Path(pasta.name)
        self.raiz = self.casa / "repo"
        self.por("repo/scripts/video/__init__.py")
        self.por("repo/scripts/video/solto.py")
        self.por("repo/scripts/video/cor.py", "from . import luz\n")
        self.por("repo/scripts/video/luz.py", "NOME = 1\n")
        self.por("repo/scripts/posts/app.py", "from scripts.video.cor import pinta\n")

    def por(self, caminho, texto=""):
        arquivo = self.casa / caminho
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")

    def servico(self, texto):
        self.por("unidades/x.service", "[Service]\n" + texto)
        return no_ar.medir(self.casa / "unidades", self.casa, self.raiz)

    def vivos(self, usa, novos=()):
        return no_ar.no_ar(self.raiz, {"usa": usa}, novos)

    def test_segue_os_imports_ate_o_fim(self):
        vivos = self.vivos(["scripts.posts.app"])
        self.assertLessEqual({"scripts/posts/app.py", "scripts/video/cor.py", "scripts/video/luz.py", "scripts/video/__init__.py"}, vivos)
        self.assertNotIn("scripts/video/solto.py", vivos)

    def test_segue_o_que_e_chamado_por_comando(self):
        self.por("repo/scripts/posts/app.py", 'import subprocess\nsubprocess.run(["python3", "-m", "scripts.video.solto"])\n')
        self.assertIn("scripts/video/solto.py", self.vivos(["scripts/posts/app.py"]))

    def test_crew_conta_sem_estar_na_lista(self):
        self.por("repo/scripts/crew_x.py", "import scripts.video.solto\n")
        self.assertIn("scripts/video/solto.py", self.vivos([]))

    def test_arquivo_novo_que_o_servico_ja_espera(self):
        self.por("repo/scripts/posts/app.py", "try:\n    import scripts.video.extra\nexcept ImportError:\n    pass\n")
        self.assertIn("scripts/video/extra.py", self.vivos(["scripts.posts.app"], ["scripts/video/extra.py"]))

    def test_arquivo_chamado_pelo_nome_solto(self):
        for texto in ('Path(__file__).with_name("solto.py")\n', 'os.path.join(PASTA, "solto.py")\n', 'f"{PASTA}/video/solto.py"\n',
                      'RODA = "python3 solto.py --ja"\n', 'x = "../video/solto.py"\n', "x = './solto.py'\n"):
            with self.subTest(texto=texto):
                self.por("repo/scripts/video/luz.py", texto)
                self.assertIn("scripts/video/solto.py", self.vivos(["scripts.posts.app"]))

    def test_nome_parecido_nao_prende(self):
        self.por("repo/scripts/video/luz.py", 'x = "solto.py"\n')
        self.por("repo/scripts/video/muito_solto.py")
        self.assertNotIn("scripts/video/muito_solto.py", self.vivos(["scripts.posts.app"]))

    def test_le_o_servico_pelo_modulo_pelo_caminho_e_por_script_de_fora(self):
        self.assertIn("scripts.posts.app", self.servico("ExecStart=/usr/bin/python3 -m scripts.posts.app --porta 1\n"))
        self.assertIn("scripts/posts/app.py", self.servico(f"ExecStart=/usr/bin/python3 {self.raiz}/scripts/posts/app.py\n"))
        self.por("fora/vigia.py", "from scripts.video import luz\n")
        self.assertIn("scripts.video", self.servico("ExecStart=/usr/bin/python3 %h/fora/vigia.py\n"))

    def test_conta_o_que_a_copia_do_servico_usa_a_mais(self):
        self.por("copia/scripts/posts/app.py", "import scripts.video.solto\n")
        self.por("copia/scripts/video/solto.py")
        usa = self.servico("WorkingDirectory=%h/copia\nExecStart=/usr/bin/python3 -m scripts.posts.app\n")
        self.assertIn("scripts/video/solto.py", self.vivos(usa))

    def test_dado_ao_lado_do_que_esta_no_ar(self):
        vivos = {"scripts/video/cor.py"}
        self.assertTrue(no_ar.preso("scripts/video/limiares.json", vivos))
        self.assertFalse(no_ar.preso("scripts/video/solto.py", vivos))

    def test_o_aviso_diz_o_que_um_servico_usa_e_se_a_lista_venceu(self):
        boa = {"medida": "2026-12-20", "usa": ["scripts.posts.app"]}
        caminhos = ["scripts/video/cor.py", "scripts/video/solto.py"]
        self.assertEqual(no_ar.avisos(self.raiz, boa, caminhos, HOJE), ["um serviço ligado usa scripts/video/cor.py"])
        for ruim in ({}, {**boa, "medida": "2026-12-01"}, {**boa, "medida": "2027-01-01"}, {**boa, "medida": "ontem"}, {**boa, "usa": []}):
            with self.subTest(lista=ruim):
                self.assertIn("a lista do que está no ar", no_ar.avisos(self.raiz, ruim, caminhos, HOJE)[0])

    def test_a_lista_do_repositorio_prende_o_coletor_e_o_crew(self):
        raiz = no_ar.LISTA.parents[2]
        vivos = no_ar.no_ar(raiz, json.loads(no_ar.LISTA.read_text(encoding="utf-8")))
        self.assertIn("scripts/coletor/__main__.py", vivos)
        self.assertIn("scripts/crew.py", vivos)
        self.assertLessEqual({"scripts/video/vigia_da_etapa.py", "scripts/video/tela/ler.py"}, vivos)


if __name__ == "__main__":
    unittest.main()
