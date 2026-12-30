import json
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.coletor import guarda
from scripts.posts_x import marcas_do_robo, robo_pc, site, vps_partes, vps_postar, vps_tela
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_ultima_conferencia import ComBarra


class AntesDoClique(DoApp):
    def setUp(self):
        super().setUp()
        self.casa = self.pasta / "executor"
        self.casa.mkdir()
        self.robo = SimpleNamespace(pasta=self.pasta, casa=self.casa, base="http://localhost")
        self.feito = {"numero": "a", "achados": {}, "videos": {}, "clicou": False}
        self.pagina = Mock()
        self.robo.navegador = lambda: nullcontext(self.pagina)
        self.partes = vps_partes.ler(self.pasta, "a")
        self.arquivo = self.casa / f"tentativa-a-{vps_partes.selo(self.partes)}"
        self.marcas = []

    def enviar(self, montar=False):
        def ao_clicar(pagina, partes):
            marca = self.arquivo.read_text() if self.arquivo.exists() else None
            self.marcas.append((pagina, partes, marca))

        with (
            patch.object(vps_tela, "abrir"),
            patch.object(vps_tela, "montar"),
            patch.object(vps_tela, "conferir"),
            patch.object(vps_tela, "sem_aviso"),
            patch.object(vps_tela.vps_vigia, "vigiar", return_value=[]),
            patch.object(vps_tela, "clicar", ao_clicar),
            patch.object(vps_tela, "confirmar") as confirmar,
        ):
            if montar:
                self.feito = vps_postar._no_x(self.robo, "a", self.partes, clicar=True)
                self.assertEqual(self.feito["motivo"], "")
            else:
                vps_postar._clicar_e_confirmar(self.robo, self.pagina, self.partes, self.feito)
        confirmar.assert_called_once_with(self.pagina, self.robo.base, self.partes, {})

    def test_o_clique_unico_ja_encontra_a_marca_na_tentativa_desta_versao(self):
        self.arquivo.write_text("montado")
        self.enviar(montar=True)
        self.assertEqual(self.marcas, [(self.pagina, self.partes, "montado\nCLIQUE")])
        self.assertTrue(self.feito["clicou"])
        self.assertEqual(self.arquivo.read_text(), "montado\nCLIQUE")

    def test_textos_antes_e_depois_na_ordem_alfabetica_nao_geram_tentativa(self):
        for texto in ("aaa", "zzz"):
            self.versao(texto=texto)
            with self.assertRaisesRegex(site.TelaDiferente, "mudou enquanto"):
                self.enviar()
            self.assertFalse(self.feito["clicou"])
            self.assertEqual(self.marcas, [])
            self.assertEqual(list(self.casa.iterdir()), [])


TENTAR_NOTA = """
import fcntl, os, sys
with open(sys.argv[1], 'a+') as notas:
    try:
        fcntl.flock(notas, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('ocupado')
    else:
        notas.seek(0)
        notas.read()
        print(sys.argv[2], file=notas, flush=True)
        os.fsync(notas.fileno())
        print('gravou')
"""


class Reserva(ComBarra, DoApp):
    def setUp(self):
        super().setUp()
        self.outro_post("One")
        with self.escritor(""):
            pass
        self.notas = self.pasta / "notas.jsonl"
        self.linha = json.dumps({"tipo": "nota", "evento": "n", "texto": "wait", "ponto": {"versao": "b@1"}})

    def escrever(self):
        comando = [sys.executable, "-c", TENTAR_NOTA, str(self.notas), self.linha]
        return subprocess.check_output(comando, text=True, timeout=10).strip()

    def reservar(self):
        with (
            patch.object(robo_pc, "_selo_do_robo", return_value="fake"),
            patch.object(robo_pc, "lancar", return_value=True),
        ):
            self.pedir("agora", id="b", caminho="site", ciente=True)

    def conferir_gravacao(self, fase, acao):
        trocar = guarda.trocar
        tentativas = []

        def durante(caminho, dados, *args, **kwargs):
            if caminho == self.pasta / marcas_do_robo.ESTADO and json.loads(dados)["b"]["fase"] == fase:
                tentativas.append(self.escrever())
            return trocar(caminho, dados, *args, **kwargs)

        with patch.object(guarda, "trocar", durante):
            acao()
        self.assertEqual(tentativas, ["ocupado"])
        self.assertEqual(marcas_do_robo.ler(self.pasta)["b"]["fase"], fase)
        self.assertEqual(self.notas.read_text(), "")
        self.assertEqual(self.escrever(), "gravou")
        self.assertEqual(self.notas.read_text().splitlines(), [self.linha])

    def test_reserva_bloqueia_escritor_ate_persistir(self):
        self.conferir_gravacao("esperando", self.reservar)

    def test_chamada_bloqueia_escritor_ate_persistir(self):
        self.reservar()
        ficha = robo_pc.ver(self.pasta, "b")
        with patch.object(robo_pc, "_chamar", return_value=("saiu", "", [])) as chamar:
            self.conferir_gravacao("chamando", lambda: robo_pc._uma_vez(self.pasta, "b", ficha))
        chamar.assert_called_once()
