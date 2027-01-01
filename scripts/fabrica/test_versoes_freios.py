import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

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
        run, jobs = rodada(
            1, 120, "failure", run_attempt=2, updated_at=hora(150), anteriores=[{"conclusion": "failure"}]
        )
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
        run.update(anteriores=[{"conclusion": "cancelled"}], updated_at=hora(106))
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

    def test_recusa_listas_curtas_ids_repetidos_e_historico_truncado(self):
        run, jobs = rodada(1, 60, path=".github/workflows/freios.yml")
        itens = [dict(j, id=i) for i, j in enumerate(jobs, 1)]

        def coletar(total, execucoes, quantidade, trabalhos):
            def ler(url):
                if url.endswith("/runs/1"):
                    return run
                if "/workflows/" in url:
                    return {"total_count": total, "workflow_runs": execucoes}
                return {"total_count": quantidade, "jobs": trabalhos}

            return list(v.coletar([1], ler))

        for caso in [
            (2, [run], 2, itens),
            (1, [run], 3, itens),
            (2, [run, run], 2, itens),
            (1, [run, run], 2, itens),
            (1, [run], 2, [*itens, itens[0]]),
            (1, [run], 2, [itens[0], itens[1] | {"id": 1}]),
            (1, [run | {"id": 2}], 2, itens),
        ]:
            with self.subTest(caso=caso), self.assertRaises(ValueError):
                coletar(*caso)
        with self.assertRaisesRegex(ValueError, "truncado"):
            coletar(1000, [run], 2, itens)

    def test_repeticao_parcial_confere_ids_antes_de_descontar_copias_do_github(self):
        run, jobs = rodada(1, 60, run_attempt=2, updated_at=hora(110), path=".github/workflows/freios.yml")
        jobs[1]["conclusion"] = "failure"
        jobs.append(jobs[0] | {"run_attempt": 2, "created_at": hora(90)})
        jobs.append(job("Freios", (90, 100, 109), tentativa=2))

        def ler(url):
            if url.endswith("/runs/1"):
                return run
            if "/workflows/" in url:
                return {"total_count": 1, "workflow_runs": [run]}
            if url.endswith("/attempts/1"):
                return {"conclusion": "failure"}
            return {"total_count": 4, "jobs": [dict(j, id=i) for i, j in enumerate(jobs, 1)]}

        linha = v.relatorio(v.coletar([1], ler))["versoes"][0]
        self.assertEqual(linha["categoria"], "success")
        self.assertEqual(linha["minutos_maquina"], 1.05)
        self.assertEqual(linha["total_s"], 110)

    def test_recusa_segunda_pagina_repetida_mesmo_com_total_correto(self):
        run, jobs = rodada(1, 60, path=".github/workflows/freios.yml")

        def ler(url):
            if url.endswith("/runs/1"):
                return run
            if "/workflows/" in url:
                return {"total_count": 1, "workflow_runs": [run]}
            pagina = int(url.split("page=")[-1])
            itens = [j | {"id": i} for i, j in enumerate(jobs, 1)] if pagina <= 2 else []
            return {"total_count": 4, "jobs": itens}

        with patch.object(v.medicao, "PAGINA", 2), self.assertRaises(ValueError):
            list(v.coletar([1], ler))

    def test_resumo_de_pr_nao_inclui_push(self):
        dados = v.relatorio([rodada(1, 60), rodada(2, 600, event="push", pull_requests=[])])
        self.assertEqual(dados["resumo"]["success"]["total_s"], [60, 60, 60])
        self.assertEqual(dados["resumo_push"]["success"]["total_s"], [600, 600, 600])

    def test_carga_aceita_apenas_dois_contadores_inteiros_nao_negativos(self):
        for valor in ["texto", {"nota": "texto"}, [], [1], [1, 2, 3], [1, -2], [False, 1], [1.0, 0], [1, "2"], None]:
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                v.relatorio([rodada(1, 60)], {"1": valor})
        self.assertEqual(v.relatorio([rodada(1, 60)], {"1": [0, 3]})["versoes"][0]["carga"], [0, 3])

    def test_cli_sem_comparacao_rejeita_cargas_antes_da_consulta_e_da_saida(self):
        with (
            patch("sys.argv", ["versoes_freios", "1", "--cargas", "carga.json"]),
            patch.object(v, "coletar") as consulta,
            patch("builtins.print") as saida,
        ):
            for texto in ['{"1":{"nota":"texto"}}', "null", "[]", '{"2":[0,-1]}']:
                with patch.object(v.Path, "read_text", return_value=texto), self.assertRaises(ValueError):
                    v.main()
            consulta.assert_not_called()
            saida.assert_not_called()

    def test_sha_criado_apos_cancelamento_nao_substitui_a_versao_repetida(self):
        amostra = [
            rodada(1, 30, "cancelled"),
            rodada(2, 110, head_sha="1", created_at=hora(90)),
            rodada(3, 100, created_at=hora(60)),
        ]
        linha = v.relatorio(amostra)["versoes"][0]
        self.assertEqual(linha["possivel_substituicao"], [])
        self.assertEqual(linha["cancelamentos"], [[hora(0), hora(30)]])

    def test_tentativa_cancelada_sem_horario_nao_usa_o_fim_da_repeticao(self):
        run, jobs = rodada(
            1, 30, "cancelled", run_attempt=2, anteriores=[{"conclusion": "cancelled"}], updated_at=hora(110)
        )
        run["conclusion"] = "success"
        jobs.append(job("Freios", (90, 100, 110), tentativa=2))
        outra = rodada(2, 100, created_at=hora(60))
        self.assertFalse(v.relatorio([(run, jobs), outra])["versoes"][0]["possivel_substituicao"])

    def test_preserva_as_janelas_das_tentativas_canceladas_sem_usar_o_intervalo_entre_elas(self):
        run, jobs = rodada(1, 120, "cancelled", run_attempt=2, run_started_at=hora(90))
        run["anteriores"] = [rodada(1, 30, "cancelled")[0]]
        outras = [rodada(i, 150, created_at=hora(i)) for i in [20, 50, 100]]
        linha = v.relatorio([(run, jobs), *outras])["versoes"][0]
        self.assertEqual(linha["possivel_substituicao"], ["20", "100"])
        self.assertEqual(linha["cancelamentos"], [[hora(0), hora(30)], [hora(90), hora(120)]])

    def test_atualizacao_anterior_ao_fim_de_um_job_invalida_o_verde(self):
        run, jobs = rodada(1, 60)
        for indice in (0, 1):
            alterados = [dict(j) for j in jobs]
            alterados[indice]["completed_at"] = hora(200)
            dados = v.relatorio([(run, alterados)])
            self.assertEqual(dados["versoes"][0]["categoria"], "incompleta")
            self.assertFalse(dados["prs"][7])

    def test_cancelamento_final_prevalece_e_pulado_nao_consume_fila(self):
        run, jobs = rodada(1, 510)
        jobs.append(job("ignorado", (0, 500, 500), "skipped"))
        final = rodada(2, 600, "cancelled", head_sha="1", created_at=hora(550))
        linha = v.relatorio([(run, jobs), final])["versoes"][0]
        self.assertEqual(linha["categoria"], "cancelled")
        self.assertEqual(linha["espera_max_s"], 3)

    def test_navegador_pulado_inteiro_pela_selecao_conta_como_dispensado(self):
        nome = "Testes do X no navegador (${{ matrix.parte }} de 5)"
        pulado = job(nome, (0, 1, 1), "skipped")
        self.assertEqual(v.navegador([pulado]), "dispensado")
        self.assertIsNone(v.navegador([pulado, job(nome, (0, 1, 2), "failure")]))
        self.assertIsNone(v.navegador([job("Freios", (0, 1, 2))]))
        rodou = job(nome, (0, 1, 2)) | {"steps": [{"name": "Testes do X no navegador", "conclusion": "success"}]}
        self.assertEqual(v.navegador([rodou]), "executado")

    def test_le_somente_freios_incluindo_runs_do_mesmo_sha_e_todas_as_tentativas(self):
        r, jobs = rodada(10, 60)
        r["path"] = ".github/workflows/freios.yml"

        def ler(url):
            if url.endswith("/actions/runs/10"):
                return r
            if "/workflows/freios.yml/runs?head_sha=10&" in url:
                return {"total_count": 1, "workflow_runs": [r]}
            if "/runs/10/jobs?filter=all&" in url:
                return {"total_count": 2, "jobs": [dict(j, id=i) for i, j in enumerate(jobs, 1)]}
            self.fail(url)

        dados = v.relatorio(v.coletar([10, 10], ler))
        self.assertEqual(dados["versoes"][0]["tentativas"], 1)
        self.assertEqual(dados["versoes"][0]["espera_max_s"], 3)
        self.assertEqual(dados["resumo"]["success"]["agregacao_s"], [2, 2, 2])
