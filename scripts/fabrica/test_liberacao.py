import unittest
from unittest import mock

from scripts.fabrica import divisao, fila
from scripts.fabrica.test_divisao import DONO, PLANO, GitHub

CASA = "https://api.github.com/repos/dono/repo"
MESCLA = "2027-01-01T13:03:00Z"
CAMPO = "Entrega: falta só a prova"
MARCA = "<!-- fabrica:espera-prova "
TRES = [
    PLANO[0],
    dict(PLANO[1], depende=[1]),
    dict(titulo="Aviso", entrega="Sou avisado.", criterios=["O aviso chega."], historias=[2], depende=[2]),
    dict(titulo="Busca", entrega="Acho a resposta.", criterios=["A busca acha."], historias=[2], depende=[2]),
]


def entregar(gh, numero, linha=CAMPO, pr=9, **mudancas):
    url = f"https://api.github.com/repos/{gh.repositorio}/pulls/{pr}"
    citada = {"event": "cross-referenced", "source": {"issue": {"number": pr, "pull_request": {"url": url}}}}
    gh.recursos.setdefault(f"issues/{numero}/timeline", []).append(citada)
    casa = {"full_name": gh.repositorio}
    execucao = "Built unattended by [this run](https://github.com/dono/repo/actions/runs/99)."
    gh.recursos[f"pulls/{pr}"] = {
        "number": pr,
        "merged_at": MESCLA,
        "head": {"repo": casa, "ref": f"agent/issue-{numero}-99"},
        "base": {"repo": casa, "ref": "main"},
        "body": f"Refs #{numero}\n\n## Summary\n\n{linha}\n\n{execucao}",
    } | mudancas


class Cadeia(unittest.TestCase):
    def setUp(self):
        self.gh = GitHub()
        for numero in (5, 6):
            self.gh.recursos[f"issues/{numero}/dependencies/blocked_by"] = []
        self.gh.confirmar()
        self.gh.dividir(TRES)
        self.tarefas = [self.gh.recursos[f"issues/{n}"] for n in (3, 4, 5, 6)]
        for item in self.tarefas:
            item["repository_url"] = CASA
            self.gh.recursos[f"issues/{item['number']}/timeline"] = []
            self.gh.recursos[f"issues/{item['number']}/comments"] = []
        for numero, pais in ((3, []), (4, [3]), (5, [4]), (6, [4])):
            deps = [self.gh.recursos[f"issues/{n}"] for n in pais]
            self.gh.recursos[f"issues/{numero}/dependencies/blocked_by"] = deps

    def livres(self):
        pedidos = [fila.Pedido(i["number"], "", frozenset(), i["body"]) for i in self.tarefas[1:]]
        with mock.patch.object(fila.achado, "na_fila", return_value=(fila.achado.PRONTO, None)):
            return fila.livres(self.gh, pedidos, 5, self.gh)

    def avisos(self, numero=4):
        comentarios = self.gh.todas(f"issues/{numero}/comments")
        return [c["body"] for c in comentarios if c["body"].startswith(MARCA)]

    def test_so_a_prova_faltando_libera_a_seguinte_e_so_ela(self):
        entregar(self.gh, 3)
        self.assertEqual({4}, self.livres())
        self.assertEqual("open", self.tarefas[0]["state"])
        self.assertEqual([], self.avisos())

    def test_o_que_nao_libera_continua_esperando(self):
        de_fora = "Feita à mão."
        casos = {
            "falta parte": dict(linha="Entrega: parcial"),
            "campo ausente": dict(linha=""),
            "dois valores": dict(linha=f"{CAMPO}\n\nEntrega: parcial"),
            "em comentário": dict(linha=f"<!--\n{CAMPO}\n-->"),
            "fechada sem entrar": dict(merged_at=None),
            "fora da Fábrica": dict(body=f"{CAMPO}\n\n{de_fora}"),
        }
        for nome, caso in casos.items():
            with self.subTest(nome):
                self.setUp()
                entregar(self.gh, 3, **caso)
                self.assertEqual(set(), self.livres())

    def test_o_motivo_aparece_uma_vez_na_issue_que_espera(self):
        entregar(self.gh, 3, "Entrega: parcial")
        self.livres()
        self.livres()
        [aviso] = self.avisos()
        self.assertIn("#3", aviso)
        self.assertIn("#9", aviso)
        self.assertIn(f"`{CAMPO}`", aviso)
        self.assertEqual([], self.avisos(5))

    def test_motivo_que_muda_na_mesma_pr_aparece_de_novo_uma_vez(self):
        entregar(self.gh, 3, "Entrega: parcial")
        self.livres()
        self.gh.recursos["issues/3/timeline"].append({"event": "reopened", "created_at": "2027-01-01T15:00:00Z"})
        self.livres()
        self.livres()
        self.assertEqual(["não declara" in aviso for aviso in self.avisos()], [True, False])
        self.assertIn("reaberta", self.avisos()[-1])

    def test_o_motivo_sai_pela_conta_que_escreve(self):
        entregar(self.gh, 3, "Entrega: parcial")
        pedido = fila.Pedido(4, "", frozenset({fila.IMPLEMENTAR}), self.tarefas[1]["body"])
        escrita = mock.Mock()
        ambiente = {"FILA_PAT": "x", "BASE_REF": "main"}
        with (
            mock.patch.object(fila, "Cliente", side_effect=[self.gh, escrita]),
            mock.patch.object(fila, "issues_com", return_value={}),
            mock.patch.object(fila, "prs_abertas", return_value=[]),
            mock.patch.object(fila, "pedidos", return_value=[pedido]),
            mock.patch.object(fila.achado, "descartar", return_value=[pedido]),
            mock.patch.object(fila, "sobra_do_dia", return_value=5),
            mock.patch.object(fila, "reconciliar"),
            mock.patch.object(fila, "atualizar", return_value=True),
            mock.patch("builtins.print"),
        ):
            for nome, entrada in (
                ("promover", lambda: fila.main(ambiente, "promover")),
                ("admitir", lambda: fila.admitir(self.gh, escrita, pedido, True)),
            ):
                with self.subTest(nome):
                    escrita.reset_mock()
                    entrada()
                    self.assertIn(mock.call("POST", "issues/4/comments", mock.ANY), escrita.pedir.call_args_list)
                    self.assertEqual([], self.avisos())

    def test_reaberta_no_segundo_da_mescla_ainda_libera(self):
        entregar(self.gh, 3)
        self.gh.recursos["issues/3/timeline"].append({"event": "reopened", "created_at": MESCLA})
        self.assertEqual({4}, self.livres())

    def test_a_ultima_pr_mesclada_decide(self):
        entregar(self.gh, 3)
        entregar(self.gh, 3, "Entrega: parcial", pr=10, merged_at="2027-01-01T14:00:00Z")
        self.assertEqual(set(), self.livres())

    def test_reaberta_depois_da_mescla_volta_a_segurar(self):
        entregar(self.gh, 3)
        self.gh.recursos["issues/3/timeline"].append({"event": "reopened", "created_at": "2027-01-01T15:00:00Z"})
        self.assertEqual(set(), self.livres())
        self.assertIn("reaberta", self.avisos()[0])

    def test_bloqueio_de_outro_repositorio_continua_segurando(self):
        entregar(self.gh, 3)
        self.tarefas[0]["repository_url"] = "https://api.github.com/repos/outro/repo"
        self.assertEqual(set(), self.livres())

    def test_filha_avulsa_tambem_e_liberada(self):
        entregar(self.gh, 3)
        self.gh.recursos["issues/7"] = {"title": "Solta", "parent_issue_url": f"{CASA}/issues/8", "user": DONO}
        self.assertTrue(divisao.avulsa(self.gh, 7, [self.tarefas[0]]))
        self.assertFalse(divisao.avulsa(self.gh, 7, [self.tarefas[1]]))


if __name__ == "__main__":
    unittest.main()
