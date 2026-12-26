import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from scripts.coletor import entregas

AGORA = datetime(2026, 2, 1, tzinfo=UTC)


class Semana(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.persona = Path(temporaria.name)

    def gravar(self, nome, *linhas):
        pasta = self.persona / "entregas"
        pasta.mkdir(exist_ok=True)
        texto = "".join((linha if isinstance(linha, str) else json.dumps(linha)) + "\n" for linha in linhas)
        (pasta / nome).write_text(texto, encoding="utf-8")

    def entrega(self, numero, vale_ate="2026-01-20T00:00:00+00:00"):
        return {"id": f"col-20260106-{numero:03}", "fonte": "ia", "vale_ate": vale_ate}

    def retorno(self, numero, resultado, nota=""):
        return {"id": f"col-20260106-{numero:03}", "resultado": resultado, "nota": nota}

    def test_vale_a_ultima_linha_e_vencido_conta_sem_resposta(self):
        self.gravar("2026-01-06.jsonl", self.entrega(1), self.entrega(2), self.entrega(3, "2026-03-01T00:00:00+00:00"), self.entrega(4))
        self.gravar(
            "retorno-x.jsonl",
            self.retorno(1, "nao_serve"),
            self.retorno(1, "usei"),
            self.retorno(4, "errado", "data trocada"),
            self.retorno(9, "usei"),
            "linha estragada",
        )
        contas, errados, pulados = entregas.semana(self.persona, AGORA)
        self.assertEqual(dict(contas["ia"]), {"entregues": 4, "usei": 1, "errado": 1, "sem resposta": 1})
        self.assertEqual(errados, [("col-20260106-004", "data trocada")])
        self.assertEqual(dict(pulados), {"id desconhecido": 1, "linha estragada": 1})


if __name__ == "__main__":
    unittest.main()
