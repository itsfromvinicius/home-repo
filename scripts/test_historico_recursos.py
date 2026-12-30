import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import historico_recursos as h


class Historico(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.fonte = Path(pasta.name)
        self.destino = self.fonte / "privado"
        self.agora = datetime(2026, 12, 27, tzinfo=timezone.utc)
        self.banco = h.Historico(self.destino, bytes(range(32)))

    def gravar(self, host="pc", **valores):
        dados = dict(
            host=host,
            at=h.utc(self.agora),
            alcancavel=True,
            memoria=dict(livre_mb=0, total_mb=10),
            cpu=dict(uso_pct=0),
            travas=["nao-exportar"],
        )
        dados.update(valores)
        (self.fonte / f"_recursos-{host}.json").write_text(json.dumps(dados))

    def coletar(self):
        return self.banco.coletar(self.fonte, self.agora)

    def test_queda_retomada_zero_e_repeticao(self):
        self.gravar(alcancavel=False, erro="nao-exportar")
        self.gravar("mac", cpu=dict(carga_5m=2.77))
        pc, vps, mac = self.coletar()
        self.assertEqual([x["estado"] for x in (pc, vps, mac)], ["erro", "ausente", "ok"])
        self.assertEqual(mac["metricas"]["carga_5m_milesimos"], 2770)
        self.assertIsNone(mac["metricas"]["cpu_milipct"])
        self.assertIsNone(pc["metricas"]["ram_livre_bytes"])
        self.assertEqual(self.coletar(), [])
        self.agora += timedelta(minutes=1)
        self.gravar()
        pc = self.coletar()[0]
        self.assertEqual(pc["metricas"]["cpu_milipct"], 0)
        self.assertIsNone(pc["metricas"]["io_leitura_bytes"])
        self.assertEqual(len(list(self.banco.ler())), 5)
        self.assertEqual(self.destino.stat().st_mode & 0o777, 0o700)
        for p in self.destino.iterdir():
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("nao-exportar", p.read_text())

    def test_corrompido_velho_e_valor_invalido(self):
        self.gravar(at=h.utc(self.agora - timedelta(minutes=4)))
        self.gravar("mac", cpu=dict(uso_pct="nao-exportar"))
        (self.fonte / "_recursos-vps.json").write_text("{")
        pc, vps, mac = self.coletar()
        self.assertEqual([x["estado"] for x in (pc, vps, mac)], ["desatualizado", "erro", "erro"])
        self.assertEqual(pc["metricas"]["idade_ms"], 240000)
        self.assertIsNone(pc["metricas"]["ram_livre_bytes"])

    def test_conflito_nao_substitui_e_repara_cauda(self):
        self.gravar()
        self.coletar()
        p = next(self.destino.glob("*.jsonl"))
        with p.open("ab") as f:
            f.write(b"{")
        self.assertEqual(self.coletar(), [])
        self.assertTrue(p.read_bytes().endswith(b"\n"))
        self.gravar(cpu=dict(uso_pct=1))
        with self.assertRaises(ValueError):
            self.coletar()
        self.assertEqual(len(list(self.banco.ler())), 3)

    def test_intervalos_semiabertos_sem_atribuir_consumo(self):
        self.gravar()
        pc = self.coletar()[0]

        def tarefa(n, fim):
            return dict(
                pc,
                origem="metricas",
                etapa="tentativa",
                tentativa=f"{n:024x}",
                utc=h.utc(self.agora + timedelta(seconds=fim)),
                metricas=dict(total_ms=60000),
            )

        a, b, c = tarefa(1, 60), tarefa(2, 30), tarefa(3, 120)
        janelas = list(self.banco.intervalos([a, b, c, a]))
        self.assertEqual(len(janelas), 3)
        dados = janelas[0]["metricas"]
        self.assertEqual(dados["amostras"], 1)
        self.assertEqual(dados["concorrencia_pico"], 2)
        self.assertIsNone(dados["cpu_tarefa_ms"])
        self.assertIsNone(dados["ram_tarefa_bytes"])
        self.assertEqual(janelas[2]["estado"], "ausente")
        self.assertEqual(janelas[2]["metricas"]["concorrencia_pico"], 1)
        self.assertIsNone(janelas[2]["metricas"]["ram_pico_bytes"])
        with self.assertRaises(ValueError):
            list(self.banco.intervalos([dict(a, tarefa="nao-exportar")]))

    def test_nao_mistura_chaves_nem_remove_arquivos_de_outro_produtor(self):
        estranho = self.destino / "2020-01-01.json"
        estranho.write_text("{}")
        self.coletar()
        self.assertTrue(estranho.exists())
        outra = h.Historico(self.destino, bytes(32))
        with self.assertRaises(ValueError):
            outra.coletar(self.fonte, self.agora)

    def test_erro_ao_agregar_conserva_o_bruto_e_retomada_expira_o_dia(self):
        self.coletar()
        self.agora += timedelta(days=7)
        with mock.patch.object(h, "salvar", side_effect=OSError), self.assertRaises(OSError):
            self.coletar()
        self.assertEqual(len(list(self.banco.ler())), 3)
        self.coletar()
        self.assertEqual(len(list(self.destino.glob("*.json"))), 1)
        self.agora += timedelta(days=1095)
        self.coletar()
        self.assertEqual(len(list(self.destino.glob("*.json"))), 0)

    def test_cli_exporta_uma_linha_privada_por_tentativa(self):
        pc = self.coletar()[0]
        chave = self.fonte / "chave"
        chave.write_bytes(self.banco.chave)
        chave.chmod(0o600)
        tentativas = self.fonte / "tentativas.jsonl"
        e = dict(pc, origem="metricas", etapa="tentativa", tentativa="a" * 24, metricas=dict(total_ms=2000))
        tentativas.write_text((json.dumps(e) + "\n") * 2)
        args = ["historico", str(self.fonte), str(self.destino), str(chave), "--tentativas", str(tentativas)]
        with mock.patch("sys.argv", args):
            h.main()
        saida = self.destino / "intervalos.jsonl"
        self.assertEqual(saida.stat().st_mode & 0o777, 0o600)
        (janela,) = h.linhas(saida)
        self.assertEqual(janela["metricas"]["duracao_ms"], 2000)
        self.assertEqual(janela["utc"], h.utc(self.agora - timedelta(seconds=2)))

    def test_exportar_sem_importar_tambem_expira_o_dia(self):
        self.gravar()
        pc = self.coletar()[0]
        arq = self.fonte / "tentativas.jsonl"
        t = dict(
            pc,
            origem="metricas",
            etapa="tentativa",
            tentativa="a" * 24,
            utc=h.utc(self.agora + timedelta(seconds=30)),
            metricas=dict(total_ms=60000),
        )
        arq.write_text(json.dumps(t) + "\n")
        self.banco.coletar(self.fonte, self.agora + timedelta(days=8), arq)
        (janela,) = h.linhas(self.destino / "intervalos.jsonl")
        self.assertEqual(janela["estado"], "ausente")
        self.assertEqual(janela["metricas"]["amostras"], 0)
        self.assertIsNone(janela["metricas"]["ram_pico_bytes"])
        self.assertEqual(list(self.banco.ler()), [])
        self.assertEqual(len(list(self.destino.glob("*.json"))), 1)

    def test_vencimento_no_meio_do_minuto_nao_antecipa_o_instante(self):
        self.agora += timedelta(seconds=59)
        at = self.agora - timedelta(seconds=181)
        self.gravar(at=h.utc(at))
        no_limite = self.banco.amostra(self.fonte, "pc", at + timedelta(seconds=180))
        self.assertEqual(no_limite["estado"], "ok")
        pc = self.coletar()[0]
        self.assertEqual(pc["estado"], "desatualizado")
        idade = pc["metricas"]["idade_ms"]
        self.assertGreater(idade, 180000)
        self.assertEqual(pc["utc"], h.utc(at + timedelta(milliseconds=idade)))
        self.agora += timedelta(milliseconds=500)
        self.assertEqual(self.coletar(), [])

    def test_exportacao_anterior_sai_com_o_bruto_mesmo_sem_reexportar(self):
        self.gravar()
        pc = self.coletar()[0]
        arq = self.fonte / "tentativas.jsonl"
        t = dict(
            pc,
            origem="metricas",
            etapa="tentativa",
            tentativa="a" * 24,
            utc=h.utc(self.agora + timedelta(seconds=30)),
            metricas=dict(total_ms=60000),
        )
        arq.write_text(json.dumps(t) + "\n")
        self.banco.coletar(self.fonte, self.agora, arq)
        saida = self.destino / "intervalos.jsonl"
        self.assertEqual(next(h.linhas(saida))["metricas"]["ram_pico_bytes"], 10 * 2**20)
        self.agora += timedelta(days=6)
        self.coletar()
        self.assertTrue(saida.exists())
        self.agora += timedelta(days=1)
        self.coletar()
        self.assertFalse(saida.exists())

    def test_trava_so_em_arquivo_privado_regular_exclusivo(self):
        alvo = self.fonte / "outro"
        alvo.touch(mode=0o600)
        trava = self.destino / ".vez"
        for criar in (trava.symlink_to, trava.hardlink_to):
            criar(alvo)
            with self.assertRaises(OSError):
                self.coletar()
            self.assertEqual(alvo.read_bytes(), b"")
            trava.unlink()
        trava.touch()
        trava.chmod(0o601)
        with self.assertRaises(PermissionError):
            self.coletar()
        self.assertEqual(trava.read_bytes(), b"")

    def test_revalida_brutos_antes_de_cruzar_e_agregar(self):
        pc = self.coletar()[0]
        bruto = next(self.destino.glob("*.jsonl"))
        for campos in (
            dict(extra=1),
            dict(estado="fora"),
            dict(maquina="0" * 24),
            dict(metricas=dict(pc["metricas"], extra=1)),
            dict(metricas=dict(pc["metricas"], cpu_milipct="x")),
        ):
            linha = json.dumps(dict(pc, **campos)) + "\n"
            bruto.write_text(linha)
            with self.assertRaises(ValueError):
                list(self.banco.intervalos([]))
            with self.assertRaises(ValueError):
                self.banco.girar(self.agora + timedelta(days=7))
            self.assertFalse(bruto.with_suffix(".json").exists())
            self.assertEqual(bruto.read_text(), linha)

    def test_rotacao_pico_e_teto(self):
        self.gravar()
        self.coletar()
        self.agora += timedelta(days=8)
        self.gravar()
        self.coletar()
        self.assertEqual(len(list(self.banco.ler())), 3)
        anterior = json.loads(next(self.destino.glob("*.json")).read_text())
        self.assertEqual(max(d["ram_pico_bytes"] or 0 for d in anterior.values()), 10 * 2**20)
        self.assertEqual(sum(d["ok"] for d in anterior.values()), 1)
        self.agora += timedelta(minutes=1)
        with mock.patch.object(h, "TETO", 1), self.assertRaises(OverflowError):
            self.coletar()
        self.assertEqual(len(list(self.banco.ler())), 3)
