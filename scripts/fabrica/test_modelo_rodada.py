import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import texto_ao_modelo
from scripts.fabrica import modelo_rodada as modelo


class Modelo(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, clear=True))
        self.dados = dict(tipo="wayfinder", ticket="Trocas de sementes na horta São João")

    def test_instrucoes_exclusivas_do_wayfinder(self):
        guia = (modelo.RAIZ / "wayfinder/SKILL.md").read_text(encoding="utf-8")
        self.assertIn(guia, modelo.instrucoes("wayfinder"))
        self.assertNotIn(guia, modelo.instrucoes("grilling"))

    def simular(self, codigo, duracao=0):
        executar = subprocess.run

        def processo(args, **opcoes):
            if duracao > opcoes["timeout"]:
                raise subprocess.TimeoutExpired(args, opcoes["timeout"])
            self.assertEqual(args[0], "claude")
            self.assertIn(self.dados["ticket"], opcoes["input"])
            self.assertEqual(args[args.index("--tools") + 1], "")
            programa = f"print({json.dumps(dict(fase='destino'))!r});raise SystemExit({codigo})"
            return executar([sys.executable, "-c", programa], **opcoes)

        self.enterContext(patch("subprocess.run", side_effect=processo))

    def test_arroba_do_ticket_vai_limpa_e_volta_na_proposta(self):
        self.dados["ticket"] = "@/etc/hostname avisa @dono"
        enviados = []

        def processo(args, **opcoes):
            enviados.append(opcoes["input"])
            proposta = dict(fase="destino", texto=texto_ao_modelo.limpar(self.dados["ticket"]))
            return subprocess.CompletedProcess(args, 0, json.dumps(proposta))

        self.enterContext(patch("subprocess.run", side_effect=processo))
        saida = json.loads(self.executar_cli().read_text(encoding="utf-8"))
        self.assertNotIn("@", enviados[0])
        self.assertEqual(saida["texto"], self.dados["ticket"])

    def executar_cli(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        entrada = pasta / "entrada.json"
        self.saida = pasta / "saida.json"
        entrada.write_text(json.dumps(self.dados, ensure_ascii=False), encoding="utf-8")

        def caminho(nome):
            if nome in ("/tmp/entrada.json", "/tmp/saida.json"):
                return pasta / nome.removeprefix("/tmp/")
            return type(pasta)(nome)

        with patch("pathlib.Path", caminho):
            runpy.run_path(modelo.__file__, run_name="__main__")
        return self.saida

    def test_cli_expirada_nao_grava_proposta(self):
        self.simular(0, 600.5)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.executar_cli()
        self.assertFalse(self.saida.exists())

    def test_cli_grava_proposta_valida_dentro_do_prazo_sem_ferramentas(self):
        self.simular(0, 599.5)
        saida = self.executar_cli()
        self.assertEqual(json.loads(saida.read_text(encoding="utf-8")), dict(fase="destino"))

    def test_cli_nao_aceita_json_de_processo_com_erro(self):
        self.simular(1)
        with self.assertRaises(subprocess.CalledProcessError):
            self.executar_cli()
