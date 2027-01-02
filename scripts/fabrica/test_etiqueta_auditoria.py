import json
import unittest

from scripts.fabrica import etiqueta
from scripts.freios.instalar import Falha

ENSAIO = "Ensaio da fábrica / Auditoria de dependências"
OBRIGATORIA = "Auditoria de dependências"


def de_pr(**conclusoes):
    runs = [{"name": nome, "conclusion": conclusoes.get(nome, "success")} for nome in etiqueta.CHECKS_DO_HOME]
    return lambda *_, **__: json.dumps({"check_runs": runs})


class AuditoriaDoEnsaioPulada(unittest.TestCase):
    def test_commit_de_pr_passa_com_o_ensaio_pulado_e_a_obrigatoria_verde(self):
        etiqueta.exigir_checks("a" * 40, de_pr(**{ENSAIO: "skipped"}))

    def test_falha_do_ensaio_ou_obrigatoria_pulada_continuam_barrando(self):
        for caso in ({ENSAIO: "failure"}, {ENSAIO: "skipped", OBRIGATORIA: "skipped"}, {"Freios": "skipped"}):
            with self.subTest(caso=caso), self.assertRaises(Falha):
                etiqueta.exigir_checks("a" * 40, de_pr(**caso))


if __name__ == "__main__":
    unittest.main()
