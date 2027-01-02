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


DA_VARIAVEL = "${{ vars.FABRICA_AMBIENTE }}"


def passos_sem_a_variavel(dados):
    for nome, job in dados["jobs"].items():
        for passo in job.get("steps", ()):
            ambiente = {**dados.get("env", {}), **job.get("env", {}), **passo.get("env", {})}
            if "scripts.fabrica" in passo.get("run", "") and ambiente.get("FABRICA_AMBIENTE") != DA_VARIAVEL:
                yield nome, passo["name"]


class Variavel(unittest.TestCase):
    def test_todo_passo_que_roda_a_fabrica_recebe_a_variavel(self):
        for arquivo in sorted(FLUXOS.glob("agent-*.yml")):
            with self.subTest(arquivo=arquivo.name):
                self.assertEqual([], list(passos_sem_a_variavel(yaml.safe_load(arquivo.read_text(encoding="utf-8")))))

    def test_acha_o_passo_novo_que_ficou_sem_ela(self):
        passo = {"name": "novo", "run": "python3 -m scripts.fabrica.entrada liberar"}
        dados = {"jobs": {"a": {"steps": [passo, {"name": "outro", "run": "true"}]}}}
        self.assertEqual([("a", "novo")], list(passos_sem_a_variavel(dados)))
        for onde in (dados, dados["jobs"]["a"], passo):
            onde["env"] = {"FABRICA_AMBIENTE": DA_VARIAVEL}
            self.assertEqual([], list(passos_sem_a_variavel(dados)))
            onde["env"] = {"FABRICA_AMBIENTE": "fixo"}
            self.assertEqual([("a", "novo")], list(passos_sem_a_variavel(dados)))
            del onde["env"]

    def test_conserto_da_pr_nao_repete_o_que_o_fluxo_ja_da_aos_passos(self):
        dados = yaml.safe_load((FLUXOS / "agent-implement-pr.yml").read_text(encoding="utf-8"))
        geral = dados["env"]
        for nome, job in dados["jobs"].items():
            for passo in job.get("steps", ()):
                repetidas = [chave for chave, valor in passo.get("env", {}).items() if geral.get(chave) == valor]
                with self.subTest(job=nome, passo=passo.get("name") or passo.get("id")):
                    self.assertEqual([], repetidas)
        for nome, comando in (("relatar", "observador relatar"), ("decidir", "conserto decidir")):
            (passo,) = [p for p in dados["jobs"][nome]["steps"] if comando in p.get("run", "")]
            self.assertLessEqual({"GH_REPO", "PR_NUMBER", "HEAD_SHA", "LEFT_SHA"}, {*geral, *passo["env"]})

    def test_implementacao_nao_repete_no_passo_o_que_o_job_ja_da(self):
        dados = yaml.safe_load((FLUXOS / "agent-implement.yml").read_text(encoding="utf-8"))
        for nome, job in dados["jobs"].items():
            geral = {**dados["env"], **job.get("env", {})}
            for passo in job.get("steps", ()):
                repetidas = [chave for chave, valor in passo.get("env", {}).items() if geral.get(chave) == valor]
                with self.subTest(job=nome, passo=passo.get("name")):
                    self.assertEqual([], repetidas)
        self.assertEqual("${{ vars.FABRICA_FILA }}", dados["jobs"]["liberar"]["env"]["FABRICA_FILA"])
        do_fim = dados["jobs"]["finish"]["env"]
        self.assertEqual("${{ vars.FABRICA_DESTRAVA }}", do_fim.get("FABRICA_DESTRAVA"))
        self.assertEqual("${{ needs.implement.outputs.relato }}", do_fim.get("RELATO"))

    def test_quem_conta_as_vagas_recebe_o_teto_e_a_chave_do_conserto(self):
        for arquivo, nome in (("agent-implement.yml", "liberar"), ("agent-promote-queued.yml", "promote")):
            job = yaml.safe_load((FLUXOS / arquivo).read_text(encoding="utf-8"))["jobs"][nome]
            (passo,) = [p for p in job["steps"] if "scripts.fabrica.fila" in p.get("run", "")]
            ambiente = {**job.get("env", {}), **passo["env"]}
            for chave in ("FABRICA_TETO", "FABRICA_REVISAO"):
                with self.subTest(arquivo=arquivo, chave=chave):
                    self.assertEqual(f"${{{{ vars.{chave} }}}}", ambiente.get(chave))


if __name__ == "__main__":
    unittest.main()
