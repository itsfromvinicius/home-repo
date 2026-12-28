import contextlib
import io
import json
import os
import tempfile
import unittest

from scripts.fabrica import ciclo, ciclo_entrada, ciclo_texto
from scripts.freios.instalar import Falha

A, B, C = "a" * 40, "b" * 40, "c" * 40


def quando(hora):
    return f"2026-12-01T{hora:02d}:00:00Z"


def ev(tipo, hora, **campos):
    return {"tipo": tipo, "quando": quando(hora), **campos}


def etapa(nome, horas, execucao, resultado="sucesso", **campos):
    inicio, fim = horas
    return ev(
        "etapa", fim, nome=nome, inicio=quando(inicio), execucao=execucao, tentativa=1, resultado=resultado, **campos
    )


def entrada(eventos, **mudancas):
    base = {"observado_ate": quando(23), "prazo_sem_avanco_horas": 72, "eventos": eventos}
    return {**base, **mudancas}


def medir(eventos, **mudancas):
    return ciclo.medir(ciclo_entrada.validar(entrada(eventos, **mudancas)))


def entregue(*extras):
    return [
        ev("issue_aberta", 1, issue=1),
        ev("criterio", 1, issue=1, versao="v1"),
        ev("pr_aberta", 2, pr=10, sha=A, issues=[1]),
        ev("entrega_integral", 2, issue=1, pr=10),
        ev("pr_mesclada", 5, pr=10, sha=A),
        *extras,
    ]


def prova(hora=6, sha=A, versao="v1", resultado="passou"):
    return ev("prova", hora, issue=1, sha=sha, versao=versao, resultado=resultado)


def estados(medida):
    return {um["issue"]: (um["estado"], um["motivo"]) for um in medida["intencao"]}


class Vinculos(unittest.TestCase):
    def test_varias_prs_fecham_so_na_ultima_declarada(self):
        eventos = [
            ev("issue_aberta", 1, issue=1),
            ev("pr_aberta", 2, pr=10, sha=A, issues=[1]),
            ev("pr_mesclada", 4, pr=10, sha=A),
            ev("pr_aberta", 5, pr=11, sha=B, issues=[1]),
        ]
        sem_declaracao = medir(eventos)
        self.assertEqual(sem_declaracao["tempos"]["issue→merge"]["censurados"], 1)
        self.assertEqual(sem_declaracao["tempos"]["issue→merge"]["medidos"], 0)
        self.assertEqual(estados(sem_declaracao)[1], ("não entregue", None))
        completo = medir(eventos + [ev("entrega_integral", 6, issue=1, pr=11), ev("pr_mesclada", 9, pr=11, sha=B)])
        self.assertEqual(completo["tempos"]["issue→merge"]["p50_min"], 480)
        self.assertEqual(completo["tempos"]["issue→PR"]["p50_min"], 60)
        self.assertEqual(completo["tempos"]["PR→merge"]["medidos"], 2)

    def test_lote_liga_todas_as_issues_e_conta_a_pr_uma_vez(self):
        medida = medir(
            [
                ev("issue_aberta", 1, issue=1),
                ev("issue_aberta", 1, issue=2),
                ev("pr_aberta", 2, pr=10, sha=A, issues=[1, 2]),
                etapa("implement", (1, 2), 7, pr=10, issues=[1, 2]),
                ev("entrega_integral", 3, issue=1, pr=10),
                ev("entrega_integral", 3, issue=2, pr=10),
                ev("pr_mesclada", 4, pr=10, sha=A),
            ]
        )
        self.assertEqual(medida["tempos"]["PR→merge"]["medidos"], 1)
        self.assertEqual(medida["tempos"]["issue→merge"]["medidos"], 2)
        self.assertEqual(medida["etapas"]["implement"]["medidos"], 1)

    def test_vinculo_ausente_vira_lacuna_e_nao_e_adivinhado(self):
        medida = medir(
            [
                ev("issue_aberta", 1, issue=1),
                ev("pr_aberta", 2, pr=10, sha=A),
                etapa("implement", (1, 2), 7, issues=[1]),
            ]
        )
        nomes = {um["lacuna"]: um["casos"] for um in medida["lacunas"]}
        self.assertEqual(nomes["PR sem vínculo com issue"], 1)
        self.assertEqual(nomes["etapa sem PR"], 1)
        self.assertEqual(medida["tempos"]["issue→PR"]["censurados"], 1)

    def test_lacunas_vem_da_maior_para_a_menor(self):
        casos = [um["casos"] for um in medir([ev("pr_aberta", 2, pr=n, sha=A) for n in (1, 2, 3)])["lacunas"]]
        self.assertEqual(casos, sorted(casos, reverse=True))
        self.assertGreater(len(casos), 1)


class EtapasEDevolucao(unittest.TestCase):
    def test_duracoes_e_esperas_por_pr(self):
        medida = medir(
            [
                etapa("implement", (1, 2), 1, pr=10, sha=A),
                etapa("review", (4, 5), 2, "mudancas", pr=10, sha=A),
                etapa("fix", (8, 10), 3, pr=10, sha=A),
            ]
        )
        self.assertEqual(medida["etapas"]["fix"]["p50_min"], 120)
        self.assertEqual(medida["esperas"]["implement→review"]["p50_min"], 120)
        self.assertEqual(medida["esperas"]["review→fix"]["p50_min"], 180)

    def test_segundo_commit_sozinho_nao_e_devolucao(self):
        medida = medir(entregue(ev("commit", 3, pr=10, sha=B)))
        self.assertEqual(medida["devolucao"]["devolucoes"], 0)
        self.assertEqual(medida["devolucao"]["taxa"], 0)

    def test_pedido_ou_falha_seguidos_de_commit_novo_sao_uma_devolucao(self):
        medida = medir(
            entregue(
                ev("mudancas_pedidas", 3, pr=10, sha=A),
                etapa("review", (2, 3), 2, "falha", pr=10, sha=A),
                ev("commit", 4, pr=10, sha=B),
            )
        )
        self.assertEqual(medida["devolucao"]["devolucoes"], 1)
        self.assertEqual(medida["devolucao"]["devolvidas"], 1)
        self.assertEqual(medida["devolucao"]["taxa"], 1)

    def test_retry_no_mesmo_sha_nao_e_devolucao_nem_conta_duas_vezes(self):
        falha = etapa("review", (2, 3), 2, "falha", pr=10, sha=A)
        retry = {**etapa("review", (3, 4), 2, pr=10, sha=A), "tentativa": 2}
        medida = medir(entregue(falha, falha, retry))
        self.assertEqual(medida["devolucao"]["devolucoes"], 0)
        self.assertEqual(medida["etapas"]["review"]["medidos"], 2)
        self.assertEqual(medida["universo"]["repetidos"], 1)

    def test_pr_aberta_e_censurada_fora_da_taxa(self):
        medida = medir(
            [
                ev("pr_aberta", 1, pr=10, sha=A),
                ev("mudancas_pedidas", 2, pr=10, sha=A),
                ev("commit", 3, pr=10, sha=B),
            ]
        )
        self.assertIsNone(medida["devolucao"]["taxa"])
        self.assertEqual(medida["devolucao"]["abertas_censuradas"], 1)
        self.assertEqual(medida["devolucao"]["abertas_ja_devolvidas"], 1)


class SituacaoAberta(unittest.TestCase):
    def test_sem_avanco_usa_o_prazo_da_entrada_e_falha_nao_e_avanco(self):
        eventos = [
            ev("issue_aberta", 1, issue=1),
            ev("pr_aberta", 1, pr=10, sha=A, issues=[1]),
            etapa("fix", (20, 21), 3, "falha", pr=10, sha=A),
        ]
        medida = medir(eventos, prazo_sem_avanco_horas=21)
        self.assertEqual(medida["sem_avanco"], {"prazo_h": 21, "issues": [1], "prs": [10]})
        self.assertEqual(medir(eventos, prazo_sem_avanco_horas=22)["sem_avanco"]["prs"], [])

    def test_fonte_ausente_e_sem_dado_e_nao_zero(self):
        sem = medir(entregue())
        self.assertEqual(sem["voltas"]["reversao"], {"vistas": 0, "completa": False})
        com = medir(entregue(), fontes_completas=["reabertura", "reversao"])
        self.assertTrue(com["voltas"]["reversao"]["completa"])
        self.assertNotIn("reversao sem fonte completa", [um["lacuna"] for um in com["lacunas"]])

    def test_reabertura_volta_a_censurar_e_reversao_volta_a_pendente(self):
        reaberta = medir(entregue(prova(), ev("issue_reaberta", 7, issue=1)))
        self.assertEqual(reaberta["voltas"]["reabertura"]["vistas"], 1)
        self.assertEqual(reaberta["tempos"]["issue→merge"]["censurados"], 1)
        revertida = medir(entregue(prova(), ev("reversao", 7, pr=10)))
        self.assertEqual(revertida["voltas"]["reversao"]["vistas"], 1)
        self.assertEqual(estados(revertida)[1], ("pendente pós-entrada", "entrega revertida"))

    def test_so_falhas_contam_da_primeira_mencao_e_aparecem_no_texto(self):
        falhas = [etapa("implement", (hora, hora), hora, "falha", issues=[7]) for hora in (1, 22)]
        medida = medir(falhas, prazo_sem_avanco_horas=5)
        self.assertEqual(medida["sem_avanco"]["issues"], [7])
        self.assertIn("issues #7; PRs nenhuma", ciclo_texto.texto(medida))

    def test_reverter_pr_anterior_da_entrega_tambem_invalida(self):
        anterior = [ev("pr_aberta", 2, pr=9, sha=B, issues=[1]), ev("pr_mesclada", 3, pr=9, sha=B)]
        antes = medir(entregue(*anterior, ev("reversao", 4, pr=9), prova()))
        self.assertEqual(estados(antes)[1], ("verificada", None))
        depois = medir(entregue(*anterior, prova(), ev("reversao", 7, pr=9)))
        self.assertEqual(estados(depois)[1], ("pendente pós-entrada", "entrega revertida"))


class Intencao(unittest.TestCase):
    def estado(self, *extras):
        return estados(medir(entregue(*extras)))[1]

    def test_merge_sozinho_fica_pendente_e_prova_da_versao_verifica(self):
        self.assertEqual(self.estado(), ("pendente pós-entrada", "sem prova"))
        self.assertEqual(self.estado(prova()), ("verificada", None))
        self.assertEqual(self.estado(prova(resultado="falhou")), ("reprovada", None))

    def test_prova_antiga_nao_vale(self):
        self.assertEqual(self.estado(prova(sha=C)), ("pendente pós-entrada", "prova de outro SHA"))

    def test_requisito_alterado_invalida_a_prova(self):
        mudou = ev("criterio", 7, issue=1, versao="v2")
        self.assertEqual(self.estado(prova(), mudou), ("pendente pós-entrada", "requisito alterado"))
        self.assertEqual(self.estado(prova(), mudou, prova(8, versao="v2")), ("verificada", None))

    def test_criterio_escrito_depois_da_pr_nao_e_inicial(self):
        eventos = [um for um in entregue(prova()) if um["tipo"] != "criterio"]
        medida = medir(eventos + [ev("criterio", 3, issue=1, versao="v1")])
        self.assertEqual(estados(medida)[1], ("pendente pós-entrada", "sem critério inicial"))


class Entrada(unittest.TestCase):
    def test_campo_fora_da_lista_e_recusado_sem_repetir_o_valor(self):
        with self.assertRaises(Falha) as erro:
            medir([ev("issue_aberta", 1, issue=1, autor="fulano")])
        self.assertNotIn("fulano", str(erro.exception))

    def test_valores_invalidos_sao_recusados(self):
        for ruim in (
            ev("outro", 1),
            ev("commit", 1, pr=10),
            ev("commit", 1, pr=True, sha=A),
            ev("commit", 1, pr=10, sha="abc1234"),
            etapa("review", (3, 2), 1),
        ):
            with self.subTest(ruim=ruim), self.assertRaises(Falha):
                medir([ruim])

    def test_evento_depois_do_corte_fica_de_fora(self):
        medida = medir(entregue(prova()), observado_ate=quando(4))
        self.assertEqual(medida["universo"]["depois_do_corte"], 2)
        self.assertEqual(medida["tempos"]["PR→merge"]["censurados"], 1)


class Contagens(unittest.TestCase):
    def test_lacunas_contam_so_o_que_falta(self):
        medida = medir(
            [
                *entregue(),
                ev("pr_aberta", 2, pr=20, sha=A, issues=[2]),
                ev("pr_mesclada", 3, pr=20, sha=A),
                ev("commit", 3, pr=30, sha=A),
                ev("etapa", 4, nome="review", execucao=8, tentativa=1, resultado="falha", pr=30),
                ev("mudancas_pedidas", 4, pr=10, sha=A),
                ev("mudancas_pedidas", 5, pr=10, sha=A),
                ev("issue_aberta", 1, issue=3),
            ]
        )
        nomes = {um["lacuna"]: um["casos"] for um in medida["lacunas"]}
        esperado = {
            "PR mesclada sem entrega integral declarada": 1,
            "issue sem abertura": 1,
            "PR sem abertura": 1,
            "etapa sem início": 1,
            "falha ou pedido sem SHA": 1,
        }
        self.assertEqual({nome: nomes.get(nome) for nome in esperado}, esperado)
        self.assertEqual(medida["etapas"]["review"]["falhas"], 1)

    def test_sem_abertura_e_sem_dado_e_nao_zero(self):
        medida = medir(
            [
                ev("pr_aberta", 2, pr=10, sha=A, issues=[1]),
                ev("entrega_integral", 2, issue=1, pr=10),
                ev("pr_mesclada", 3, pr=10, sha=A),
            ]
        )
        self.assertEqual(medida["tempos"]["issue→PR"]["sem_dado"], 1)
        self.assertEqual(medida["tempos"]["issue→merge"]["sem_dado"], 1)

    def test_reaberturas_somam_issues_e_prs_reabertas(self):
        medida = medir(
            entregue(
                ev("pr_aberta", 2, pr=11, sha=B),
                ev("pr_fechada", 3, pr=11),
                ev("pr_reaberta", 4, pr=11),
                ev("issue_reaberta", 6, issue=1),
                ev("issue_aberta", 1, issue=2),
                ev("issue_aberta", 1, issue=3),
            )
        )
        self.assertEqual(medida["voltas"]["reabertura"]["vistas"], 2)

    def test_fechar_depois_do_merge_nao_desfaz_o_merge(self):
        medida = medir(entregue(ev("pr_fechada", 6, pr=10)))
        self.assertEqual(medida["tempos"]["PR→merge"]["medidos"], 1)

    def test_sem_avanco_ignora_encerradas_entregues_e_recentes(self):
        medida = medir(
            entregue(
                ev("issue_aberta", 1, issue=2),
                ev("issue_fechada", 2, issue=2),
                ev("issue_aberta", 22, issue=3),
                ev("issue_aberta", 1, issue=4),
                etapa("implement", (21, 22), 9, "falha", issues=[4]),
            ),
            prazo_sem_avanco_horas=5,
        )
        self.assertEqual(medida["sem_avanco"]["issues"], [4])


class Bordas(unittest.TestCase):
    def test_no_mesmo_instante(self):
        eventos = entregue(prova())
        self.assertEqual(estados(medir(eventos + [ev("reversao", 5, pr=10)]))[1][1], "entrega revertida")
        self.assertEqual(estados(medir(eventos + [ev("issue_reaberta", 5, issue=1)]))[1][0], "não entregue")
        juntos = [{**um, "quando": quando(2)} if um["tipo"] == "criterio" else um for um in eventos]
        self.assertEqual(estados(medir(juntos))[1][0], "verificada")
        na_hora = [{**um, "quando": quando(2)} if um["tipo"] == "issue_aberta" else um for um in eventos]
        self.assertEqual(medir(na_hora)["tempos"]["issue→PR"]["p50_min"], 0)
        self.assertEqual(medir(eventos, observado_ate=quando(6))["universo"]["depois_do_corte"], 0)

    def test_espera_zero_e_etapa_instantanea_valem(self):
        medida = medir([etapa("implement", (1, 1), 1, pr=10), etapa("review", (1, 2), 2, pr=10)])
        self.assertEqual(medida["esperas"]["implement→review"]["p50_min"], 0)

    def test_correcao_pede_commit_posterior_e_diferente(self):
        base = [ev("pr_aberta", 1, pr=10, sha=A), ev("mudancas_pedidas", 3, pr=10, sha=A)]
        for commit in (ev("commit", 3, pr=10, sha=B), ev("commit", 4, pr=10, sha=A)):
            with self.subTest(commit=commit):
                self.assertEqual(medir(base + [commit])["devolucao"]["devolucoes"], 0)

    def test_tipos_errados_sao_recusados(self):
        for eventos, mudancas in (
            ([ev("commit", 1, pr=0, sha=A)], {}),
            ([ev("pr_aberta", 1, pr=1, sha=A, issues=5)], {}),
            ([], {"fontes_completas": "reversao"}),
            ([], {"fontes_completas": ["outra"]}),
            ([], {"extra": 1}),
        ):
            with self.subTest(eventos=eventos, mudancas=mudancas), self.assertRaises(Falha):
                medir(eventos, **mudancas)


class Texto(unittest.TestCase):
    def texto(self, eventos, **mudancas):
        return ciclo_texto.texto(medir(eventos, **mudancas))

    def test_numeros_ausencias_e_motivos(self):
        saida = self.texto(entregue(), fontes_completas=["reabertura"])
        for trecho in ("Devolução: 0%", "Reabertura: 0\n", "Reversão: sem dado", "  sem dado\n", "(sem prova)"):
            self.assertIn(trecho, saida)
        saida = self.texto(entregue(prova(), ev("reversao", 7, pr=10)))
        self.assertIn("Reversão: pelo menos 1 (fonte incompleta)", saida)
        vazio = self.texto([], fontes_completas=["reabertura", "reversao"])
        for trecho in ("Devolução: sem dado", "issues nenhuma", "  nenhuma", "fix: p50 sem dado, p90 sem dado ("):
            self.assertIn(trecho, vazio)
        verificada = self.texto(entregue(prova()))
        self.assertIn("#1: verificada\n", verificada)
        self.assertNotIn("  nenhuma", verificada)


class Comando(unittest.TestCase):
    def rodar(self, conteudo, *extras):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "eventos.json")
            with open(caminho, "w", encoding="utf-8") as arquivo:
                arquivo.write(conteudo)
            saida, erro = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
                codigo = ciclo.main(["--entrada", caminho, *extras])
            self.assertEqual(os.listdir(pasta), ["eventos.json"])
        return codigo, saida.getvalue(), erro.getvalue()

    def test_texto_e_json_mostram_prazo_universo_e_sem_dado(self):
        conteudo = json.dumps(entrada(entregue()))
        codigo, texto, _ = self.rodar(conteudo)
        self.assertEqual(codigo, 0)
        for trecho in ("há mais de 72 h", "Universo: 1 issues, 1 PRs", "Reversão: sem dado", "#1: pendente"):
            self.assertIn(trecho, texto)
        self.assertEqual(json.loads(self.rodar(conteudo, "--json")[1])["universo"]["prs"], 1)

    def test_arquivo_quebrado_sai_com_erro(self):
        codigo, saida, erro = self.rodar("{")
        self.assertEqual((codigo, saida), (1, ""))
        self.assertIn("não li a entrada", erro)


if __name__ == "__main__":
    unittest.main()
