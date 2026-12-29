import unittest

from scripts.poda.test_poda import PROTECAO, Frente


class InstrucaoSemEfeito(Frente):
    def test_lista_script_e_modulo_que_nao_existem(self):
        linhas = [
            "```bash",
            "python3 scripts/sumiu.py --tudo",
            "python -m scripts.nao_ha",
            "```",
            "Rode `bash docs/agents/nada.sh`.",
        ]
        self.escrever({"scripts/ha.py": "pass\n", "docs/a.md": "\n".join(linhas)})
        saida = self.laudo("docs/a.md", "scripts/ha.py")
        self.assertIn("(comando cujo script não existe): 3", saida)
        self.assertIn("docs/a.md:2: python3 scripts/sumiu.py [novo]", saida)
        self.assertIn("docs/a.md:3: python -m scripts.nao_ha [novo]", saida)
        self.assertIn("docs/a.md:5: bash docs/agents/nada.sh [novo]", saida)

    def test_controle_legitimo_nao_e_acusado(self):
        linhas = [
            "python3 scripts/ha.py e python -m scripts.ha e python -m scripts.pacote",
            "python -m unittest scripts.ha; python -m pip install x",
            "python outro-repo/x.py; python scripts/<nome>.py",
            "bash docs/agents/local.sh",
        ]
        self.escrever({".gitignore": "docs/agents/local.*\n", "docs/a.md": "\n".join(linhas)})
        self.escrever({"scripts/ha.py": "pass\n", "scripts/pacote/__main__.py": "pass\n"})
        saida = self.laudo("docs/a.md", "scripts/ha.py", "scripts/pacote/__main__.py")
        self.assertIn("(comando cujo script não existe): 0", saida)

    def test_separa_o_que_ja_estava_na_referencia(self):
        self.escrever({"docs/a.md": "python docs/agents/sumiu.py\n"})
        self.commitar()
        self.assertIn("python docs/agents/sumiu.py [já na referência]", self.laudo("docs/a.md"))

    def test_apagar_o_script_na_frente_conta_como_novo(self):
        self.escrever({"scripts/ha.py": "pass\n", "docs/a.md": "python scripts/ha.py\n"})
        self.commitar()
        (self.raiz / "scripts/ha.py").unlink()
        self.assertIn("python scripts/ha.py [novo]", self.laudo("docs/a.md", "scripts/ha.py"))


class NaoPertinente(Frente):
    def test_lista_guia_sem_palavra_da_tarefa(self):
        self.escrever({"docs/a.md": "Antes de MUDÁR, leia.\n", "docs/b.md": "Receita de bolo.\n"})
        saida = self.laudo("docs/a.md", "docs/b.md")
        self.assertIn("(guia sem nenhuma palavra dela): 1\n  docs/b.md\n", saida)

    def test_plural_com_s_e_a_mesma_palavra(self):
        self.escrever({"docs/a.md": "Este guia.\n", "docs/b.md": "Estes freios.\n", "docs/c.md": "Guiar, frei.\n"})
        for tarefa, alheios in (("podar guias", "docs/b.md\n  docs/c.md"), ("um freio", "docs/a.md\n  docs/c.md")):
            with self.subTest(tarefa=tarefa):
                saida = self.rodar("docs/a.md", "docs/b.md", "docs/c.md", tarefa=tarefa)[1]
                self.assertIn(f"(guia sem nenhuma palavra dela): 2\n  {alheios}\n", saida)

    def test_so_palavra_de_quatro_letras_ou_mais_conta(self):
        self.escrever({"docs/a.md": "Uma via e um bolo.\n"})
        self.assertIn("a tarefa não tem palavra", self.rodar("docs/a.md", tarefa="uma via")[1])
        self.assertIn("palavra dela): 0\n", self.rodar("docs/a.md", tarefa="bolo")[1])

    def test_tarefa_sem_palavra_fica_inconclusiva(self):
        codigo, saida, _ = self.rodar("docs/a.md", tarefa="de um para o")
        self.assertEqual(0, codigo)
        self.assertIn("a tarefa não tem palavra para procurar", saida)


class LinhaQueSaiu(Frente):
    def test_protecao_curta_apagada_aparece_com_o_custo(self):
        self.escrever({"docs/a.md": "Never log it.\nFica.\n"})
        self.commitar()
        self.escrever({"docs/a.md": "Fica.\n"})
        saida = self.laudo("docs/a.md")
        self.assertIn("saiu dos guias recebidos: 1\n  docs/a.md:1: Never log it.\n", saida)
        self.assertIn("Custo de leitura: 20 -> 6 bytes", saida)

    def test_linha_movida_entre_recebidos_nao_saiu(self):
        self.escrever({"docs/b.md": (self.raiz / "docs/a.md").read_text(encoding="utf-8"), "docs/a.md": "x\n"})
        self.assertNotIn(f": {PROTECAO}", self.laudo("docs/a.md", "docs/b.md"))

    def test_so_conta_guia_e_ignora_separador_de_tabela(self):
        self.escrever({"x.py": "pass\n"})
        self.commitar()
        self.escrever({"docs/a.md": "x\n"})
        (self.raiz / "x.py").unlink()
        saida = self.laudo("docs/a.md", "x.py")
        self.assertIn("saiu dos guias recebidos: 3\n", saida)
        self.assertNotIn("|---|", saida)

    def test_guia_apagado_mostra_tudo_que_saiu(self):
        (self.raiz / "docs/a.md").unlink()
        saida = self.laudo("docs/a.md")
        self.assertIn(f"docs/a.md:2: {PROTECAO}", saida)
        self.assertIn("-> 0 bytes", saida)


if __name__ == "__main__":
    unittest.main()
