import contextlib
import io
import json
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import __main__ as comando
from scripts.fabrica import medicao
from scripts.freios.instalar import Falha

REPO = "dono/alvo"
DIA = ("2026-12-28", "2026-12-29")


def hora(texto):
    return f"2026-12-28T{texto}Z"


def pr(numero, **mudancas):
    base = {
        "number": numero,
        "created_at": hora("09:00:00"),
        "merged_at": hora("12:00:00"),
        "updated_at": hora("12:00:00"),
        "head": {"ref": f"pi/ramo-{numero}", "sha": f"c{numero}", "repo": {"full_name": REPO}},
    }
    return {**base, **mudancas}


def execucao(numero, **mudancas):
    base = {
        "id": numero,
        "name": "Freios",
        "conclusion": "success",
        "head_sha": "a",
        "created_at": hora("10:00:00"),
        "head_repository": {"full_name": REPO},
    }
    return {**base, **mudancas}


def trabalho(nome, comeco="10:00:10", fim="10:02:10", **mudancas):
    base = {
        "name": nome,
        "status": "completed",
        "conclusion": "success",
        "runner_id": 7,
        "run_attempt": 1,
        "created_at": hora("10:00:00"),
        "started_at": hora(comeco),
        "completed_at": hora(fim),
    }
    return {**base, **mudancas}


class GitHub:
    def __init__(self, prs=(), execucoes=(), trabalhos=None, por_ramo=None):
        self.prs, self.execucoes, self.trabalhos = list(prs), list(execucoes), trabalhos or {}
        self.por_ramo, self.commits, self.pedidos = por_ramo or {}, {}, []

    def __call__(self, caminho):
        self.pedidos.append(caminho)
        partes = urlsplit(caminho)
        busca = {nome: valores[0] for nome, valores in parse_qs(partes.query).items()}
        rota = partes.path.removeprefix(f"repos/{REPO}").strip("/")
        fatia = slice((int(busca.get("page", 1)) - 1) * 100, int(busca.get("page", 1)) * 100)
        if not rota:
            return {"default_branch": "main"}
        if rota == "pulls":
            return self.prs[fatia]
        if rota.startswith("commits/"):
            data = self.commits.get(rota.split("/")[1], hora("11:00:00"))
            return {"commit": {"committer": {"date": data}, "author": {"date": hora("08:00:00")}}}
        if rota == "actions/artifacts":
            return {"total_count": 0, "artifacts": []}
        if rota.endswith("/jobs"):
            itens = self.trabalhos.get(int(rota.split("/")[2]), [])
            return {"total_count": len(itens), "jobs": itens[fatia]}
        itens = self.por_ramo.get(busca["branch"], []) if "branch" in busca else self.no_periodo(busca["created"])
        return {"total_count": len(itens), "workflow_runs": itens[fatia]}

    def no_periodo(self, filtro):
        desde, ate = (medicao.instante(parte) for parte in filtro.split(".."))
        return [um for um in self.execucoes if desde <= medicao.instante(um["created_at"]) <= ate]


def medir(github, desde=DIA[0], ate=DIA[1]):
    fontes = medicao.Fontes(github, mapas=lambda desde, ate: {})
    return medicao.medir(REPO, medicao.instante(desde), medicao.instante(ate), fontes)


class Maquinas(unittest.TestCase):
    def test_fuso_mede_as_mesmas_prs_e_execucoes_em_utc(self):
        github = GitHub(
            prs=[pr(1, merged_at=hora("08:30:00"))],
            execucoes=[execucao(1, created_at=hora("08:00:00"))],
            trabalhos={1: [trabalho("teste")]},
        )
        local = medir(github, "2026-12-28T00:00-03:00", "2026-12-28T06:00-03:00")
        utc = medir(github, hora("03:00:00"), hora("09:00:00"))
        self.assertEqual((1, 1), (local["mescladas"], local["trabalhos"]))
        self.assertEqual(utc, local)

    def test_execucao_deslocada_entre_paginas_so_conta_uma_vez(self):
        github = GitHub(
            execucoes=[execucao(n) for n in [*range(100), *range(99, 150)]],
            trabalhos={n: [trabalho("teste")] for n in range(150)},
        )
        self.assertEqual(150, medir(github)["trabalhos"])
        self.assertEqual(1, sum("/runs/99/jobs" in url for url in github.pedidos))

    def test_copia_na_pagina_anterior_usa_espera_da_primeira_tentativa(self):
        copia = trabalho("teste", run_attempt=2, created_at=hora("10:30:00"))
        itens = [copia, *[trabalho(str(i), runner_id=0) for i in range(99)], trabalho("teste")]
        github = GitHub(execucoes=[execucao(1)], trabalhos={1: itens})
        medida = medir(github)
        self.assertEqual(1, medida["trabalhos"])
        self.assertEqual(10, medida["espera_p50_s"])
        self.assertIn("filter=all", next(url for url in github.pedidos if "/jobs?" in url))

    def test_na_fila_avisa_sem_contar_maquina(self):
        fila = trabalho("a", status="queued", runner_id=None, started_at=None, completed_at=None, conclusion=None)
        medida = medir(GitHub(execucoes=[execucao(1)], trabalhos={1: [fila]}))
        self.assertEqual((0, 1, None), (medida["trabalhos"], medida["sem_terminar"], medida["espera_p50_s"]))

    def test_intervalo_invertido_nao_gera_espera_negativa(self):
        self.assertEqual(0, medicao.segundos(hora("12:01:00"), hora("12:00:00")))

    def test_dois_segundos_inclusivos_ainda_podem_ser_divididos(self):
        inicio, fim = hora("12:00:00"), hora("12:00:01")
        github = GitHub(execucoes=[execucao(i, created_at=inicio if i < 500 else fim) for i in range(1000)])
        try:
            itens = medicao.execucoes_do_periodo(github, REPO, medicao.instante(inicio), medicao.instante(fim))
        except Falha:
            self.fail("um intervalo com dois segundos distintos ainda pode ser dividido")
        self.assertEqual(1000, len(itens))

    def test_trabalhos_minutos_e_espera_por_pr_mesclada(self):
        github = GitHub(
            prs=[pr(1), pr(2)],
            execucoes=[execucao(1), execucao(2, name="Ensaio")],
            trabalhos={
                1: [
                    trabalho("regras"),
                    trabalho("testes", "10:01:00", "10:07:00"),
                    trabalho("mais", "10:00:30", "10:01:30"),
                ],
                2: [trabalho("regras", "10:00:20", "10:01:20")],
            },
        )
        medida = medir(github)
        self.assertEqual((medida["trabalhos"], medida["minutos"]), (4, 10))
        self.assertEqual((medida["trabalhos_por_pr"], medida["minutos_por_pr"]), (2, 5))
        self.assertEqual((medida["espera_p50_s"], medida["espera_p90_s"]), (20, 60))
        passos = ["Ensaio / regras", "Freios / mais", "Freios / regras", "Freios / testes"]
        self.assertEqual(sorted(medida["passos"]), passos)
        self.assertEqual(medida["passos"]["Freios / testes"]["minutos"], 6)

    def test_etapas_do_fluxo_unico_ficam_separadas_e_somam_com_as_antigas(self):
        pasta = ".github/workflows/"
        novo = {"name": "Agent — Etiqueta", "path": pasta + "agent-etiqueta.yml"}
        antigo = {"name": "Agent — Research", "path": pasta + "agent-research.yml"}
        nomes = {1: novo["name"], 2: novo["name"], 3: antigo["name"], 4: "Agent — Spec do mapa"}
        github = GitHub(
            execucoes=[
                execucao(1, display_title="agent:research #7", **novo),
                execucao(2, display_title="agent:explore #8", **novo),
                execucao(3, display_title="agent:research #6", **antigo),
                execucao(4, display_title="Título", name=nomes[4], path=pasta + "agent-spec.yml"),
            ],
            trabalhos={n: [trabalho("etapa / explore", workflow_name=nome)] for n, nome in nomes.items()},
        )
        passos = {nome: um["trabalhos"] for nome, um in medir(github)["passos"].items()}
        esperado = {"agent:research": 2, "agent:explore": 1, "Agent — Spec do mapa": 1}
        self.assertEqual({f"{nome} / etapa / explore": total for nome, total in esperado.items()}, passos)

    def test_pulado_e_cancelado_sem_maquina_nao_contam(self):
        github = GitHub(
            execucoes=[execucao(1), execucao(2, conclusion="skipped")],
            trabalhos={
                1: [trabalho("a", conclusion="skipped"), trabalho("b", conclusion="cancelled", runner_id=0)],
                2: [trabalho("c")],
            },
        )
        medida = medir(github)
        self.assertEqual((medida["trabalhos"], medida["minutos"], medida["espera_p50_s"]), (0, 0, None))
        self.assertFalse([um for um in github.pedidos if "/runs/2/jobs" in um])

    def test_repeticao_so_conta_o_que_rodou_de_novo(self):
        tentativas = [
            trabalho("testes", "10:30:00", "10:31:00", run_attempt=2),
            trabalho("testes", run_attempt=1),
            trabalho("regras", run_attempt=1),
            trabalho("regras", run_attempt=2),
        ]
        github = GitHub(execucoes=[execucao(1)], trabalhos={1: tentativas})
        self.assertEqual(medir(github)["trabalhos"], 3)

    def test_copia_da_repeticao_nao_muda_a_espera(self):
        copia = trabalho("regras", run_attempt=2, created_at=hora("10:30:00"))
        github = GitHub(execucoes=[execucao(1)], trabalhos={1: [copia, trabalho("regras")]})
        self.assertEqual(medir(github)["espera_p50_s"], 10)

    def test_trabalho_que_comeca_na_hora_nao_espera(self):
        github = GitHub(execucoes=[execucao(1)], trabalhos={1: [trabalho("regras", "10:00:00")]})
        self.assertEqual(medir(github)["espera_p50_s"], 0)

    def test_passo_que_mais_gasta_vem_primeiro(self):
        dois = [trabalho("curto", fim="10:01:10"), trabalho("longo", fim="10:09:10")]
        saida = medicao.texto(medir(GitHub(execucoes=[execucao(1)], trabalhos={1: dois})))
        self.assertLess(saida.index("Freios / longo"), saida.index("Freios / curto"))

    def test_trabalho_rodando_e_avisado(self):
        rodando = trabalho("a", status="in_progress", conclusion=None, completed_at=None)
        medida = medir(GitHub(execucoes=[execucao(1)], trabalhos={1: [rodando]}))
        self.assertEqual((medida["trabalhos"], medida["minutos"], medida["sem_terminar"]), (1, 0, 1))
        self.assertIn("1 trabalhos ainda sem terminar", medicao.texto(medida))

    def test_le_todas_as_paginas(self):
        github = GitHub(
            execucoes=[execucao(numero) for numero in range(150)],
            trabalhos={numero: [trabalho("a")] for numero in range(150)},
        )
        self.assertEqual(medir(github)["trabalhos"], 150)

    def test_parte_o_periodo_quando_o_github_cortaria_a_lista(self):
        horas = [hora(f"{numero // 60:02}:{numero % 60:02}:00") for numero in range(1200)]
        github = GitHub(
            execucoes=[execucao(numero, created_at=quando) for numero, quando in enumerate(horas)],
            trabalhos={numero: [trabalho("a")] for numero in range(1200)},
        )
        self.assertEqual(medir(github)["trabalhos"], 1200)

    def test_falha_quando_nao_da_para_partir_mais(self):
        github = GitHub(execucoes=[execucao(numero) for numero in range(1000)])
        with self.assertRaisesRegex(Falha, "corta a lista"):
            medir(github)


class Entregas(unittest.TestCase):
    def test_pushes_sao_os_commits_que_dispararam_a_pr_ate_o_merge(self):
        por_ramo = {
            "pi/ramo-1": [
                execucao(1, head_sha="a"),
                execucao(2, head_sha="a"),
                execucao(3, head_sha="b"),
                execucao(4, head_sha="depois", created_at=hora("13:00:00")),
                execucao(5, head_sha="antes", created_at=hora("08:00:00")),
                execucao(6, head_sha="fork", head_repository={"full_name": "outro/alvo"}),
            ],
            "pi/ramo-2": [execucao(numero, head_sha=f"s{numero}") for numero in range(5)],
        }
        medida = medir(GitHub(prs=[pr(1), pr(2), pr(3)], por_ramo=por_ramo))
        self.assertEqual((medida["pushes_p50"], medida["pushes_p90"], medida["pushes_media"]), (2, 5, 3.5))
        self.assertEqual((medida["pushes_medidos"], medida["mescladas"]), (2, 3))

    def test_pushes_exigem_evento_da_pr_ramo_codificado_e_origem_conhecida(self):
        apagada = pr(1, head={"ref": "pi/um&dois", "sha": "abc", "repo": None})
        github = GitHub(por_ramo={"pi/um&dois": [execucao(1, head_repository=None)]})
        self.assertEqual(0, medicao.pushes_da_pr(github, REPO, apagada))
        self.assertIn("branch=pi%2Fum%26dois&event=pull_request&", github.pedidos[0])

    def test_tempo_do_ultimo_commit_ate_entrar(self):
        github = GitHub(prs=[pr(1), pr(2)])
        github.commits = {"c1": hora("11:50:00"), "c2": hora("10:00:00")}
        medida = medir(github)
        self.assertEqual((medida["ate_entrar_p50_min"], medida["ate_entrar_p90_min"]), (10, 120))

    def test_so_conta_o_que_entrou_no_periodo(self):
        fora = [pr(2, merged_at=None), pr(3, merged_at="2026-12-27T12:00:00Z"), pr(4, merged_at="2026-12-30T00:00:00Z")]
        github = GitHub(prs=[pr(1), *fora])
        self.assertEqual(medir(github)["mescladas"], 1)
        self.assertIn("base=main", github.pedidos[1])

    def test_as_bordas_do_periodo_entram(self):
        bordas = [pr(1, merged_at="2026-12-28T00:00:00Z"), pr(2, merged_at="2026-12-29T00:00:00Z")]
        self.assertEqual(medir(GitHub(prs=bordas))["mescladas"], 2)

    def test_periodo_vazio_falha(self):
        with self.assertRaisesRegex(Falha, "depois do começo"):
            medir(GitHub(), DIA[0], DIA[0])

    def test_para_de_paginar_quando_passa_do_comeco(self):
        antiga = "2026-01-01T00:00:00Z"
        velhas = [pr(numero, merged_at=antiga, updated_at=antiga) for numero in range(2, 250)]
        github = GitHub(prs=[pr(1), *velhas])
        self.assertEqual(medir(github)["mescladas"], 1)
        self.assertEqual(sum("/pulls?" in um for um in github.pedidos), 1)

    def test_divide_por_todas_as_mescladas_mesmo_quando_faltam_pushes(self):
        github = GitHub(
            prs=[pr(1), pr(2)],
            por_ramo={"pi/ramo-1": [execucao(2)]},
            execucoes=[execucao(1)],
            trabalhos={1: [trabalho("teste")]},
        )
        self.assertEqual(0.5, medir(github)["trabalhos_por_pr"])

    def test_sem_pr_mesclada_diz_sem_dado(self):
        saida = medicao.texto(medir(GitHub()))
        self.assertIn("Por PR mesclada: sem dado trabalhos", saida)
        self.assertNotIn("Atenção", saida)


class Comando(unittest.TestCase):
    def rodar(self, *args):
        github = GitHub(prs=[pr(1)], execucoes=[execucao(1)], trabalhos={1: [trabalho("regras")]})
        saida, erro = io.StringIO(), io.StringIO()
        with mock.patch.object(medicao, "rodar", lambda pedido: json.dumps(github(pedido[2]))):
            with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
                codigo = comando.main(["medir", "--repo", REPO, *args])
        return codigo, saida.getvalue(), erro.getvalue()

    def test_medir_imprime_o_resumo(self):
        codigo, saida, _ = self.rodar("--desde", DIA[0], "--ate", DIA[1])
        self.assertEqual(codigo, 0)
        self.assertIn("Por PR mesclada: 1 trabalhos, 2 min de máquina", saida)
        self.assertIn("  Freios / regras: 1 trabalhos, 2 min, espera p50 10 s, p90 10 s", saida)

    def test_sem_fim_entrega_instante_utc_ao_medidor(self):
        antes = comando.dt.datetime.now(comando.dt.timezone.utc)
        with mock.patch.object(medicao, "medir", return_value={}) as chamada:
            self.rodar("--desde", DIA[0], "--json")
        fim = chamada.call_args.args[2]
        self.assertIsNotNone(fim)
        self.assertLessEqual(antes, fim)
        self.assertLessEqual(fim, comando.dt.datetime.now(comando.dt.timezone.utc))

    def test_medir_em_json_e_sem_fim_vai_ate_agora(self):
        codigo, saida, _ = self.rodar("--desde", DIA[0], "--json")
        self.assertEqual((codigo, json.loads(saida)["desde"]), (0, "2026-12-28T00:00:00Z"))

    def test_periodo_ao_contrario_falha(self):
        codigo, _, erro = self.rodar("--desde", DIA[1], "--ate", DIA[0])
        self.assertEqual(codigo, 1)
        self.assertIn("depois do começo", erro)


if __name__ == "__main__":
    unittest.main()
