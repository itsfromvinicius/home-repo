import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.test_crew_recursos import RecursosCase


class Ciclo(RecursosCase):
    def setUp(self):
        super().setUp()
        self.base = Path(self.state, "_observabilidade")
        self.base.mkdir(mode=0o700, parents=True)
        self.chave = self.base / "chave"
        self.chave.write_bytes(bytes(range(32)))
        self.chave.chmod(0o600)
        self.ativo = self.base / "recursos.ativo"
        self.ativo.touch(mode=0o600)
        self.hist = self.base / "recursos"
        self.entrada = self.crew.module("crew_maquinas")
        self.modulo.aqui = lambda: "vps"
        self.modulo.ler = mock.Mock(side_effect=self.ler)
        self.enterContext(mock.patch.object(self.crew.module("crew_remote"), "ssh", side_effect=AssertionError))
        self.hora = datetime.now(timezone.utc).replace(microsecond=0)
        self.modulo.agora_utc = lambda: self.at(0)

    def rodar(self):
        return self.crew.module("crew_ciclo_recursos").comando(None)

    def at(self, segundos):
        return (self.hora + timedelta(seconds=segundos)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def receber(self, segundos=None):
        pacote = dict(maquina="pc", desde=0, total=0, eventos=[])
        if segundos is not None:
            pacote["recursos_pc"] = dict(
                host="pc",
                at=self.at(segundos),
                alcancavel=True,
                nucleos=4,
                cpu=dict(uso_pct=0, fila=2),
                memoria=dict(livre_mb=12, total_mb=40),
                disco=dict(livre_gb=12, total_gb=60),
            )
        with self.entrada.trava("pc") as livre:
            self.assertTrue(livre)
            self.assertTrue(self.entrada.guardar("pc", pacote)["ok"])

    def eventos(self):
        return [json.loads(linha) for p in self.hist.glob("*.jsonl") for linha in p.read_text().splitlines()]

    def test_recebe_sem_sondar_nem_mexer_na_fila_e_nao_recicla_se_faltar(self):
        self.receber(-10)
        self.rodar()
        self.assertEqual(self.modulo.ler.call_count, 3)
        self.assertEqual(self.arquivo("pc")["memoria"]["livre_mb"], 5000)
        eventos = self.eventos()
        self.assertEqual(len(eventos), 3)
        pc = next(e for e in eventos if e["metricas"]["cpu_milipct"] == 0)
        self.assertEqual(pc["metricas"]["ram_livre_bytes"], 12 * 2**20)
        self.rodar()
        self.assertEqual(self.eventos(), eventos)
        self.receber()
        self.rodar()
        self.assertEqual(self.eventos()[-1]["estado"], "ausente")
        self.assertIsNone(self.eventos()[-1]["metricas"]["ram_livre_bytes"])
        self.assertTrue(Path(self.state, "_maquinas/pc/recursos/_recursos-pc.json").exists())

    def test_sem_pacote_atraso_e_retomada(self):
        self.rodar()
        self.assertEqual(self.eventos()[0]["estado"], "ausente")
        self.receber(-250)
        self.rodar()
        self.assertEqual(self.eventos()[-1]["estado"], "desatualizado")
        self.receber(-1)
        self.rodar()
        self.assertEqual(self.eventos()[-1]["estado"], "ok")

    def test_rotacao_desligamento_e_retomada(self):
        self.ativo.unlink()
        self.rodar()
        self.assertFalse(self.hist.exists())
        self.ativo.touch(mode=0o600)
        self.rodar()
        antigo = self.hist / "recursos-v1-2001-01-01.json"
        antigo.write_text("{}")
        self.ativo.unlink()
        self.rodar()
        self.assertTrue(antigo.exists())
        self.ativo.touch(mode=0o600)
        self.rodar()
        self.assertFalse(antigo.exists())
        self.assertEqual(len(self.eventos()), 3)

    def test_falha_nao_derruba_leitura_normal(self):
        self.chave.chmod(0o644)
        resultado = self.rodar()
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["historico"], "erro")
        self.assertFalse(self.hist.exists())
        self.assertEqual(self.arquivo("pc")["memoria"]["livre_mb"], 5000)

    def test_pacote_sem_arquivo_ou_de_outra_leitura_nao_usa_a_raiz(self):
        self.receber(-20)
        p = Path(self.state, "_maquinas/pc/recursos/_recursos-pc.json")
        dados = json.loads(p.read_text())
        dados["at"] = self.at(-60)
        p.write_text(json.dumps(dados))
        self.rodar()
        self.assertEqual(self.eventos()[0]["estado"], "ausente")
        p.unlink()
        self.rodar()
        self.assertTrue(all(e["metricas"]["cpu_milipct"] is None for e in self.eventos()))

    def test_nao_roda_no_mac_ou_pc(self):
        for host in ("pc", "mac"):
            self.modulo.aqui = mock.Mock(return_value=host)
            self.rodar()
        self.assertFalse(self.hist.exists())
