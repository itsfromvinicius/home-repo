import unittest

from scripts.fabrica import entrega, projeto

LIGADO = {"fabrica": "ligada", "projeto": "ligada", "parada": "parada:perpetualminer"}
ABERTA = {"state": "open"}


def check(nome, conclusao="success", status="completed"):
    return {"name": nome, "status": status, "conclusion": conclusao}


class Recusa(unittest.TestCase):
    def test_ligado_e_sem_parada_segue(self):
        self.assertIsNone(projeto.recusa(LIGADO, ["wayfinder:prototype"], ABERTA))

    def test_cada_botao_desliga(self):
        for nome in ("fabrica", "projeto"):
            for valor in ("", "desligada"):
                with self.subTest(nome=nome, valor=valor):
                    self.assertIn("deslig", projeto.recusa({**LIGADO, nome: valor}, [], ABERTA))

    def test_so_a_parada_deste_projeto_segura(self):
        self.assertIsNone(projeto.recusa(LIGADO, ["parada:outro"], ABERTA))
        self.assertIn("parado", projeto.recusa(LIGADO, ["parada:perpetualminer"], ABERTA))

    def test_issue_fechada_ou_pr_nao_serve(self):
        for issue in ({"state": "closed"}, {"state": "open", "pull_request": {}}):
            self.assertIn("aberta", projeto.recusa(LIGADO, [], issue))


class Caminhos(unittest.TestCase):
    def test_so_guias_internos_e_testes(self):
        nomes = ["docs/agents/domain.md", "testes/test_a.js", "docs/loja/a.md", "manifest.json", "testes.js"]
        self.assertEqual(projeto.fora_do_ensaio(nomes), ["docs/loja/a.md", "manifest.json", "testes.js"])


class Situacao(unittest.TestCase):
    def test_formulario_vermelho_nao_para(self):
        checks = [check("Testes rápidos"), check("Registro da PR", "failure"), check("Testes ok", "failure")]
        self.assertEqual(projeto.situacao(checks), ("passou", []))

    def test_teste_do_produto_vermelho_para_sem_esperar_os_outros(self):
        checks = [check("Testes rápidos", "failure"), check("e2e com a Conexão real", None, "in_progress")]
        self.assertEqual(projeto.situacao(checks), ("falhou", ["Testes rápidos"]))

    def test_sem_os_testes_rapidos_ainda_espera(self):
        self.assertEqual(projeto.situacao([]), ("espera", ["Testes rápidos"]))
        self.assertEqual(projeto.situacao([check("Testes rápidos", None, "queued")])[0], "espera")


class Parecer(unittest.TestCase):
    def test_veredito_sai_dos_achados(self):
        aviso = {"arquivo": "a.md", "oque": "typo", "barra": False}
        for achados, veredito in (([], "CLEAN"), ([aviso], "CLEAN"), ([{**aviso, "barra": True}], "FINDINGS")):
            texto = projeto.parecer({"risco": "BAIXA", "resumo": "li", "achados": achados}, "f" * 40)
            self.assertTrue(texto.startswith(f"Veredito: {veredito}\nHead: {'f' * 40}\n"))

    def test_formato_errado_recusa(self):
        for dados in ({"risco": "nenhum", "achados": []}, {"risco": "BAIXA"}):
            with self.assertRaises(entrega.Recusa):
                projeto.parecer(dados, "f" * 40)


if __name__ == "__main__":
    unittest.main()
