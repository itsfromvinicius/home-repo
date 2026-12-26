import json
import unittest
from unittest import mock

from scripts.fabrica import revisar, veredito
from scripts.fabrica.test_revisar import Base


class Achados(Base):
    def test_achado_pequeno_passa_e_vira_issue(self):
        self.mudar_a_pr("docs/adr/a.md", "DETALHE\n")
        with mock.patch.object(revisar, "abrir_issues", return_value=["https://github.com/x/y/issues/9"]) as abrir:
            self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        (_, achados, numero), _ = abrir.call_args
        self.assertEqual(([um.oque for um in achados], numero), (["nome feio"], "5"))
        self.assertIn("issues/9", self.fala)
        self.assertIn("Achados: 1\n", self.github.comentarios[1]["body"])

    def test_issue_que_nao_abre_nao_derruba_a_revisao(self):
        self.mudar_a_pr("docs/adr/a.md", "DETALHE\n")
        with mock.patch.object(revisar, "abrir_issues", side_effect=revisar.ErroDoGitHub("403")):
            self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        self.assertIn("::warning::", self.fala)

    def test_achado_volta_ao_autor_e_a_conferencia_ve_so_a_diferenca(self):
        self.mudar_a_pr("docs/adr/a.md", "ERRO-PLANTADO\n")
        self.assertEqual(self.tudo(), ["fabrica:corrigir"])
        self.mudar_a_pr("docs/adr/b.md", "conserto\n")
        self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertIn("conserto", visto["diff"])
        self.assertNotIn("a.md", visto["diff"])
        self.assertEqual(len(visto["achados_da_revisao_anterior"]), 1)

    def nada_publico(self):
        marca = veredito.ler_marca(self.github.comentarios[-2]["body"])
        tudo = [marca, self.revisao, *self.github.comentarios, self.github.portas]
        for detalhe in ("entra sem login", "docs/adr/a.md", "diz o contrário"):
            self.assertNotIn(detalhe, json.dumps(tudo, ensure_ascii=False))
        return marca

    def test_furo_vai_para_gente_sem_o_detalhe_e_a_volta_e_inteira(self):
        self.mudar_a_pr("docs/adr/a.md", "FURO\n")
        self.tudo()
        self.assertEqual((self.github.rotulos, self.github.consertos), (["bug", "needs-a-human"], []))
        self.assertEqual(self.nada_publico()["veredito"], "FINDINGS")
        self.assertEqual(self.github.portas[-1][1], "failure")
        self.assertIn("fora do GitHub", self.github.comentarios[0]["body"])
        self.mudar_a_pr("docs/adr/b.md", "conserto\n")
        self.github.rotulos = ["agent:review"]
        self.tudo()
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertIn("docs/adr/a.md", visto["diff"])

    def test_furo_pequeno_vira_issue_sem_detalhe_e_nao_volta_ao_revisor(self):
        self.mudar_a_pr("docs/adr/a.md", "FURO-PEQUENO\n")
        with mock.patch.object(revisar, "abrir_issues", return_value=[]) as abrir:
            self.tudo()
        self.assertEqual(self.nada_publico()["veredito"], "CLEAN")
        self.assertNotIn("login", str(abrir.call_args))
        self.mudar_a_pr("docs/adr/b.md", "mais\n")
        self.tudo()
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertEqual((visto["achados_da_revisao_anterior"], "a.md" in visto["diff"]), ([], False))

    def test_cada_achado_chama_o_conserto_ate_o_teto(self):
        etiquetas = []
        for vez in range(4):
            self.mudar_a_pr("docs/adr/a.md", f"ERRO-PLANTADO {vez}\n")
            etiquetas.append(self.tudo())
        self.assertEqual(etiquetas, [["fabrica:corrigir"]] * 4)
        self.assertEqual(self.github.consertos, ["5"] * 4)
        self.mudar_a_pr("docs/adr/a.md", "mais uma\n")
        self.assertIsNone(self.tudo())


if __name__ == "__main__":
    unittest.main()
