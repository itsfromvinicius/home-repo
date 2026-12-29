import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from scripts.fabrica import reconciliacao

REPO = "dono/repo"
ANTES = "2026-01-01T10:00:00Z"
MERGE = "2026-01-02T10:00:00Z"
DEPOIS = "2026-01-03T10:00:00Z"
MAIS_TARDE = "2026-01-04T10:00:00Z"
SHA = "a" * 40
OUTRO_SHA = "b" * 40


def refs(numero, palavra="Refs"):
    return f"{palavra} https://github.com/{REPO}/issues/{numero}"


def issue(numero, **campos):
    return {"numero": numero, "estado": "open", **campos}


def pr(numero, corpo="", **campos):
    return {"numero": numero, "estado": "closed", "ramo": f"ramo-{numero}", "corpo": corpo, **campos}


def merge(numero, em=MERGE, head=SHA):
    return {"pr": numero, "head": head, "em": em}


class AdapterFalso:
    def __init__(self, issues=(), prs=(), merges=()):
        self.dados = {"repositorio": REPO, "issues": list(issues), "prs": list(prs), "merges": list(merges)}

    def ler(self):
        return self.dados


def rodar(issues=(), prs=(), merges=()):
    return reconciliacao.reconciliar(AdapterFalso(issues, prs, merges))


def uma(issues, prs=(), merges=()):
    (item,) = rodar(issues, prs, merges)["issues"]
    return item


def motivos(item):
    return "\n".join(item["motivos"])


class TestEntrega(unittest.TestCase):
    def test_1005_e_1006_sem_declaracao_pedem_conferencia_e_912_e_parcial(self):
        saida = rodar(
            [issue(897, partes_abertas=[898]), issue(996), issue(997)],
            [pr(912, refs(897)), pr(1005, refs(996)), pr(1006, refs(997))],
            [merge(912), merge(1005), merge(1006)],
        )
        estados = {item["numero"]: item["estado"] for item in saida["issues"]}
        self.assertEqual(
            estados, {897: "entrega parcial", 996: "possível conclusão pendente", 997: "possível conclusão pendente"}
        )
        self.assertIn("#898", motivos(saida["issues"][0]))
        self.assertEqual(saida["issues"][1]["proximo_passo"], "conferir se está pronto")
        self.assertIn("sem declaração de completude", motivos(saida["issues"][1]))
        self.assertNotIn("sem merge", motivos(saida["issues"][1]))

    def test_declaracao_completa_no_head_integrado_ainda_pede_conferencia(self):
        entrega = {"sha": SHA.upper(), "completa": True}
        item = uma([issue(1)], [pr(10, refs(1, "Closes"), entrega=entrega)], [merge(10)])
        self.assertEqual(
            (item["estado"], item["proximo_passo"]), ("possível conclusão pendente", "conferir se está pronto")
        )
        self.assertIn("declarada completa", motivos(item))

    def test_marca_explicita_de_parcial(self):
        item = uma([issue(1)], [pr(10, refs(1), entrega={"sha": SHA, "completa": False})], [merge(10)])
        self.assertEqual(item["estado"], "entrega parcial")

    def test_multiplas_prs_viram_um_estado_e_a_ultima_declaracao_vale(self):
        prs = [
            pr(11, refs(1), entrega={"sha": SHA, "completa": True}),
            pr(10, refs(1), entrega={"sha": SHA, "completa": False}),
        ]
        item = uma([issue(1)], prs, [merge(10, MERGE), merge(11, DEPOIS)])
        self.assertEqual((item["estado"], item["prs"]), ("possível conclusão pendente", [10, 11]))
        item = uma([issue(1)], prs, [merge(10, DEPOIS), merge(11, MERGE)])
        self.assertEqual(item["estado"], "entrega parcial")

    def test_pr_ainda_aberta_e_parte_aberta(self):
        item = uma([issue(1)], [pr(10, refs(1)), pr(11, refs(1), estado="open")], [merge(10)])
        self.assertEqual(item["estado"], "entrega parcial")
        self.assertIn("#11 ainda aberta", motivos(item))

    def test_sha_declarado_diferente_do_head_integrado(self):
        entrega = {"sha": OUTRO_SHA, "completa": True}
        item = uma([issue(1)], [pr(10, refs(1), entrega=entrega)], [merge(10)])
        self.assertEqual(item["estado"], "divergência de versão")
        self.assertIn(OUTRO_SHA, motivos(item))
        self.assertIn(SHA, motivos(item))

    def test_fechamento_sem_merge_nao_e_entrega(self):
        item = uma([issue(1)], [pr(10, refs(1, "Closes"))])
        self.assertEqual(item["estado"], "pendência aberta")
        self.assertIn("#10 fechada sem merge", motivos(item))
        self.assertNotIn("ainda aberta", motivos(item))

    def test_issue_ja_encerrada(self):
        item = uma([issue(1, estado="closed")], [pr(10, refs(1))], [merge(10)])
        self.assertEqual((item["estado"], item["proximo_passo"]), ("já encerrada", "nada a fazer"))

    def test_issue_sem_pr(self):
        item = uma([issue(1, partes_abertas=[2])])
        self.assertEqual(item["estado"], "sem vínculo")
        self.assertIn("#2", motivos(item))


class TestDepoisDoMerge(unittest.TestCase):
    def test_reabertura_depois_do_merge_impede_conclusao(self):
        item = uma([issue(1, reaberta_em=DEPOIS)], [pr(10, refs(1))], [merge(10)])
        self.assertEqual(item["estado"], "pendência aberta")
        self.assertIn("reaberta", motivos(item))

    def test_reabertura_anterior_ao_ultimo_merge_so_e_destacada(self):
        item = uma([issue(1, reaberta_em=ANTES)], [pr(10, refs(1))], [merge(10)])
        self.assertEqual(item["estado"], "possível conclusão pendente")
        self.assertIn("reaberta", motivos(item))

    def test_nota_nova_impede_conclusao_e_nota_antiga_nao(self):
        item = uma([issue(1, notas=[{"em": DEPOIS}])], [pr(10, refs(1))], [merge(10)])
        self.assertEqual(item["estado"], "pendência aberta")
        self.assertIn("nota nova", motivos(item))
        item = uma([issue(1, notas=[{"em": ANTES}])], [pr(10, refs(1))], [merge(10)])
        self.assertEqual(item["estado"], "possível conclusão pendente")
        self.assertNotIn("nota nova", motivos(item))

    def test_encerrada_com_entrega_revertida_pede_para_conferir_a_reabertura(self):
        prs = [pr(10, refs(1)), pr(20, reverte=10)]
        item = uma([issue(1, estado="closed")], prs, [merge(10), merge(20, DEPOIS)])
        self.assertEqual(item["estado"], "já encerrada")
        self.assertEqual(item["proximo_passo"], "conferir se a issue precisa ser reaberta")

    def test_reversao_anula_a_entrega_e_a_pr_sem_issue_diz_o_que_reverte(self):
        prs = [pr(10, refs(1)), pr(20, reverte=10)]
        saida = rodar([issue(1)], prs, [merge(10), merge(20, DEPOIS)])
        self.assertEqual(saida["issues"][0]["estado"], "pendência aberta")
        self.assertIn("#10 revertida pela #20", motivos(saida["issues"][0]))
        self.assertNotIn("integrada:", motivos(saida["issues"][0]))
        self.assertIn("reverte a PR #10", motivos(saida["sem_vinculo"][0]))

    def test_uma_reversao_entre_varias_entregas_impede_conclusao(self):
        prs = [pr(10, refs(1)), pr(11, refs(1)), pr(20, reverte=10)]
        item = uma([issue(1)], prs, [merge(10), merge(11), merge(20, DEPOIS)])
        self.assertEqual(item["estado"], "pendência aberta")

    def test_reversao_da_reversao_devolve_a_entrega(self):
        prs = [pr(10, refs(1)), pr(20, reverte=10), pr(30, reverte=20)]
        item = uma([issue(1)], prs, [merge(30, MAIS_TARDE), merge(10), merge(20, DEPOIS)])
        self.assertEqual(item["estado"], "possível conclusão pendente")

    def test_pr_de_reversao_com_vinculo_nao_e_entrega(self):
        prs = [pr(10, refs(1)), pr(20, refs(1), reverte=10)]
        item = uma([issue(1)], prs, [merge(10), merge(20, DEPOIS)])
        self.assertNotIn("integrada:", motivos(item))

    def test_reabertura_e_nota_no_instante_do_merge_nao_impedem(self):
        item = uma([issue(1, reaberta_em=MERGE, notas=[{"em": MERGE}])], [pr(10, refs(1))], [merge(10)])
        self.assertEqual(item["estado"], "possível conclusão pendente")

    def test_reversao_sem_merge_nao_anula(self):
        item = uma([issue(1)], [pr(10, refs(1)), pr(20, reverte=10)], [merge(10)])
        self.assertEqual(item["estado"], "possível conclusão pendente")


class TestVinculo(unittest.TestCase):
    def test_959_vinculo_perdido_provado_pelo_historico(self):
        saida = rodar([issue(1)], [pr(959, "texto novo", corpos_anteriores=[refs(1)])], [merge(959)])
        item = saida["issues"][0]
        self.assertEqual((item["estado"], item["prs"]), ("vínculo removido", [959]))
        self.assertIn("#959", motivos(item))
        self.assertEqual(saida["sem_vinculo"][0]["numero"], 959)
        self.assertNotIn("nenhuma PR declara", motivos(item))

    def test_vinculo_removido_impede_conclusao_de_outra_entrega(self):
        prs = [pr(10, refs(1)), pr(11, corpos_anteriores=[refs(1)])]
        item = uma([issue(1)], prs, [merge(10), merge(11)])
        self.assertEqual(item["estado"], "vínculo removido")

    def test_vinculo_que_continua_no_corpo_nao_foi_removido(self):
        item = uma([issue(1)], [pr(10, refs(1), corpos_anteriores=[refs(1)])], [merge(10)])
        self.assertEqual(item["estado"], "possível conclusão pendente")

    def test_uma_pr_sem_historico_ja_impede_afirmar(self):
        item = uma([issue(1)], [pr(10, corpos_anteriores=[]), pr(11)])
        self.assertIn("não dá para saber", motivos(item))

    def test_sem_historico_nao_alega_remocao(self):
        saida = rodar([issue(1)], [pr(959, "texto")], [merge(959)])
        self.assertEqual(saida["issues"][0]["estado"], "sem vínculo")
        self.assertIn("não dá para saber", motivos(saida["sem_vinculo"][0]))
        self.assertIn("não dá para saber", motivos(saida["issues"][0]))

    def test_pr_sem_issue_leva_o_ramo_so_como_pista(self):
        saida = rodar([issue(7)], [pr(10, "Sem issue", ramo="agent/issue-7-123", corpos_anteriores=[])], [merge(10)])
        self.assertEqual(saida["issues"][0]["estado"], "sem vínculo")
        (solta,) = saida["sem_vinculo"]
        self.assertEqual((solta["numero"], solta["pista"]), (10, 7))
        self.assertNotIn("não dá para saber", motivos(solta))

    def test_so_vale_o_vinculo_do_contrato_do_registro(self):
        corpo = "\n".join(
            [
                f"> {refs(1)}",
                f"`{refs(1)}`",
                f"<!-- {refs(1)} -->",
                "```",
                refs(1),
                "```",
                "Closes #1",
                "Refs https://github.com/outro/repo/issues/1",
                f"ver https://github.com/{REPO}/issues/1",
                refs(2),
            ]
        )
        saida = rodar([issue(1), issue(2)], [pr(10, corpo)], [merge(10)])
        self.assertEqual([item["prs"] for item in saida["issues"]], [[], [10]])

    def test_linha_de_vinculo_invalida_diz_o_motivo_do_registro(self):
        (solta,) = rodar(prs=[pr(10, "Closes #1")])["sem_vinculo"]
        self.assertIn("não tem a URL completa", motivos(solta))


class TestEntrada(unittest.TestCase):
    def test_saida_nao_depende_da_ordem_da_entrada(self):
        issues = [issue(2), issue(1)]
        prs = [pr(11, refs(1)), pr(10, refs(1)), pr(13), pr(12)]
        merges = [merge(11), merge(10)]
        self.assertEqual(rodar(issues, prs, merges), rodar(issues[::-1], prs[::-1], merges[::-1]))

    def test_comando_le_o_arquivo_mostra_motivo_e_passo_sem_escrever(self):
        dados = AdapterFalso([issue(1)], [pr(10, refs(1)), pr(11, ramo="agent/issue-1-5")], [merge(10)]).dados
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "dados.json"
            caminho.write_text(json.dumps(dados), encoding="utf-8")
            antes = caminho.read_bytes()
            with redirect_stdout(StringIO()) as saida:
                self.assertEqual(reconciliacao.main([str(caminho)]), 0)
            self.assertEqual((list(Path(pasta).iterdir()), caminho.read_bytes()), ([caminho], antes))
        texto = saida.getvalue()
        for trecho in ("#1: possível conclusão pendente", "PRs: #10", "motivo:", "próximo passo: conferir", "#11"):
            self.assertIn(trecho, texto)
        self.assertIn("pista: issue #1 pelo nome do ramo", texto)

    def test_comando_sem_arquivo_mostra_o_uso(self):
        with redirect_stdout(StringIO()) as saida:
            self.assertEqual(reconciliacao.main(["um.json", "outro.json"]), 2)
        self.assertIn("uso:", saida.getvalue())


if __name__ == "__main__":
    unittest.main()
