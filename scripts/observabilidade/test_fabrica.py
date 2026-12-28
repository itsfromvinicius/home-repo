import json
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

    def test_parecer_usa_os_dois_eixos_e_nao_publica_texto(self):
        for spec, esperado in (("PASS", "limpo"), ("CHANGES REQUESTED", "achados")):
            dados = fabrica.parecer({"standards": "PASS", "spec": spec, "findings": ["privado"]})
            self.assertEqual({"achados": 1, "parecer": esperado}, dados)
            self.assertEqual(esperado, fabrica.medir(ENV, JOB, dados, FIM)["resultado"])
        self.assertFalse(fabrica.parecer({"findings": []}))

    def test_cinco_etapas_publicam_sem_tornar_a_medicao_obrigatoria(self):
        raiz = Path(__file__).resolve().parents[2] / ".github/workflows"
        for etapa, (_, nome) in fabrica.ETAPAS.items():
            texto = (raiz / f"agent-{etapa}.yml").read_text(encoding="utf-8")
            agente = texto.split(f"\n  {etapa}:\n")[1].split("\n  publish:")[0].split("\n  apply:")[0]
            self.assertIn(f"- name: {nome}", agente)
            self.assertIn("FABRICA_MEDIDA:", agente)
            final = agente.split("- name: Measure the agent job")[1]
            self.assertEqual(2, final.count("continue-on-error: true"))
            self.assertEqual(2, final.count("always()"))
            self.assertIn("retention-days: 30", final)
            self.assertNotIn("secrets.", final)
            self.assertIn("steps.medida.outputs.arquivo", final)

    def test_falha_sem_evento_e_cancelamento(self):
        for status in ("failure", "cancelled"):
            e = fabrica.medir({**ENV, "SITUACAO": status}, {}, {"saida": -1, "esforco": "privado"}, FIM)
            self.assertEqual("sem leitura", e["metricas"]["saida"])
            self.assertEqual("sem leitura", e["metricas"]["fila_ms"])
            self.assertEqual("sem leitura", e["esforco"])
            e = fabrica.importar(bytes(32), "repo", e)
            self.assertEqual("falha", e["estado"])
            self.assertEqual(int(status == "cancelled"), e["metricas"]["cancelamentos"])
