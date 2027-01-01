import unittest
from pathlib import Path

import yaml

FLUXOS = Path(__file__).resolve().parents[2] / ".github/workflows"


def sem_valor(no, caminho=()):
    filhos = no.items() if isinstance(no, dict) else enumerate(no) if isinstance(no, list) else ()
    for chave, valor in filhos:
        if chave is not True:
            yield from [(*caminho, chave)] if valor is None else sem_valor(valor, (*caminho, chave))


class Forma(unittest.TestCase):
    def test_nenhum_workflow_nem_acao_tem_chave_sem_valor(self):
        arquivos = sorted(FLUXOS.parent.rglob("*.yml"))
        self.assertIn(FLUXOS / "agent-implement-pr.yml", arquivos)
        for arquivo in arquivos:
            with self.subTest(arquivo=arquivo.name):
                self.assertEqual([], list(sem_valor(yaml.safe_load(arquivo.read_text(encoding="utf-8")))))

    def test_acha_a_chave_sem_valor_e_deixa_o_gatilho_em_paz(self):
        passo = "on:\n  pull_request:\njobs:\n  a:\n    steps:\n      - run: x\n        {}:\n"
        for chave in ("env", "with", "outputs"):
            self.assertEqual([("jobs", "a", "steps", 0, chave)], list(sem_valor(yaml.safe_load(passo.format(chave)))))
        self.assertEqual([("jobs", "a", "steps")], list(sem_valor(yaml.safe_load("jobs:\n  a:\n    steps:\n"))))


if __name__ == "__main__":
    unittest.main()
