import unittest
from datetime import datetime, timedelta, timezone

from scripts.fabrica import versoes_freios as v


def hora(s):
    return (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=s)).isoformat()


def job(nome, tempos, resultado="success", tentativa=1):
    criada, inicio, fim = tempos
    return dict(
        name=nome,
        created_at=hora(criada),
        started_at=hora(inicio),
        completed_at=hora(fim),
        conclusion=resultado,
        runner_id=9,
        run_attempt=tentativa,
    )


def rodada(numero, fim, resultado="success", **campos):
    run = dict(
        id=numero,
        name="Freios",
        head_sha=str(numero),
        event="pull_request",
        pull_requests=[{"number": 7}],
        created_at=hora(0),
        updated_at=hora(fim),
        conclusion=resultado,
        run_attempt=1,
    )
    run.update(campos)
    return run, [job("Testes", (1, 4, fim - 4), resultado), job("Freios", (fim - 4, fim - 2, fim), resultado)]


class Versoes(unittest.TestCase):
    def test_alvo_teto_e_percentil_sem_interpolar(self):
        dados = v.relatorio([rodada(i, i) for i in [120, 180, 300, 301]])
        self.assertEqual([x["prazo"] for x in dados["versoes"]], ["alvo", "no teto", "no teto", "excedido"])
        self.assertEqual(dados["resumo"]["success"]["total_s"], [240, 301, 301])
        self.assertEqual(dados["prs"], {7: False})

    def test_repeticao_parcial_e_nova_execucao_do_mesmo_sha(self):
        run, jobs = rodada(1, 120, "failure", run_attempt=2, updated_at=hora(150), anteriores=["failure"])
        jobs[0]["conclusion"] = "cancelled"
        jobs.append(job("Freios", (120, 130, 150), "failure", 2))
        outro, finais = rodada(2, 320, head_sha="1", created_at=hora(200))
        finais[0] = job("Testes", (200, 220, 316))
        dados = v.relatorio([(outro, finais), (run, jobs)])
        (linha,) = dados["versoes"]
        self.assertEqual(linha["total_s"], 320)
        self.assertEqual(linha["tentativas"], 3)
        self.assertEqual(linha["espera_max_s"], 20)
        self.assertEqual(linha["agregacao_s"], 24)
        self.assertEqual(linha["maior_job_s"], 112)
        self.assertAlmostEqual(linha["minutos_maquina"], 232 / 60, places=3)
        self.assertEqual(linha["resultados"], ["failure", "failure", "success"])
        self.assertEqual(linha["jobs_cancelados"], 1)
        self.assertEqual(linha["runs"], [1, 2])

    def test_nao_premia_falha_rapida_nem_descarta_cancelamento_ou_pendente(self):
        cancelada, jobs = rodada(2, 40, "cancelled")
        jobs[0].update(runner_id=None, started_at=None)
        dados = v.relatorio([rodada(1, 20, "failure"), (cancelada, jobs), rodada(3, 10, None)])
        a, b, c = dados["versoes"]
        self.assertEqual([a["categoria"], b["categoria"], c["categoria"]], ["failure", "cancelled", "incompleta"])
        self.assertEqual(b["minutos_maquina"], 0.0333)
        self.assertIsNone(c["total_s"])
        self.assertFalse(any(x["atingiu"] for x in (a, b, c)))
        self.assertFalse(dados["prs"][7])

    def test_sem_agregador_ou_tentativa_ausente_nao_afirma_sucesso(self):
        r, jobs = rodada(1, 60)
        for amostra in [[(r, [])], [(r, jobs[:1])], [rodada(1, 60, run_attempt=2)]]:
            with self.subTest(amostra=amostra):
                self.assertEqual(v.relatorio(amostra)["versoes"][0]["categoria"], "incompleta")

    def test_agregador_pulado_e_fim_anterior_ao_inicio_nao_podem_ficar_verdes(self):
        run, jobs = rodada(1, 60)
        for alteracao in [{"conclusion": "skipped"}, {"completed_at": hora(10)}, {"started_at": None}]:
            with self.subTest(alteracao=alteracao):
                amostra = [(run, [jobs[0], jobs[-1] | alteracao])]
                self.assertFalse(v.relatorio(amostra)["versoes"][0]["atingiu"])

    def test_separa_pr_e_push_e_nao_supoe_substituicao_por_ramo(self):
        amostra = [
            rodada(1, 80),
            rodada(2, 90, head_sha="1", pull_requests=[{"number": 8}]),
            rodada(3, 60, head_sha="1", event="push", pull_requests=[]),
            rodada(4, 70, pull_requests=[]),
        ]
        dados = v.relatorio(amostra)
        self.assertEqual(len(dados["versoes"]), 4)
        self.assertEqual(dados["prs"], {7: True, 8: True})
        self.assertEqual(dados["versoes"][-1]["categoria"], "incompleta")

    def test_novo_sha_na_mesma_pr_mostra_possivel_substituicao_mas_nao_apaga_o_cancelado(self):
        cancelada = rodada(1, 60, "cancelled")
        nova = rodada(2, 110, created_at=hora(55))
        linhas = v.relatorio([cancelada, nova])["versoes"]
        self.assertEqual(linhas[0]["possivel_substituicao"], ["2"])
        self.assertEqual(linhas[0]["categoria"], "cancelled")
        self.assertFalse(linhas[1]["possivel_substituicao"])

    def test_carga_exige_tres_pares_distintos_e_o_mesmo_escopo(self):
        def linha(i, tempo):
            return dict(
                runs=[i],
                inicio=hora(i),
                pr=i,
                categoria="success",
                total_s=tempo,
                carga=[3 * i, 1],
                navegador="executado",
            )

        antes = [linha(i, 150) for i in [1, 2, 3]]
        depois = [dict(linha(i, 180), runs=[i + 10]) for i in [1, 2, 3]]
        self.assertEqual(v.comparar(antes, depois)["resultado"], "piorou")
        self.assertEqual(v.comparar(depois, antes)["resultado"], "ganhou")
        self.assertEqual(v.comparar(antes, [dict(x, total_s=150) for x in depois])["resultado"], "empatou")
        for campos in [
            dict(carga=None),
            dict(carga=[22, 10]),
            dict(navegador="dispensado"),
            dict(categoria="failure"),
            dict(carga=[3, 1]),
            dict(runs=[1]),
        ]:
            with self.subTest(campos=campos):
                amostra = depois[:2] + [dict(depois[2], **campos)]
                self.assertEqual(v.comparar(antes, amostra)["resultado"], "inconclusivo")

    def test_conclusao_da_tentativa_pode_divergir_do_agregador(self):
        run, jobs = rodada(5, 65, run_attempt=2)
        jobs[-1]["conclusion"] = "failure"
        jobs.append(job("Freios", (100, 103, 105), tentativa=2))
        run.update(anteriores=["cancelled"], updated_at=hora(106))
        self.assertEqual(v.relatorio([(run, jobs)])["versoes"][0]["resultados"], ["cancelled", "success"])

    def test_fila_sem_runner_cobra_espera_mas_nao_minutos_de_maquina(self):
        run, jobs = rodada(1, 100, "cancelled")
        jobs[0].update(runner_id=None, started_at=hora(1))
        linha = v.relatorio([(run, jobs)])["versoes"][0]
        self.assertEqual(linha["espera_max_s"], 95)
        self.assertEqual(linha["minutos_maquina"], 0.0333)

    def test_completa_apenas_pr_ausente_e_univoca(self):
        for numeros, esperado in [([], None), ([9], 9), ([8, 9], None)]:
            run, _ = rodada(5, 50, pull_requests=[])

            def ler(url, numeros=numeros):
                self.assertEqual(url, "repos/itsfromvinicius/home-repo/commits/5/pulls?per_page=2")
                return [{"number": n, "title": "extra"} for n in numeros]

            resolvida = v.vincular(run, ler, {})
            self.assertEqual(v.chave(resolvida)[1], esperado)
            self.assertEqual(resolvida["pull_requests"], [{"number": 9}] if esperado else [])

    def test_sem_pr_em_push_e_com_varias_em_actions_nao_consulta_commit(self):
        for evento, prs in [("push", []), ("pull_request", [{"number": 1}, {"number": 2}])]:
            run, _ = rodada(1, 80, event=evento, pull_requests=prs)
            self.assertIsNone(v.chave(v.vincular(run, self.fail, {}))[1])

    def test_le_somente_freios_incluindo_runs_do_mesmo_sha_e_todas_as_tentativas(self):
        r, jobs = rodada(10, 60)
        r["path"] = ".github/workflows/freios.yml"

        def ler(url):
            if url.endswith("/actions/runs/10"):
                return r
            if "/workflows/freios.yml/runs?head_sha=10&" in url:
                return {"total_count": 1, "workflow_runs": [r]}
            if "/runs/10/jobs?filter=all&" in url:
                return {"jobs": jobs}
            self.fail(url)

        dados = v.relatorio(v.coletar([10, 10], ler))
        self.assertEqual(dados["versoes"][0]["tentativas"], 1)
        self.assertEqual(dados["versoes"][0]["espera_max_s"], 3)
        self.assertEqual(dados["resumo"]["success"]["agregacao_s"], [2, 2, 2])
