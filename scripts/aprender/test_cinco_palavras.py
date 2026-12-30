import contextlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.aprender import vazamento as trava
from scripts.aprender.amostra import LISTAS

QUATRO = " ".join(("girassois", "azuis", "navegam", "devagar"))
CINCO = f"{QUATRO} hoje"
SEIS = f"{CINCO} cedo"


class CincoPalavras(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(trava, "mensagens", return_value=[SEIS]))
        self.publicas = self.enterContext(mock.patch.object(trava, "_publicadas", return_value=set()))

    def recusas(self, linhas):
        def indice(comando, tipo, objeto):
            self.assertEqual((comando, tipo), ("cat-file", "blob"))
            textos = {n: texto for nome, n, texto in linhas if objeto == f":0:{nome}"}
            return "\n".join(textos.get(n, "outro") for n in range(1, max(textos) + 1))

        with mock.patch.object(trava, "_git", indice):
            return list(trava._nas_mensagens(linhas, None, None))

    def test_separadores_e_caminho(self):
        for separador in ("/ ", "/", ", ", "; ", " "):
            with self.subTest(separador=separador):
                texto = CINCO.replace(" ", separador, 1)
                self.assertTrue(self.recusas([("a.py", 1, texto)]))
        self.assertFalse(self.recusas([("a.py", 1, "pasta/" + CINCO.replace(" ", ".py ", 1))]))
        self.assertTrue(self.recusas([("a.py", 1, CINCO.replace(" ", " ./pasta/x.py ", 1))]))

    def test_janela_no_indice_toca_a_linha_acrescida(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(pasta))
        trava._git("init", "-q")
        for i in range(1, 5):
            a = " ".join(CINCO.split()[:i])
            b = " ".join(CINCO.split()[i:])
            for antes, depois, linha in ((a, f"{a}\n{b}", 2), (b, f"{a}\n{b}", 1), (CINCO, f"{CINCO}\nx", None)):
                with self.subTest(i=i, linha=linha):
                    arquivo = Path("a.py")
                    arquivo.write_text(antes + "\n")
                    trava._git("add", ".")
                    base = trava._git("write-tree").strip()
                    arquivo.write_text(depois + "\n")
                    trava._git("add", ".")
                    arquivo.write_text("outro\n")
                    feitas = list(trava._nas_mensagens(trava.acrescidas(base), None, None))
                    self.assertEqual([n for _, n, _ in feitas], [linha] if linha else [])

    def test_nome_ilegivel_no_indice_preserva_curtas(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(pasta))
        trava._git("init", "-q")
        base = trava._git("write-tree").strip()
        for nome in (b"a\t.py", b"a\xff.py"):
            Path(os.fsdecode(nome)).write_text(QUATRO + "\n")
        trava._git("add", ".")
        achados = list(trava._nas_mensagens(trava.acrescidas(base), None, None))
        self.assertEqual([nome for nome, _, _ in achados], ["", ""])

    def test_quatro_e_cinco_em_cada_extensao(self):
        for extensao in "py js mjs ts tsx css html sh json yml yaml".split():
            caminho = f"pasta/caso.{extensao}"
            with self.subTest(extensao=extensao):
                for n in (2, 3, 4):
                    curta = " ".join(QUATRO.split()[:n])
                    self.assertFalse(self.recusas([(caminho, 1, f'x = "{curta}"')]))
                self.assertTrue(self.recusas([(caminho, 1, CINCO)]))

    def test_textos_e_desconhecidos_preservam_curtas(self):
        for caminho in ("a.md", "a.txt", "a.py.txt", "a.rs", "a", "", "a.PY", trava.MENSAGEM):
            for n in (2, 3, 4):
                with self.subTest(caminho=caminho, n=n):
                    self.assertTrue(self.recusas([(caminho, 1, " ".join(QUATRO.split()[:n]))]))

    def test_nao_emenda_arquivos_nem_linhas_distantes(self):
        self.assertFalse(self.recusas([("a.py", 3, QUATRO), ("b.py", 4, "hoje"), ("a.py", 5, "hoje")]))

    def test_quebrar_em_duas_linhas_nao_esconde_cinco(self):
        palavras = CINCO.split()
        for i in range(1, 5):
            with self.subTest(i=i):
                linhas = [("a.py", 4, " ".join(palavras[i:])), ("a.py", 3, " ".join(palavras[:i]))]
                self.assertTrue(self.recusas(linhas))

    def test_precisa_publicar_cada_janela_inteira(self):
        linhas = [("a.py", 1, SEIS)]
        with mock.patch.object(trava, "_arquivos_publicados", return_value=[("a.py", [CINCO])]):
            self.publicas.side_effect = lambda candidatas: trava._no_commit(candidatas, "fixture")
            self.assertTrue(self.recusas(linhas))
        with mock.patch.object(trava, "_arquivos_publicados", return_value=[("a.py", [SEIS])]):
            self.assertFalse(self.recusas(linhas))

    def test_publicacao_respeita_arquivo_ordem_e_extensao(self):
        a, b = CINCO.rsplit(" ", 1)
        self.publicas.side_effect = lambda candidatas: trava._no_commit(candidatas, "fixture")
        for arquivos in (
            [("a.py", [a]), ("b.py", [b])],
            [("a.py", [b, a])],
            [("a.md", [a, b])],
            [("a.PY", [a, b])],
            [("a\t.py", [a, b])],
            [("a\ufffd.py", [a, b])],
        ):
            with (
                self.subTest(arquivos=arquivos),
                mock.patch.object(trava, "_arquivos_publicados", return_value=arquivos),
            ):
                self.assertTrue(self.recusas([("teste.py", 1, CINCO)]))
        for extensao in trava.EXTENSOES:
            dados = [("a" + extensao, CINCO.split())]
            with self.subTest(extensao=extensao), mock.patch.object(trava, "_arquivos_publicados", return_value=dados):
                self.assertFalse(self.recusas([("teste.py", 1, CINCO)]))

    def test_quatro_e_cinco_publicadas_em_arquivos_diferentes(self):
        candidatas = {QUATRO, CINCO}
        arquivos = [("a.md", [QUATRO]), ("a.py", CINCO.split())]
        for ordem in (arquivos, arquivos[::-1]):
            with self.subTest(ordem=ordem), mock.patch.object(trava, "_arquivos_publicados", return_value=ordem):
                self.assertEqual(trava._no_commit(candidatas, "fixture"), candidatas)

    def test_lista_e_nome_em_codigo_curto(self):
        with tempfile.TemporaryDirectory() as pasta:
            persona = Path(pasta)
            (persona / "terceiros.txt").write_text("Sicrana\n")
            (persona / "sensiveis.json").write_text(json.dumps(LISTAS | {"das_conversas": ["berinjela"]}))
            linhas = [("a.py", 1, "Sicrana berinjela")]
            self.assertEqual(len(list(trava._nas_listas(linhas, persona))), 2)

    def test_renomeacao_usa_destino_com_espaco_e_aspas(self):
        def git(*args):
            return subprocess.check_output(["git", *args], text=True).strip()

        with tempfile.TemporaryDirectory() as pasta, contextlib.chdir(pasta):
            git("init", "-q")
            for nome in ("velho.py", "velho.md"):
                Path(nome).write_text(nome * 60 + "\n")
            git("add", ".")
            base = git("write-tree")
            destinos = {'novo "teste".py': "velho.md", "novo texto.md": "velho.py"}
            for novo, velho in destinos.items():
                git("mv", velho, novo)
                with Path(novo).open("a") as arquivo:
                    arquivo.write(QUATRO + "\n")
            git("add", ".")
            linhas = list(trava.acrescidas(base))
            self.assertEqual({nome for nome, _, _ in linhas}, set(destinos))
            achados = list(trava._nas_mensagens(linhas, None, None))
            self.assertEqual([nome for nome, _, _ in achados], ["novo texto.md"])
