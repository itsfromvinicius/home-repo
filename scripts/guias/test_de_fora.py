from scripts.guias.arvore import Falha
from scripts.guias.selecao import GUIAS, selecionar
from scripts.guias.test_guias import CLI, Repositorio


class GuiasDaCasa(Repositorio):
    def test_tela_mudou_aponta_o_guia_de_posts_sem_perder_video(self):
        guia = ".agents/skills/verify-home/features/posts.md"
        tela = "scripts/posts_x/telas/mesa.mjs"
        self.escrever(guia, "Abra\n`scripts/posts_x/telas`\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        saida = self.mudar(tela, "scripts/video/kit/solta.py")
        self.assertEqual(self.motivos(saida, tela), {(guia, "cita a pasta"): [2]})
        self.assertIn("scripts/video/kit/solta.py", self.nomes(saida, "conferir"))
        self.assertEqual(selecionar(self.raiz, "antes", pasta=GUIAS)["nada"], [{"arquivo": tela}])


class ArquivosDeForaDoVideo(Repositorio):
    def usar(self, fonte, *arquivos):
        self.escrever("scripts/video/interno.py", fonte)
        for arquivo in arquivos:
            self.escrever(arquivo, "x\n")
        self.gravar()
        self.git("tag", "-f", "antes")

    def test_caminho_escrito_no_codigo_nao_e_mudanca_alheia(self):
        fonte = (
            'DOC = "docs/voto.md"\nMOLDE = "docs/moldes/*.json"\nREGRAS = os.path.join("docs", "video", "regras")\n'
            'COPY = Path(__file__).parents[3] / "docs" / "video" / "copy.md"\n'
            'PERGUNTAS = COPY.parent / "revisor" / "perguntas.md"\nPASTA = COPY / "outra" / nome / "docs"\nTUDO = pagina.route("**/*")\n'
        )
        usados = [
            "docs/moldes/a.json",
            "docs/video/copy.md",
            "docs/video/regras/a.json",
            "docs/video/revisor/perguntas.md",
            "docs/voto.md",
        ]
        alheios = ["docs/comum.md", "docs/moldes/a.txt", "docs/video/outro.md", "docs/video/regras-velhas.json"]
        self.usar(fonte, *usados, *alheios)
        saida = self.mudar(*usados, *alheios)
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), usados)
        self.assertEqual(self.nomes(saida, "nada"), alheios)

    def test_renomear_o_que_o_video_ainda_importa_nao_e_mudanca_alheia(self):
        self.usar("from scripts import outro\n")
        self.git("mv", "scripts/outro.py", "scripts/novo.py")
        saida = self.selecionar()
        self.assertEqual(saida["cobertura_desconhecida"], [{"arquivo": "scripts/novo.py", "antes": "scripts/outro.py"}])

    def test_init_do_pacote_importado_nao_e_mudanca_alheia(self):
        self.usar("from scripts.comum.peca import x\n", "scripts/comum/__init__.py")
        saida = self.mudar("scripts/comum/__init__.py")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/comum/__init__.py"])

    def test_fonte_que_nao_e_utf8_recusa(self):
        (self.raiz / "scripts/video/interno.py").write_bytes(b"x = '\xff'\n")
        with self.assertRaises(Falha):
            self.mudar("scripts/outro.py")

    def test_comandos_novos_so_aparecem_na_cli(self):
        self.escrever("scripts/video/cli.py", CLI.replace('{"revisar":', '{"extra": portao, "revisar":'))
        saida = self.mudar("scripts/outro.py")
        self.assertEqual(saida["nada"], [{"arquivo": "scripts/outro.py"}])
