import json
import subprocess
import unittest

from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_diagnostico import diagnosticar, execucao

PESSOA = "The run was canceled by @alguem."
FILA = "Canceling since a higher priority waiting request for fabrica-fila-issues exists"
PRAZO = "The job has exceeded the maximum execution time of 45m0s"
FIM_DO_PASSO = "##[error]Process completed with {} {{}}.".format("exit code")
SEM_GRAVAR = "##[error]The agent left uncommitted changes. The PR would not contain them."


def cancelada(*avisos, textos=()):
    return d.diagnosticar(execucao(*textos, conclusao="cancelled")._replace(avisos=avisos))


class Interrompida(unittest.TestCase):
    def test_cancelada_por_pessoa_ou_pela_fila_nao_repete(self):
        for chave, aviso in (("por-pessoa", PESSOA), ("pela-fila", FILA)):
            with self.subTest(chave):
                achado = cancelada("The operation was canceled.", aviso)
                self.assertEqual((d.CANCELADA, chave, aviso), achado[:3])
                self.assertIn("não repetir", achado.destino)

    def test_pessoa_que_cancela_vale_mais_que_prazo_e_que_o_log(self):
        achado = cancelada(PRAZO, PESSOA, textos=["CONFLICT (content): x", "FAILED (errors=1)"])
        self.assertEqual("por-pessoa", achado.chave)

    def test_prazo_do_job_e_do_agente_viram_tempo_esgotado(self):
        self.assertEqual((d.TEMPO, "prazo-do-job"), cancelada("The operation was canceled.", PRAZO)[:2])
        for passo in ("Build the ticket", "Fix the pull request", d.REVISAO, "Explore"):
            for codigo in (124, 137):
                with self.subTest(passo=passo, codigo=codigo):
                    fim = FIM_DO_PASSO.format(codigo)
                    achado = diagnosticar("FAILED (failures=1)", fim, passo=passo)
                    self.assertEqual((d.TEMPO, "prazo-do-agente"), achado)

    def test_outro_codigo_ou_outro_passo_nao_e_tempo_esgotado(self):
        for codigo, passo in ((1, "Build the ticket"), (1240, "Build the ticket"), (124, "Install the tools")):
            with self.subTest(codigo=codigo, passo=passo):
                achado = diagnosticar(FIM_DO_PASSO.format(codigo), passo=passo)
                self.assertEqual(d.DESCONHECIDA, achado[0])

    def test_mudanca_sem_commit_e_trabalho_nao_gravado(self):
        for texto in (SEM_GRAVAR, "##[error]The review left uncommitted changes."):
            with self.subTest(texto):
                self.assertEqual((d.NAO_GRAVADO, "sem-gravar"), diagnosticar(texto))
        self.assertEqual(d.DESCONHECIDA, diagnosticar("##[warning]The agent left uncommitted changes.")[0])

    def test_cancelada_sem_motivo_fica_desconhecida(self):
        self.assertEqual(d.DESCONHECIDA, cancelada("The operation was canceled.").causa)

    def test_frase_do_github_no_log_do_agente_nao_vale(self):
        for frase in (PESSOA, FILA, PRAZO):
            with self.subTest(frase):
                self.assertEqual(d.DESCONHECIDA, diagnosticar(f"##[error]{frase}")[0])


class LerAvisos(unittest.TestCase):
    def ler(self, conclusao, falha=False):
        pedidos = []

        def gh(*args):
            pedidos.append(args)
            if args[0] == "api":
                if falha:
                    raise subprocess.CalledProcessError(1, "gh")
                return json.dumps([{"message": "The operation was canceled."}, {"message": PRAZO}])
            if "--log-failed" in args:
                return ""
            jobs = [
                {"databaseId": 8, "conclusion": "success", "steps": []},
                {"databaseId": 9, "conclusion": conclusao, "steps": []},
            ]
            base = {"event": "issues", "headBranch": "main", "headSha": "a", "createdAt": "x"}
            return json.dumps(dict(base, conclusion=conclusao, jobs=jobs))

        return d.ler(55, gh=gh), [p[1] for p in pedidos if p[0] == "api"]

    def test_le_os_avisos_so_do_job_cancelado(self):
        lida, pedidos = self.ler("cancelled")
        self.assertEqual(["repos/{owner}/{repo}/check-runs/9/annotations"], pedidos)
        self.assertEqual(d.TEMPO, d.diagnosticar(lida).causa)

    def test_falha_comum_nao_pede_avisos(self):
        lida, pedidos = self.ler("failure")
        self.assertEqual(((), []), (lida.avisos, pedidos))

    def test_aviso_ilegivel_de_um_job_nao_esconde_o_do_outro(self):
        def gh(_api, caminho):
            if "/8/" in caminho:
                raise subprocess.CalledProcessError(1, "gh")
            return json.dumps([{"message": PESSOA}])

        jobs = [{"databaseId": n, "conclusion": "cancelled"} for n in (8, 9)]
        self.assertEqual((PESSOA,), d.avisos_dos_cancelados(jobs, gh))

    def test_aviso_ilegivel_nao_derruba_o_diagnostico(self):
        lida, _ = self.ler("cancelled", falha=True)
        self.assertEqual(d.DESCONHECIDA, d.diagnosticar(lida).causa)


if __name__ == "__main__":
    unittest.main()
