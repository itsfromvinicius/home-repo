import json
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from scripts.coletor import guarda, robo_x_assuntos, seu_dia_pagina
from scripts.coletor.test_seu_dia_pagina import AGORA, CHEIO


def salvo(numero, visto_em, secao="bookmarks"):
    return {
        "id": f"x-robo:{secao}:{numero}",
        "fonte": "x-robo",
        "secao": secao,
        "data": "2026-02-27T12:00:00+00:00",
        "visto_em": visto_em.isoformat(),
        "texto": "agentes",
        "autor": f"ana{numero}",
        "link": f"https://x.com/ana{numero}/status/{numero}",
    }


class Ganchos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.persona = Path(tmp.name)
        (self.persona / "fuso.txt").write_text("America/Fortaleza\n", encoding="utf-8")

    def montar(self, *registros, agora=AGORA):
        guarda.acrescentar(self.persona / "bruto/x-robo.jsonl", registros)
        return robo_x_assuntos.montar(self.persona, agora)

    def do_dia(self, dia="2026-03-10"):
        return json.loads((self.persona / f"seu-dia/{dia}.json").read_text(encoding="utf-8"))

    def test_sem_leitura_nao_grava_o_dia(self):
        self.assertEqual(self.montar(), 0)
        self.assertFalse((self.persona / "seu-dia").exists())

    def test_so_os_tres_salvos_mais_novos_da_semana_viram_pergunta(self):
        horas = {1: 1, 2: 7 * 24, 3: 7 * 24 + 1, 4: 3, 5: 2}
        registros = [salvo(n, AGORA - timedelta(hours=h)) for n, h in horas.items()]
        self.assertEqual(self.montar(*registros, salvo(6, AGORA, "seguindo")), 3)
        self.assertEqual([g["id"] for g in self.do_dia()["ganchos"]], ["salvo-1", "salvo-5", "salvo-4"])

    def test_vale_ate_sete_dias_depois_de_visto(self):
        self.assertEqual(self.montar(salvo(1, AGORA - timedelta(days=7))), 1)
        self.assertEqual(self.do_dia()["ganchos"][0]["validade"], "2026-03-10")
        self.assertEqual(self.montar(agora=AGORA + timedelta(days=1)), 0)

    def test_o_dia_e_o_do_fuso_dele(self):
        self.montar(salvo(1, AGORA), agora=AGORA.replace(day=11, hour=2))
        self.assertEqual(len(self.do_dia("2026-03-10")["ganchos"]), 1)

    def ver(self, ganchos):
        pasta = guarda.pasta_privada(self.persona / "seu-dia")
        (pasta / "2026-03-10.json").write_text(json.dumps(CHEIO | {"ganchos": ganchos}), encoding="utf-8")
        _, _, corpo = seu_dia_pagina.responder(pasta, AGORA, lambda c, **_: subprocess.CompletedProcess(c, 0))
        return corpo.decode()

    def test_a_pagina_mostra_a_pergunta_a_data_e_o_link_escapados(self):
        self.montar(salvo(1, AGORA))
        [gancho] = self.do_dia()["ganchos"]
        html = self.ver([gancho | {"pergunta": "Por que <b>?", "links": [*gancho["links"], 'https://x.com/"']}])
        self.assertIn("<h2>Do seu X</h2>", html)
        self.assertIn("Por que &lt;b&gt;?", html)
        self.assertIn('Post que você salvou, 27/02 · <a href="https://x.com/ana1/status/1">post 1</a>', html)
        self.assertIn('<a href="https://x.com/&quot;">post 2</a>', html)

    def test_gancho_vencido_some_e_o_do_ultimo_dia_fica(self):
        self.montar(salvo(1, AGORA))
        [gancho] = self.do_dia()["ganchos"]
        self.assertIn("Do seu X", self.ver([gancho | {"validade": "2026-03-10"}]))
        self.assertNotIn("Do seu X", self.ver([gancho | {"validade": "2026-03-09"}]))


if __name__ == "__main__":
    unittest.main()
