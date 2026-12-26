import contextlib
import io
import json
import subprocess
import unittest
from unittest import mock

from scripts.fabrica import mesclar, porta
from scripts.fabrica.comum import Recusa

HEAD, NOVO = "a" * 40, "c" * 40
CORPO = "Door: two-way"
LIMPA = {"veredito": "CLEAN", "risco": "BAIXA", "achados": []}


def check(nome="Freios", conclusao="success", estado="completed", numero=5):
    return {"id": numero, "name": nome, "status": estado, "conclusion": conclusao}


def verdes(*mais):
    return [*(check(nome, numero=1) for nome in mesclar.EXIGIDOS), *mais]


REGISTRO_VELHO = check("Registro da PR", "failure", numero=2)


def tarefa(numero, *etiquetas, estado="OPEN", repo="X/y"):
    return {"number": numero, "state": estado, "repository": {"nameWithOwner": repo}, "labels": {"nodes": [{"name": nome} for nome in etiquetas]}}


class Mesclar(unittest.TestCase):
    def setUp(self):
        self.pr = {"head": {"sha": HEAD}, "state": "open", "body": CORPO, "base": {"ref": "main"}, "draft": True, "labels": [{"name": "fabrica:pronta"}], "merge_commit_sha": NOVO}
        self.checks, self.da_main, self.comandos, self.relogio = [verdes()], "success", [], 0
        self.saiu, self.corpo, self.tarefas = {}, CORPO, []
        for alvo, nome, troca in ((mesclar, "gh", self.gh), (mesclar, "saida", lambda _, **c: self.saiu.update(c)), (mesclar.time, "sleep", self.dormir),
                                  (mesclar.time, "monotonic", lambda: self.relogio), (subprocess, "run", lambda c, **_: self.comandos.append(c))):
            um = mock.patch.object(alvo, nome, troca)
            um.start()
            self.addCleanup(um.stop)

    def dormir(self, segundos):
        self.relogio += segundos

    def gh(self, caminho, *_, entrada=None):
        if "/check-runs" in caminho:
            self.assertIn(HEAD, caminho)
            return [{"check_runs": self.checks.pop(0) if len(self.checks) > 1 else self.checks[0]}]
        if caminho == "graphql":
            self.assertEqual(json.loads(entrada)["variables"], {"d": "x", "n": "y", "p": 5})
            return {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {"nodes": self.tarefas}}}}}
        if entrada:
            self.comandos.append([caminho, entrada])
            return None
        if "/runs?" in caminho:
            self.assertIn(NOVO, caminho)
            return {"workflow_runs": [{"status": "completed", "conclusion": self.da_main, "html_url": "x"}]}
        return self.pr

    def rodar(self, revisao=LIMPA, qual="ida e volta"):
        ambiente = {"GITHUB_REPOSITORY": "x/y", "GITHUB_RUN_ID": "9", "NUMERO": "5", "HEAD": HEAD, "CORPO": porta.marca_do_corpo(self.corpo), "PRINCIPAL": "main", "FLUXOS_DA_MAIN": "freios.yml",
                    "REVISAO": json.dumps(revisao), "PORTA": json.dumps({"qual": qual, "motivos": []})}
        with contextlib.redirect_stdout(io.StringIO()):
            mesclar.mesclar(ambiente)

    def recusada(self, **args):
        with self.assertRaises(Recusa) as erro:
            self.rodar(**args)
        return str(erro.exception)

    def mesclou(self):
        return [c for c in self.comandos if c[:3] == ["gh", "pr", "merge"]]

    def test_mescla_no_head_exato_e_roda_os_testes_da_main(self):
        self.checks = [verdes(check(estado="queued", conclusao=None)), verdes(check("Pulado", "skipped"))]
        self.rodar()
        self.assertEqual(self.mesclou(), [["gh", "pr", "merge", "5", "--repo", "x/y", "--merge", "--match-head-commit", HEAD]])
        self.assertEqual(self.comandos[-1], ["repos/x/y/actions/workflows/freios.yml/dispatches", '{"ref": "main"}'])
        self.assertEqual(self.saiu, {"commit": NOVO})

    def pedidos(self, trecho):
        return [(c[0], json.loads(c[1])) for c in self.comandos if trecho in c[0]]

    def test_fecha_a_tarefa_e_acorda_a_fila_do_spec_dela(self):
        self.tarefas = [tarefa(7, "spec:3", "bug"), tarefa(8, "spec:3", estado="CLOSED"), tarefa(9, "spec:4", repo="outro/repo")]
        self.rodar()
        self.assertEqual(self.pedidos("/issues/"), [("repos/x/y/issues/7", {"state": "closed", "state_reason": "completed"})])
        self.assertEqual(self.pedidos("agent-implement-spec"), [("repos/x/y/actions/workflows/agent-implement-spec.yml/dispatches", {"ref": "main", "inputs": {"spec_issue": "3"}})])

    def test_main_vermelha_para_a_fila_do_spec(self):
        self.tarefas, self.da_main = [tarefa(7, "spec:3")], "failure"
        self.recusada()
        self.assertEqual(self.pedidos("agent-implement-spec"), [])

    def test_nao_mescla(self):
        for args in ({"qual": "sem volta"}, {"revisao": {**LIMPA, "veredito": "FINDINGS"}}):
            self.assertIn("só entra sozinha", self.recusada(**args))
        boa = self.pr
        for muda in ({"head": {"sha": NOVO}}, {"state": "closed"}, {"base": {"ref": "outra"}}, {"labels": []}, {"body": CORPO + "\nApaga x."}):
            with self.subTest(muda=muda):
                self.pr = {**boa, **muda}
                self.recusada()
        self.assertEqual(self.mesclou(), [])

    def test_ci_vermelho_parado_ou_sem_nenhum_verde_nao_mescla(self):
        for checks, motivo in ((verdes(check(conclusao="failure")), "vermelho"), (verdes(check("e2e", "cancelled")), "vermelho"), ([], "tempo"), (verdes(REGISTRO_VELHO), "vermelho"),
                               (verdes(REGISTRO_VELHO, check(conclusao="failure")), "vermelho: Freios, Registro da PR"),
                               (verdes(check(estado="in_progress", conclusao=None)), "tempo"), (verdes(check(conclusao="skipped")), "tempo"), (verdes()[1:], "tempo"), (verdes()[:-1], "tempo")):
            with self.subTest(motivo=motivo, checks=checks):
                self.checks = [checks]
                self.assertIn(motivo, self.recusada())
        self.assertEqual(self.mesclou(), [])

    def test_commit_novo_durante_a_espera_nao_mescla(self):
        velha = self.pr
        trocas = iter([velha, {**velha, "head": {"sha": NOVO}}])
        original = self.gh
        with mock.patch.object(mesclar, "gh", lambda c, *a, **k: next(trocas) if c.endswith("/pulls/5") else original(c, *a, **k)):
            self.assertIn("mudou depois", self.recusada())
        self.assertEqual(self.mesclou(), [])

    def test_o_registro_velho_vermelho_espera_o_check_acordar(self):
        self.checks = [verdes(REGISTRO_VELHO), verdes(REGISTRO_VELHO, check("Registro da PR", numero=3))]
        self.rodar()
        self.assertEqual(len(self.mesclou()), 1)

    def test_corpo_sem_two_way_nao_mescla(self):
        self.corpo = self.pr["body"] = "Door: one-way"
        self.assertIn("two-way", self.recusada())

    def test_main_vermelha_avisa(self):
        self.da_main = "failure"
        self.assertIn("main ficou vermelha", self.recusada())


if __name__ == "__main__":
    unittest.main()
