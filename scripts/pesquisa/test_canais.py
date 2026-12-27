import importlib.util
import os
import tempfile
import unittest
from unittest import mock

TEM_DEPENDENCIAS = bool(importlib.util.find_spec("PIL") and importlib.util.find_spec("cv2"))
if TEM_DEPENDENCIAS:
    from scripts.pesquisa import canais, coleta, semana


@unittest.skipUnless(TEM_DEPENDENCIAS, "faltam pillow e opencv (pip install -r scripts/video/requirements-montar.txt)")
class TestCanais(unittest.TestCase):
    def test_apelido(self):
        self.assertEqual(canais.apelido("Theo - t3․gg"), "theo-t3-gg")

    def test_base_da_url(self):
        self.assertEqual(coleta.base_da_url("https://www.youtube.com/@x/videos/"), "https://www.youtube.com/@x")
        self.assertEqual(coleta.base_da_url("https://www.youtube.com/@x"), "https://www.youtube.com/@x")

    def test_opcoes(self):
        o = canais.ler_opcoes(["u1", "--saida", "/tmp/a", "--outliers", "2", "--atualizar", "u2"])
        self.assertEqual((o["urls"], o["saida"], o["outliers"], o["atualizar"]), (["u1", "u2"], "/tmp/a", 2, True))
        with self.assertRaises(ValueError):
            canais.ler_opcoes(["--nada"])

    def test_sem_url_mostra_uso(self):
        with tempfile.TemporaryDirectory() as pasta, mock.patch("sys.stdout"):
            self.assertEqual(canais.main(["--saida", pasta]), 2)

    def test_comparar_semanas(self):
        antes = {"videos": [{"id": "a", "titulo": "A", "views": 1000}, {"id": "b", "titulo": "B", "views": 100}]}
        depois = {
            "videos": [
                {"id": "a", "titulo": "A", "views": 5000},
                {"id": "b", "titulo": "B", "views": 110},
                {"id": "c", "titulo": "C", "views": 7},
            ]
        }
        d = semana.comparar(antes, depois)
        self.assertEqual([v["id"] for v in d["novos"]], ["c"])
        self.assertEqual(d["maiores_ganhos"][0]["id"], "a")
        self.assertEqual([g["id"] for g in d["acelerando"]], ["a"])

    def test_guardar_e_ler_a_ultima_lista(self):
        with tempfile.TemporaryDirectory() as pasta:
            self.assertIsNone(semana.ultima_lista(pasta))
            from datetime import date

            semana.guardar_lista(pasta, {"videos": [1]}, date(2026, 12, 1))
            semana.guardar_lista(pasta, {"videos": [1, 2]}, date(2026, 12, 8))
            self.assertEqual(len(semana.ultima_lista(pasta)["videos"]), 2)
            self.assertTrue(os.path.exists(os.path.join(pasta, "lista-2026-12-01.json")))

    def test_envolver_nao_repete_quando_ja_envolvido(self):
        with mock.patch.dict(os.environ, {canais.MARCA_DO_ENVOLTORIO: "1"}):
            self.assertIsNone(canais.envolver(["x"]))


class TestTextoDaSemana(unittest.TestCase):
    def texto(self, novo):
        from scripts.pesquisa import semana

        return semana.texto_da_semana("c", {"novos": [novo], "maiores_ganhos": []})

    def test_views_ausente_sai_com_interrogacao(self):
        self.assertIn("  - T (? views)", self.texto({"id": "a", "titulo": "T"}))

    def test_views_none_sai_com_interrogacao(self):
        self.assertIn("  - T (? views)", self.texto({"id": "a", "titulo": "T", "views": None}))

    def test_zero_views_continua_zero(self):
        self.assertIn("  - T (0 views)", self.texto({"id": "a", "titulo": "T", "views": 0}))

    def test_views_com_numero_continua_igual(self):
        self.assertIn("  - T (42000 views)", self.texto({"id": "a", "titulo": "T", "views": 42000}))

    def test_lista_apenas_os_cinco_primeiros_novos(self):
        from scripts.pesquisa import semana

        novos = [{"id": str(i), "titulo": f"Video{i}", "views": i} for i in range(1, 7)]
        texto = semana.texto_da_semana("c", {"novos": novos, "maiores_ganhos": []})
        self.assertIn("- vídeos novos: 6", texto)
        for i in range(1, 6):
            self.assertIn(f"  - Video{i} ({i} views)", texto)
        self.assertNotIn("Video6", texto)

    def test_ganho_absoluto_e_fator_arredondado(self):
        from scripts.pesquisa import semana

        antes = {"videos": [{"id": "a", "titulo": "A", "views": 3}]}
        depois = {"videos": [{"id": "a", "titulo": "A", "views": 4}]}
        ganho = semana.comparar(antes, depois)["maiores_ganhos"][0]
        self.assertEqual(ganho["ganho"], 1)
        self.assertEqual(ganho["fator"], 1.33)
        texto = semana.texto_da_semana("c", {"novos": [], "maiores_ganhos": [ganho]})
        self.assertIn("- ganho: A +1 views (x1.33)", texto)

    def test_acelerando_respeita_limite_do_fator(self):
        from scripts.pesquisa import semana

        dados = {"limite": (4000, 6000), "abaixo": (10000, 14000)}
        antes = {"videos": [{"id": k, "titulo": k, "views": v[0]} for k, v in dados.items()]}
        depois = {"videos": [{"id": k, "titulo": k, "views": v[1]} for k, v in dados.items()]}
        acelerando = [g["id"] for g in semana.comparar(antes, depois)["acelerando"]]
        self.assertEqual(acelerando, ["limite"])

    def test_acelerando_respeita_limite_do_ganho(self):
        from scripts.pesquisa import semana

        dados = {"pouco": (10, 20), "g999": (999, 1998), "g1000": (1000, 2000), "g1001": (1001, 2002)}
        antes = {"videos": [{"id": k, "titulo": k, "views": v[0]} for k, v in dados.items()]}
        depois = {"videos": [{"id": k, "titulo": k, "views": v[1]} for k, v in dados.items()]}
        acelerando = [g["id"] for g in semana.comparar(antes, depois)["acelerando"]]
        self.assertEqual(acelerando, ["g1001"])


if __name__ == "__main__":
    unittest.main()
