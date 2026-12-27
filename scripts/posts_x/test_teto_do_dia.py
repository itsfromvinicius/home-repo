import unittest
from datetime import datetime, timedelta

from scripts.posts_x import checks, publicar
from scripts.posts_x.test_caminhos_e_checks import DoApp


class TetoDoDia(DoApp):
    def cabem(self, dia):
        comeco = datetime.fromisoformat(f"{dia}T06:00:00-03:00")
        marcados = []
        for n in range(16):
            quando = comeco + timedelta(hours=n + 1)
            vista = checks.Vista(self.pasta, {"posts": marcados, "registro": []}, comeco)
            if checks.cabe(vista, "novo", 1, quando):
                marcados.append({"id": str(n), "revisao": str(n), "estado": "aprovado", "quando": quando.isoformat(), "partes": ["p"]})
        return len(marcados)

    def test_catorze_so_no_dia_26_e_sete_nos_outros(self):
        achados = {dia: self.cabem(dia) for dia in ("2026-12-25", "2026-12-26", "2026-12-27")}
        self.assertEqual(achados, {"2026-12-25": 7, "2026-12-26": 14, "2026-12-27": 7})

    def test_meia_hora_entre_posts_vale_tambem_no_dia_26(self):
        comeco = datetime.fromisoformat("2026-12-26T06:00:00-03:00")
        marcado = {"id": "1", "revisao": "1", "estado": "aprovado", "quando": (comeco + timedelta(hours=1)).isoformat(), "partes": ["p"]}
        vista = checks.Vista(self.pasta, {"posts": [marcado], "registro": []}, comeco)
        self.assertFalse(checks.cabe(vista, "novo", 1, comeco + timedelta(hours=1, minutes=29)))
        self.assertTrue(checks.cabe(vista, "novo", 1, comeco + timedelta(hours=1) + publicar.ESPACO))


if __name__ == "__main__":
    unittest.main()
