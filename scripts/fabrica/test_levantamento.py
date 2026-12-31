import json
import unittest

from scripts.fabrica import diagnostico as d
from scripts.fabrica import levantamento as lev


def execucao(numero, criada, **campos):
    base = {
        "databaseId": numero,
        "createdAt": criada,
        "headBranch": "agent/issue-1",
        "headSha": "abc",
        "displayTitle": "t",
        "url": f"https://x/runs/{numero}",
        "conclusion": "failure",
    }
    return {**base, **campos}


class Gh:
    def __init__(self, execucoes, logs, atras=1):
        self.execucoes, self.logs, self.atras, self.chamadas = execucoes, logs, atras, []
        self.prs = []

    def __call__(self, *argumentos):
        self.chamadas.append(argumentos)
        if argumentos[:2] == ("pr", "list"):
            return json.dumps(self.prs)
        if argumentos[:2] == ("run", "list"):
            fluxo = argumentos[argumentos.index("--workflow") + 1]
            return json.dumps(self.execucoes.get(fluxo, []))
        if argumentos[:2] == ("run", "view"):
            return self.logs.get(argumentos[2], "")
        if "compare" in argumentos[1]:
            return str(self.atras)
        return "base123"


class Levantamento(unittest.TestCase):
    def test_junta_os_quatro_workflows_em_ordem_e_compara_o_ramo(self):
        gh = Gh(
            {
                "agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")],
                "agent-implement.yml": [execucao(1, "2026-12-30T10:00:00Z", headBranch="main", displayTitle="#5")],
            },
            {"1": "Error: read ECONNRESET", "2": "Missing required env var: PROTEGIDA"},
        )
        linhas = lev.levantar("2026-12-28", gh)
        self.assertEqual([p.destino for _, p in linhas], [d.REPETIR, d.ATUALIZAR])
        self.assertEqual([f.pr for f, _ in linhas], ["#5", "agent/issue-1"])
        listados = {c[c.index("--workflow") + 1] for c in gh.chamadas if c[:2] == ("run", "list")}
        self.assertEqual(listados, set(lev.FLUXOS))
        self.assertIn("repos/{owner}/{repo}/compare/abc...base123", [c[1] for c in gh.chamadas if c[0] == "api"])

    def test_ramo_em_dia_nao_esta_atras(self):
        gh = Gh(
            {"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]},
            {"2": "Missing required env var: PROTEGIDA"},
            atras=0,
        )
        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.ISSUE)

    def test_log_ilegivel_vai_ao_chief_e_cancelada_nao_entra_como_maquina(self):
        def gh(*argumentos):
            if argumentos[:2] == ("run", "view"):
                raise lev.SemLeitura("sem log")
            return Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]}, {})(*argumentos)

        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.CHIEF)

    def test_falha_ao_iniciar_conta_como_maquina(self):
        gh = Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z", conclusion="startup_failure")]}, {})
        self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.REPETIR)

    def test_pr_com_pergunta_ou_sem_volta_vai_para_quem_decide(self):
        for pr in (
            {"labels": [{"name": "needs-a-human"}], "body": ""},
            {"labels": [], "body": "- **Door:** one-way\n"},
        ):
            with self.subTest(pr):
                gh = Gh({"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z")]}, {"2": "FAILED (errors=1)"})
                gh.prs = [pr]
                self.assertEqual(lev.levantar("2026-12-28", gh)[0][1].destino, d.PERGUNTAR)

    def test_texto_conta_destinos_e_lista_cada_falha_sem_copiar_o_log(self):
        gh = Gh(
            {"agent-review.yml": [execucao(2, "2026-12-31T10:00:00Z"), execucao(3, "2026-12-31T11:00:00Z")]},
            {"2": "Your credit balance is too low SEGREDO-DO-LOG", "3": "algo estranho"},
        )
        texto = lev.texto(lev.levantar("2026-12-28", gh))
        self.assertIn("2 falhas: 0 com destino automático, 1 para quem decide, 1 para o chief.", texto)
        self.assertIn("| https://x/runs/2 | dono | perguntar | gasto |", texto)
        self.assertIn("| https://x/runs/3 | desconhecida | avisar o chief |", texto)
        self.assertNotIn("SEGREDO-DO-LOG", texto)


if __name__ == "__main__":
    unittest.main()
