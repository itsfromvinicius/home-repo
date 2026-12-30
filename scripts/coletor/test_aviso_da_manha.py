import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scripts.coletor import rascunhos_x


class AvisoDaManha(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.persona = Path(pasta.name)
        (self.persona / "fuso.txt").write_text("America/Fortaleza", encoding="utf-8")
        self.robo = self.persona / "robo-coleta"
        (self.robo / "rascunhos").mkdir(parents=True)
        self.aviso = self.robo / "aviso.json"
        self.oito = datetime(2026, 12, 30, 11, tzinfo=UTC)

    def lote(self, dia, *itens):
        caminho = self.robo / "rascunhos" / f"2026-12-{dia}.json"
        caminho.write_text(json.dumps({"sininho": itens}), encoding="utf-8")

    def test_sete_da_madrugada_em_um_aviso_mesmo_se_a_selecao_for_de_tres_horas(self):
        quando = self.oito.replace(hour=3, minute=3)
        itens = [
            {
                "id": str(n),
                "publicado_em": (quando - timedelta(minutes=20 * n)).isoformat(),
                "rascunhado_em": quando.isoformat(),
            }
            for n in range(1, 8)
        ]
        self.lote(30, *itens)
        with patch.object(rascunhos_x, "VALE", timedelta(hours=3)):
            for hora in (quando, self.oito - timedelta(seconds=1)):
                self.assertEqual(rascunhos_x.avisar(self.persona, hora), 0)
                self.assertFalse(self.aviso.exists())
            self.assertEqual(rascunhos_x.avisar(self.persona, self.oito), 7)
            antes = self.aviso.read_bytes()
            self.assertEqual(json.loads(antes)["ids"], [str(n) for n in range(1, 8)])
            self.assertEqual(rascunhos_x.avisar(self.persona, self.oito + timedelta(minutes=10)), 0)
            self.assertEqual(self.aviso.read_bytes(), antes)

    def test_ontem_so_o_que_ainda_aparece_na_aba_e_nao_entrou_no_aviso_anterior(self):
        corte = self.oito - timedelta(days=1)
        ultimo = self.oito.replace(hour=0, minute=30)
        aviso = {"quando": ultimo.isoformat(), "ids": ["1"], "avisados": ["1"]}
        self.aviso.write_text(json.dumps(aviso), encoding="utf-8")
        depois = (ultimo + timedelta(seconds=1)).isoformat()
        vivo = (corte + timedelta(seconds=1)).isoformat()
        self.lote(
            29,
            {"id": "1", "publicado_em": vivo, "rascunhado_em": depois},
            {"id": "2", "publicado_em": vivo, "rascunhado_em": ultimo.isoformat()},
            {"id": "3", "publicado_em": corte.isoformat(), "rascunhado_em": depois},
            {"id": "4", "publicado_em": vivo, "rascunhado_em": depois},
            {"id": "5", "publicado_em": vivo, "rascunhado_em": (ultimo - timedelta(seconds=1)).isoformat()},
            {"id": "6", "publicado_em": (corte - timedelta(seconds=1)).isoformat(), "rascunhado_em": depois},
        )
        self.assertEqual(rascunhos_x.avisar(self.persona, self.oito), 1)
        atual = json.loads(self.aviso.read_bytes())
        self.assertEqual(atual["ids"], ["4"])
        self.assertEqual(atual["avisados"], ["1", "2", "4", "5"])
        self.assertEqual(atual["quando"], self.oito.isoformat())
