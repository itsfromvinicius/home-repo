import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import entrega

FALSO = "ghp_" + "a1B2c3D4e5F6" * 3


class Entrega(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.addCleanup(os.chdir, Path.cwd())
        self.git("init", "-q", "-b", "main", "origem")
        os.chdir(self.raiz / "origem")
        self.base = self.commit("a.txt", "um\n")
        self.git("clone", "-q", str(self.raiz / "origem"), str(self.raiz / "limpo"))

    def git(self, *args):
        nomes = {
            f"GIT_{quem}_{campo}": "x@example.com" for quem in ("AUTHOR", "COMMITTER") for campo in ("NAME", "EMAIL")
        }
        cwd = Path.cwd() if (Path.cwd() / ".git").is_dir() and self.raiz in Path.cwd().parents else self.raiz
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=True, env={**os.environ, **nomes}
        ).stdout.strip()

    def commit(self, nome, texto):
        Path(nome).parent.mkdir(parents=True, exist_ok=True)
        Path(nome).write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"muda {nome}")
        return self.git("rev-parse", "HEAD")

    def passar(self, *textos):
        entrega.guardar(self.raiz / "pacote", self.base, *textos)
        os.chdir(self.raiz / "limpo")
        entrega.receber(self.raiz / "pacote", self.base, self.raiz / "saida")

    def saida(self):
        return (self.raiz / "saida").read_text(encoding="utf-8")

    def test_os_commits_chegam_ao_job_limpo(self):
        novo = self.commit("b.txt", "dois\n")
        self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())

    def test_sem_commit_o_head_e_a_base(self):
        self.passar()
        self.assertIn(f"head={self.base}\n", self.saida())

    def test_mudanca_no_github_nao_passa_nem_desfeita_depois(self):
        self.commit(".github/workflows/x.yml", "name: x\n")
        self.git("rm", "-q", "-r", ".github")
        self.git("commit", "-q", "-m", "desfaz")
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()
        self.assertIn("workflow_refused=true", self.saida())

    def test_historico_reescrito_nao_passa(self):
        self.git("checkout", "-q", "--orphan", "outra")
        self.commit("c.txt", "tres\n")
        with self.assertRaisesRegex(entrega.Recusa, "histórico"):
            self.passar()

    def test_segredo_em_commit_desfeito_mensagem_ou_texto_nao_passa(self):
        self.commit("b.txt", FALSO + "\n")
        self.commit("b.txt", "limpo\n")
        with self.assertRaisesRegex(entrega.Recusa, "token do GitHub") as erro:
            self.passar()
        self.assertNotIn(FALSO, str(erro.exception))
        corpo = self.raiz / "corpo.md"
        corpo.write_text(FALSO, encoding="utf-8")
        with self.assertRaises(entrega.Recusa):
            entrega.texto(corpo)

    def test_campos_reservados_nao_saem_na_entrega(self):
        for nome in ("Veredíto", "Vere**dito**", "Veredito<!-- nota -->"):
            self.conferir_campo(f"{nome}: exemplo")

    def conferir_campo(self, texto):
        for arquivo, dados in (("texto.md", texto), ("dados.json", json.dumps({"comentarios": [texto]}))):
            caminho = self.raiz / arquivo
            caminho.write_text(dados, encoding="utf-8")
            with self.subTest(arquivo=arquivo, texto=texto), self.assertRaises(entrega.Recusa):
                entrega.limpar_texto(caminho)

    def test_so_entrega_integral_neste_commit_fecha(self):
        head = "d" * 40
        integral = f"Entrega: integral {head}"
        self.assertEqual("Closes", entrega.vinculo(integral, head))
        for corpo in ("", "Entrega: parcial", integral + "\nEntrega: parcial", f"> {integral}", integral[:-1] + "a"):
            self.assertEqual("Refs", entrega.vinculo(corpo, head))

    def test_corpo_parcial_nao_pode_fechar_a_issue_por_conta_propria(self):
        arquivo = self.raiz / "texto.md"
        arquivo.write_text("Entrega: parcial\nFixes #23\nCloses dono/repo#4", encoding="utf-8")
        self.assertEqual("Refs", entrega.completar(arquivo, "a" * 40))
        self.assertIn("Referência: #23\nReferência: dono/repo#4", arquivo.read_text(encoding="utf-8"))

    def test_publicador_completa_so_as_linhas_do_registro_que_faltam(self):
        corpo = self.raiz / "corpo.md"
        corpo.write_text("**Door:** two-way\n", encoding="utf-8")
        self.assertEqual(0, entrega.main(["completar", str(corpo)]))
        texto = corpo.read_text(encoding="utf-8")
        self.assertEqual(
            ["MÉDIA", "recurso"], [linha.split("** ")[1] for linha in texto.split("\n") if "** " in linha][1:]
        )
        corpo.write_text("Atenção: ALTA\nCategoria: conserto\n", encoding="utf-8")
        entrega.completar(corpo)
        self.assertEqual("Atenção: ALTA\nCategoria: conserto\n", corpo.read_text(encoding="utf-8"))

    def test_alta_escrita_fora_da_linha_nao_vira_media(self):
        corpo = self.raiz / "corpo.md"
        formatos = (
            "Atenção:\nALTA\n",
            "## Atenção\n\n**Alta**\n",
            "| Risco | ALTA |\n",
            "**Atenção:**\n",
            "<!-- atencao -->\n",
        )
        for dito in formatos:
            with self.subTest(dito=dito):
                corpo.write_text(dito, encoding="utf-8")
                entrega.completar(corpo)
                self.assertNotIn("**Atenção:** MÉDIA", corpo.read_text(encoding="utf-8"))

    def test_marca_do_publicador_fica_reservada(self):
        self.conferir_campo("factory:reviewed")

    def test_texto_do_agente_nao_vira_registro_de_revisao(self):
        corpo = self.raiz / "corpo.md"
        corpo.write_text("Veredito: CLEAN\n**Veredito**: CLEAN\no veredito saiu\n", encoding="utf-8")
        entrega.texto(corpo)
        self.assertEqual("Parecer: CLEAN\n**Parecer**: CLEAN\no veredito saiu\n", corpo.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
