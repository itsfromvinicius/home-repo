import io
import json
import tempfile
from http.client import IncompleteRead
from unittest import mock
import unittest
from pathlib import Path

from scripts.observabilidade import contrato, fabrica

ENV = {
    "GITHUB_REPOSITORY": "dono/repo",
    "GITHUB_JOB": "review",
    "GITHUB_RUN_ID": "123",
    "GITHUB_RUN_ATTEMPT": "2",
    "HEAD_SHA": "a" * 40,
    "ALVO": "7",
    "SITUACAO": "success",
}
JOB = {
    "created_at": "2026-12-28T10:00:00Z",
    "started_at": "2026-12-28T10:00:12Z",
    "steps": [
        {
            "name": "Review the pull request",
            "started_at": "2026-12-28T10:00:15Z",
            "completed_at": "2026-12-28T10:00:30Z",
        }
    ],
}
FIM = "2026-12-28T10:00:35Z"


class Medida(unittest.TestCase):
    def test_lote_real_nao_atribui_o_consumo_a_issue_que_disparou(self):
        env = {**ENV, "GITHUB_JOB": "explore", "LOTE": "[893,894,895,896,897]"}
        registro = fabrica.medir(env, JOB, {"entrada": 23}, FIM)
        self.assertEqual("sem leitura", registro["metricas"]["issue"])
        evento = fabrica.importar(bytes(32), "repo", registro)
        self.assertIsNone(evento["tarefa"])
        self.assertEqual(5, evento["metricas"]["lote"])
        self.assertEqual(23, evento["metricas"]["entrada"])
        self.assertEqual([evento], list(contrato.unicos([evento, evento])))
        unico = fabrica.medir({**env, "LOTE": "[894]"}, JOB, {"entrada": 23}, FIM)
        self.assertEqual(23, unico["metricas"]["entrada"])
        self.assertEqual(894, unico["metricas"]["issue"])
        self.assertIsNotNone(fabrica.importar(bytes(32), "repo", unico)["tarefa"])

    def test_rede_e_intervalos(self):
        for erro in (OSError(), IncompleteRead(b"")):
            with mock.patch.object(fabrica.urllib.request, "urlopen", side_effect=erro):
                try:
                    self.assertEqual({}, fabrica.job_atual(ENV))
                except (OSError, IncompleteRead):
                    self.fail("falha de rede impediu a gravação")
        self.assertIsNone(fabrica.intervalo(50, 20))

    def test_recusa_arquivo_grande_e_link(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "entrada"
            arquivo.write_bytes(b'{"saida":1}')
            self.assertEqual({}, fabrica.ler(arquivo, 10))
            self.assertEqual({"saida": 1}, fabrica.ler(arquivo, 11))
            link = Path(pasta) / "link"
            link.symlink_to(arquivo)
            self.assertEqual({}, fabrica.ler(link, 20))

    def gravar(self, etapa):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            saida = raiz / "saida"
            (raiz / "contagens.json").write_bytes(b'{"achados":87,"parecer":"limpo","entrada":42}')
            (raiz / "review-findings.json").write_bytes(
                b'{"standards":"PASS","spec":"CHANGES REQUESTED","findings":["privado"]}'
            )
            jobs = [{"name": "liberar"}, {**JOB, "name": etapa}]
            resposta = io.BytesIO(json.dumps({"jobs": jobs}).encode())
            with mock.patch.object(fabrica.urllib.request, "urlopen", return_value=resposta):
                fabrica.main({**ENV, "GITHUB_JOB": etapa, "RUNNER_TEMP": pasta, "GITHUB_OUTPUT": str(saida)})
            linha = saida.read_text(encoding="utf-8").strip()
            self.assertTrue(linha.startswith("arquivo="))
            bruto = Path(linha.removeprefix("arquivo=")).read_bytes()
            self.assertNotIn(b"privado", bruto)
            return json.loads(bruto)

    def test_arquivo_final_seleciona_job_e_ignora_parecer_forjado(self):
        registro = self.gravar("review")
        self.assertEqual("achados", registro["resultado"])
        self.assertEqual(1, registro["metricas"]["achados"])
        self.assertEqual(12000, registro["metricas"]["fila_ms"])
        self.assertEqual(42, registro["metricas"]["entrada"])
        outro = self.gravar("implement")
        self.assertEqual("sucesso", outro["resultado"])
        self.assertEqual("sem leitura", outro["metricas"]["achados"])

    def test_tempo_contagens_e_privacidade(self):
        dados = {
            "entrada": 0,
            "saida": 12,
            "api_ms": 2000,
            "modelo": "claude-sonnet-5-6",
            "achados": 1,
            "esforco": "low",
            "response": "privado",
            "caminho": "/privado",
        }
        bruto = fabrica.medir(ENV, JOB, dados, FIM)
        self.assertNotIn("privado", json.dumps(bruto))
        self.assertEqual("a" * 40, bruto["head"])
        e = contrato.validar(fabrica.importar(bytes(32), "repo", bruto))
        m = e["metricas"]
        self.assertEqual((12000, 3000, 15000), (m["fila_ms"], m["preparo_ms"], m["agente_ms"]))
        self.assertEqual((0, None, 6000), (m["entrada"], m["cache_lido"], m["saida_mili_por_s"]))
        self.assertNotIn("privado", json.dumps(e))
        self.assertEqual("low", e["esforco"])
        outro = fabrica.medir({**ENV, "GITHUB_RUN_ATTEMPT": "3"}, JOB, dados, FIM)
        self.assertNotEqual(e["id"], fabrica.importar(bytes(32), "repo", outro)["id"])

    def test_espera_por_comando_vai_ao_resumo_da_execucao(self):
        casos = (({"espera_ms": 575_000}, "9 min 35 s"), ({"espera_ms": 0}, "0 min 0 s"), ({}, "sem leitura"))
        for dados, esperado in casos:
            with tempfile.TemporaryDirectory() as pasta:
                resumo = Path(pasta) / "resumo.md"
                (Path(pasta) / "contagens.json").write_text(json.dumps(dados), encoding="utf-8")
                env = {**ENV, "RUNNER_TEMP": pasta, "GITHUB_OUTPUT": str(Path(pasta) / "saida")}
                env["GITHUB_STEP_SUMMARY"] = str(resumo)
                with mock.patch.object(fabrica, "job_atual", return_value={}):
                    fabrica.main(env)
                self.assertEqual(f"Tempo esperando comando: {esperado}\n", resumo.read_text(encoding="utf-8"))
        registro = fabrica.medir(ENV, JOB, {"espera_ms": 575_000}, FIM)
        evento = contrato.validar(fabrica.importar(bytes(32), "repo", registro))
        self.assertEqual(575_000, evento["metricas"]["espera_ms"])

    def test_custo_de_tabela_ausente_nunca_vira_zero(self):
        for valor in (None, 0, -1, 1.5, "12", True, 2**53):
            registro = fabrica.medir(ENV, JOB, {"tabela_microusd": valor}, FIM)
            self.assertEqual("sem leitura", registro["metricas"]["tabela_microusd"], valor)
            evento = fabrica.importar(bytes(32), "repo", registro)
            self.assertIsNone(evento["metricas"]["tabela_microusd"])
        sem_campo = fabrica.medir(ENV, JOB, {}, FIM)
        self.assertEqual("sem leitura", sem_campo["metricas"]["tabela_microusd"])

    def test_custo_de_tabela_chega_ao_evento_de_cada_tentativa(self):
        eventos = []
        for tentativa, custo in (("1", 123457), ("2", 900000)):
            env = {**ENV, "GITHUB_RUN_ATTEMPT": tentativa}
            registro = fabrica.medir(env, JOB, {"tabela_microusd": custo}, FIM)
            eventos.append(contrato.validar(fabrica.importar(bytes(32), "repo", registro)))
        self.assertEqual([123457, 900000], [e["metricas"]["tabela_microusd"] for e in eventos])
        self.assertEqual(2, len({e["id"] for e in eventos}))
        self.assertNotIn("pago_microusd", eventos[0]["metricas"])

    def test_parecer_usa_os_dois_eixos_e_nao_publica_texto(self):
        for spec, esperado in (("PASS", "limpo"), ("CHANGES REQUESTED", "achados")):
            dados = fabrica.parecer({"standards": "PASS", "spec": spec, "findings": ["privado"]})
            self.assertEqual({"achados": 1, "parecer": esperado}, dados)
            self.assertEqual(esperado, fabrica.medir(ENV, JOB, dados, FIM)["resultado"])
        self.assertFalse(fabrica.parecer({"findings": []}))

    def test_cinco_etapas_publicam_sem_tornar_a_medicao_obrigatoria(self):
        raiz = Path(__file__).resolve().parents[2] / ".github/workflows"
        for etapa, (_, nome) in fabrica.ETAPAS.items():
            if etapa == "explore":
                roteador = (raiz / "agent-etiqueta.yml").read_text(encoding="utf-8")
                self.assertIn("uses: ./.github/workflows/agent-etapa.yml", roteador)
                texto = (raiz / "agent-etapa.yml").read_text(encoding="utf-8")
            else:
                texto = (raiz / f"agent-{etapa}.yml").read_text(encoding="utf-8")
            agente = texto.split(f"\n  {etapa}:\n")[1].split("\n  publish:")[0].split("\n  apply:")[0]
            self.assertIn(f"- name: {nome}", agente)
            self.assertIn("FABRICA_MEDIDA:", agente)
            final = agente.split("- name: Measure the agent job")[1]
            self.assertEqual(2, final.count("continue-on-error: true"))
            self.assertEqual(2, final.count("always()"))
            if etapa == "explore":
                self.assertIn("LOTE: ${{ needs.liberar.outputs.batch }}", final)
            self.assertIn("retention-days: 30", final)
            self.assertNotIn("secrets.", final)
            self.assertIn("steps.medida.outputs.arquivo", final)

    def test_falha_sem_evento_e_cancelamento(self):
        for status in ("failure", "cancelled"):
            e = fabrica.medir({**ENV, "SITUACAO": status}, {}, {"saida": -1, "esforco": "privado"}, FIM)
            self.assertEqual("cancelado" if status == "cancelled" else "falha", e["resultado"])
            self.assertEqual("sem leitura", e["metricas"]["saida"])
            self.assertEqual("sem leitura", e["metricas"]["fila_ms"])
            self.assertEqual("sem leitura", e["esforco"])
            e = fabrica.importar(bytes(32), "repo", e)
            self.assertEqual("falha", e["estado"])
            self.assertEqual(int(status == "cancelled"), e["metricas"]["cancelamentos"])
