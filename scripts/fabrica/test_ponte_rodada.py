import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.fabrica import ponte_rodada as ponte, rodada


class Ponte(unittest.TestCase):
    def setUp(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(chdir(raiz))
        self.enterContext(
            patch.dict(os.environ, LAVISH_AXI_STATE_DIR=str(raiz), ENTREVISTA_ORIGEM="https://local.invalid/")
        )
        self.pasta = raiz / ".lavish"
        self.arquivo = self.pagina(2)
        self.atual = rodada.Rodada("wayfinder", 2, "largura", "Prazo?", 15)
        self.git = Mock()
        self.enterContext(patch.object(ponte.etapa, "privacidade"))
        self.chamar = self.enterContext(patch.object(ponte.subprocess, "run", side_effect=self.executar))
        self.avisos = []
        self.estado([])

    def executar(self, comando, **opcoes):
        if comando[0] == "lavish-axi":
            saida = "http://localhost/session/abc123" if opcoes.get("capture_output") else None
            if saida and not opcoes.get("text"):
                saida = saida.encode()
            return subprocess.CompletedProcess(comando, 0, stdout=saida)
        self.avisos.append(comando[2:])

    def pagina(self, numero):
        return self.pasta / f"entrevista-7-{numero}" / "index.html"

    def estado(self, pedidos):
        sessoes = {}
        for pasta in ["!outra", "z-outra"]:
            sessoes[pasta] = dict(file=pasta, prompts=[dict(tag="entrevista", prompt="alheia")])
        sessoes["atual"] = dict(file=str(self.arquivo), prompts=pedidos)
        Path("state.json").write_text(json.dumps(dict(sessions=sessoes)))

    def atender(self):
        ponte.atender(self.git, 7, self.atual)

    def test_notifica_uma_vez_e_publica_apenas_a_resposta_da_pagina_certa(self):
        self.atender()
        self.assertIn("<form>", self.arquivo.read_text())
        self.git.pedir.assert_not_called()
        self.estado([dict(tag=t, prompt=t) for t in ("anotação", "nota", "entrevista")])
        self.atender()
        self.assertEqual(
            self.avisos, [["tell", "chief", "Entrevista entrevista-7-2: https://local.invalid/session/abc123"]]
        )
        self.git.pedir.assert_called_once_with("POST", "issues/7/comments", {"body": "Rodada 2: entrevista"})

    def test_fecha_formularios_obsoletos_e_so_reescreve_quando_muda(self):
        for i in (1, 3):
            arquivo = self.pagina(i)
            arquivo.parent.mkdir(parents=True)
            arquivo.write_text("antiga")
        self.atender()
        for i in (1, 3):
            self.assertIn("Rodada anterior", self.pagina(i).read_text())
            self.assertNotIn("<form>", self.pagina(i).read_text())
        os.utime(self.arquivo, (1, 1))
        self.atender()
        self.assertEqual(self.arquivo.stat().st_mtime, 1)
        for texto in ("Antes?", "Depois?"):
            self.atual.texto = texto
            self.atender()
            self.assertIn(texto, self.arquivo.read_text())
        self.atual.resposta = "sim"
        Path("state.json").unlink()
        self.atender()
        self.assertNotIn("<form>", self.arquivo.read_text())
        self.assertIn("respondida", self.arquivo.read_text())
        self.arquivo.unlink()
        self.atender()
        self.assertFalse(self.arquivo.exists())

    def test_caminho_claro_nao_abre_entrevista(self):
        self.atual.fase = "claro"
        self.atender()
        self.chamar.assert_not_called()
        self.assertFalse(self.arquivo.exists())

    def test_expiracao_permite_retomar_sem_duplicar_aviso(self):
        def executar(comando, **opcoes):
            duracao = abertura if comando[0] == "lavish-axi" else aviso
            if duracao > opcoes.get("timeout", float("inf")):
                raise subprocess.TimeoutExpired(comando, opcoes["timeout"])
            return self.executar(comando, **opcoes)

        self.chamar.side_effect = executar
        for abertura, aviso in ((45.5, 0), (0, 120.5)):
            with self.subTest(abertura=abertura, aviso=aviso), self.assertRaises(subprocess.TimeoutExpired):
                self.atender()
            self.assertFalse(self.avisos)
            self.git.pedir.assert_not_called()
        abertura, aviso = 44.5, 119.5
        try:
            self.atender()
            self.atender()
        except subprocess.TimeoutExpired:
            self.fail("A entrevista expirou antes do prazo de abertura ou de entrega do aviso")
        self.assertEqual(len(self.avisos), 1)

    def test_falha_na_abertura_ou_no_aviso_nao_marca_como_enviado(self):
        def falhar(comando, **opcoes):
            if (comando[0] == "lavish-axi") == abertura:
                resultado = subprocess.CompletedProcess(comando, 1, stdout="/session/abc123")
                if opcoes.get("check"):
                    resultado.check_returncode()
                return resultado
            return self.executar(comando, **opcoes)

        for abertura in (True, False):
            self.chamar.side_effect = falhar
            with self.subTest(abertura=abertura), self.assertRaises(subprocess.CalledProcessError):
                self.atender()
        self.chamar.side_effect = self.executar
        self.atender()
        self.assertEqual(len(self.avisos), 1)


class Sigilo(unittest.TestCase):
    def test_endereco_da_sessao_chega_ao_destino_sem_vazar_no_terminal(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        abrir = raiz / "lavish-axi"
        abrir.write_text("#!/bin/sh\necho /session/abc123\n")
        abrir.chmod(0o700)
        (raiz / "scripts").mkdir()
        (raiz / "scripts/crew.py").write_text(
            "import sys, pathlib\n"
            "aviso = sys.argv[-1]\n"
            "pathlib.Path('entregue').write_text(aviso)\n"
            "print(aviso)\n"
            "print(aviso, file=sys.stderr)\n"
        )
        (raiz / "state.json").write_text('{"sessions": {}}')
        codigo = (
            "import runpy, sys, pathlib; "
            "pagina = runpy.run_path(sys.argv[1], run_name='scripts.fabrica.ponte_rodada')['pagina_vps']; "
            "pagina(pathlib.Path('entrevista/index.html'), 'Prazo?', False)"
        )
        resultado = subprocess.run(
            [sys.executable, "-c", codigo, str(ponte.__file__)],
            cwd=raiz,
            env=dict(
                PATH=str(raiz),
                PYTHONPATH=str(Path(__file__).resolve().parents[2]),
                LAVISH_AXI_STATE_DIR=str(raiz),
                ENTREVISTA_ORIGEM="https://local.invalid",
            ),
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertIn("https://local.invalid/session/abc123", (raiz / "entregue").read_text())
        self.assertNotIn("abc123", resultado.stdout + resultado.stderr)


class Varredura(unittest.TestCase):
    def test_carregar_a_ponte_sem_executar_nao_consulta_github(self):
        with (
            patch("scripts.freios.github_api.Cliente") as cliente,
            patch.object(ponte.entrada, "gh", return_value={"id": 8}) as gh,
        ):
            cliente.return_value.pedir.return_value = []
            runpy.run_path(ponte.__file__)
        gh.assert_not_called()
        cliente.return_value.pedir.assert_not_called()

    def test_duas_etiquetas_paginadas_sem_pr(self):
        git = Mock()
        paginas = {}
        for i, tipo in enumerate(("grilling", "wayfinder")):
            rota = f"issues?labels=agent:{tipo}&state=all&per_page=100&page="
            paginas[rota + "1"] = [dict(pull_request={}, number=0)] * 99 + [dict(number=i + 1)]
            paginas[rota + "2"] = [dict(pull_request={}, number=0)] * 98 + [dict(number=i + 3)]
        git.pedir.side_effect = lambda metodo, rota: paginas.pop(rota)
        git.todas.return_value = []
        with (
            patch("scripts.freios.github_api.Cliente", return_value=git),
            patch.object(ponte.entrada, "gh", return_value={"id": 8}),
        ):
            runpy.run_path(ponte.__file__, run_name="__main__")
        self.assertCountEqual(
            [c.args[0] for c in git.todas.call_args_list], [f"issues/{n}/comments" for n in range(1, 5)]
        )
