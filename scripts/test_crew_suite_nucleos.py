import unittest

from scripts import test_crew_suite


class PorNucleo(test_crew_suite.Repo):
    def test_a_parte_dividida_por_nucleo_tambem_e_suite(self):
        for comando in (
            'PARTE=1/3 python -m scripts.freios.nucleos "$(nproc)"',
            "python3 -m scripts.freios.nucleos 4 --comparar",
        ):
            with self.subTest(comando=comando):
                self.assertIn("gh pr checks 7 --watch", self.recusa(comando) or "")
        self.assertIsNone(self.recusa("python -m scripts.freios.nucleos --help"))


if __name__ == "__main__":
    unittest.main()
