import contextlib
import io
import unittest
from unittest import mock

from scripts.aprender import corpo_pr, vazamento
from scripts.aprender.amostra import LISTAS
from scripts.aprender.apoio_vazamento import REAL, RepoComAcervo
from scripts.aprender.test_corpo_pr import COM_CARTAO, CORPO, HEAD, TITULO

TERMO = "berinjela"
NOME_NO_CAMINHO = "scripts/sicrana nota.md"
VOCABULARIO = "vocabulário das conversas"
CHIEF = "leve ao chief, sem dispensa"
MISTO = "não dá para dizer se coincidiu no rótulo ou no valor"


def linha_de(corpo, texto):
    return corpo.split("\n").index(texto) + 1


class Origens(unittest.TestCase):
    def origem(self, corpo, texto):
        return corpo_pr.origens(corpo)[linha_de(corpo, texto)]

    def test_titulos_do_modelo_sao_fixos(self):
        for titulo in ("## Para decidir", "## Summary", "## Evidence", "## Merge Danger", TITULO):
            self.assertEqual(self.origem(COM_CARTAO, titulo), "título fixo")

    def test_campos_do_cartao_e_linhas_estruturais_sao_campo_do_modelo(self):
        for linha in (
            "- **Muda:** o corpo da PR passa pela conferência.",
            "- **Tela:** não muda",
            "**Categoria:** conserto",
            "Sem issue",
            f"Head: {HEAD}",
        ):
            self.assertEqual(self.origem(COM_CARTAO, linha), "campo do modelo", linha)
        for linha in ("**Door:** one-way", "**Blast Radius:** revisão", "**Atenção:** ALTA"):
            self.assertEqual(self.origem(CORPO, linha), "campo do modelo", linha)

    def test_o_resto_e_texto_livre(self):
        for linha in ("X", "Y", "Rodei o leitor com dados sintéticos e ele aceitou o corpo."):
            self.assertEqual(self.origem(COM_CARTAO, linha), "texto livre", linha)

    def test_titulo_ou_campo_falso_nao_engana(self):
        for falso in (
            "### Detalhe",
            "```\n## Summary\n```",
            "```\nSem issue\n```",
            "> ## Evidence",
            "Head: x",
        ):
            corpo = COM_CARTAO.replace("\nY\n", f"\n{falso}\n")
            corpo_pr.metadados(corpo, HEAD)
            linhas = falso.split("\n")
            numero = linha_de(corpo, "## Evidence") + 2 + (linhas[0] == "```")
            self.assertEqual(corpo.split("\n")[numero - 1], linhas[len(linhas) // 2])
            self.assertEqual(corpo_pr.origens(corpo)[numero], "texto livre", falso)

    def test_linha_depois_de_subtitulo_no_cartao_e_texto_livre(self):
        corpo = COM_CARTAO.replace("\n\n## Summary", "\n### Detalhe\nZ\n\n## Summary")
        corpo_pr.metadados(corpo, HEAD)
        self.assertEqual(self.origem(corpo, "Z"), "texto livre")

    def test_campo_em_bloco_de_codigo_do_risco_e_texto_livre(self):
        falso = "**Categoria:** outra"
        corpo = COM_CARTAO.replace("## Merge Danger\n", f"## Merge Danger\n```\n{falso}\n```\n")
        corpo_pr.metadados(corpo, HEAD)
        self.assertEqual(self.origem(corpo, falso), "texto livre")

    def test_linha_da_issue_so_e_campo_quando_o_check_a_aceita(self):
        issue = "https://github.com/itsfromvinicius/home-repo/issues/1"
        for linha in (f"Closes {issue}", f"closes {issue}", f"Refs {issue}"):
            corpo = COM_CARTAO.replace("Sem issue", linha)
            corpo_pr.metadados(corpo, HEAD)
            self.assertEqual(self.origem(corpo, linha), "campo do modelo", linha)
        for prosa in ("Closes the loop", "Sem issue porque é pequeno"):
            corpo = COM_CARTAO.replace("**Categoria:**", f"{prosa}\n\n**Categoria:**")
            corpo_pr.metadados(corpo, HEAD)
            self.assertEqual(self.origem(corpo, prosa), "texto livre", prosa)

    def test_head_em_codigo_indentado_e_texto_livre(self):
        for falso in ("    Head: x", "\tHead: x"):
            corpo = f"{COM_CARTAO}\n{falso}\n"
            corpo_pr.metadados(corpo, HEAD)
            self.assertEqual(self.origem(corpo, falso), "texto livre", falso)
        no_limite = COM_CARTAO.replace("Head:", "   Head:")
        corpo_pr.metadados(no_limite, HEAD)
        self.assertEqual(self.origem(no_limite, f"   Head: {HEAD}"), "campo do modelo")

    def test_rotulos_da_prova_depois_so_sao_campo_com_a_marca(self):
        nota = "Rodei o leitor com dados sintéticos e ele aceitou o corpo."
        rotulos = ("Provado agora: rodei", "Primeiro caso real: a próxima PR", "Como desfazer: reverter o merge")
        for marca, origem in (("Prova depois de entrar", "campo do modelo"), (nota, "texto livre")):
            corpo = COM_CARTAO.replace(nota, "\n".join((marca, *rotulos)))
            corpo_pr.metadados(corpo, HEAD)
            for linha in (marca, *rotulos):
                self.assertEqual(self.origem(corpo, linha), origem, linha)


class Aviso(RepoComAcervo):
    def setUp(self):
        super().setUp()
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": [rf"\b{TERMO}\b", r"\bprova real\b"]})
        head = self.git("rev-parse", "HEAD").stdout.strip()
        self.corpo = COM_CARTAO.replace(HEAD, head)

    def acrescentar(self, onde, conteudo):
        self.escrever(self.repo / onde, conteudo + "\n")
        self.git("add", "-A")

    def versionado(self, caminho):
        return self.git("ls-files", "--full-name", ":/").stdout.split("\n").index(caminho) + 1

    def test_ocorrencias_simultaneas_saem_cada_uma_com_a_sua_origem(self):
        self.acrescentar(NOME_NO_CAMINHO, TERMO)
        campo = f"- **Muda:** {TERMO}"
        corpo = self.corpo.replace("- **Muda:** o corpo da PR passa pela conferência.", campo)
        corpo = corpo.replace("\nY\n", f"\n{TERMO}\n")
        feito = self.conferir_texto(corpo, "--corpo-pr")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        for trecho in (
            f"diff, arquivo {self.versionado(NOME_NO_CAMINHO)}, linha 1: {VOCABULARIO}",
            f"campo do modelo, linha {linha_de(corpo, campo)}: {VOCABULARIO}",
            f"texto livre, linha {linha_de(corpo, TERMO)}: {VOCABULARIO}",
            f"título fixo, linha {linha_de(corpo, TITULO)}: {VOCABULARIO}",
            CHIEF,
            MISTO,
            "texto livre: reescreva a linha apontada",
            "não publique este corpo",
        ):
            self.assertIn(trecho, feito.stderr)
        for segredo in (TERMO, "sicrana", "nota.md", "scripts/", "git -c", "\\b"):
            self.assertNotIn(segredo, feito.stderr)

    def test_so_titulo_nao_manda_reescrever(self):
        feito = self.conferir_texto(self.corpo, "--corpo-pr")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn(CHIEF, feito.stderr)
        self.assertNotIn("reescreva", feito.stderr)

    def test_outro_modo_segue_com_caminho_e_mensagem_de_antes(self):
        self.acrescentar(NOME_NO_CAMINHO, TERMO)
        feito = self.conferir_texto(f"{self.corpo}\n{TERMO}")
        self.assertEqual(feito.returncode, 1, feito.stderr)
        self.assertIn(f"vazamento: {NOME_NO_CAMINHO}\t:1: {VOCABULARIO}", feito.stderr)
        self.assertIn(f"mensagem do commit:{len(self.corpo.split(chr(10))) + 1}: {VOCABULARIO}", feito.stderr)
        self.assertIn("commit recusado: reescreva as linhas apontadas", feito.stderr)
        self.assertIn("git -c aprender.travaVazamento=false", feito.stderr)

    def test_falha_de_leitura_bloqueia_sem_conteudo(self):
        invalido = self.casa / "sicrana"
        ausente = str(self.casa / "sicrana-ausente")
        invalido.write_bytes(b"\xff" + TERMO.encode())
        for arquivo, erro in ((ausente, "FileNotFoundError"), (str(invalido), "UnicodeDecodeError")):
            feito = self.rodar("--corpo-pr", arquivo)
            self.assertEqual(feito.returncode, 1, feito.stderr)
            self.assertIn(f"({erro}); não foi possível classificar a origem", feito.stderr)
            for segredo in (TERMO, "sicrana", "git -c"):
                self.assertNotIn(segredo, feito.stderr)

    def principal(self):
        mensagem = self.casa / "mensagem"
        self.escrever(mensagem, self.corpo)
        saida = io.StringIO()
        with contextlib.chdir(self.repo), contextlib.redirect_stderr(saida):
            codigo = vazamento.main(["--tudo-que-sobe", "--corpo-pr", str(mensagem)], self.persona, self.mesa.parent)
        return codigo, saida.getvalue()

    def test_erro_ao_classificar_mantem_a_recusa(self):
        with mock.patch.object(corpo_pr, "origens", side_effect=RuntimeError(TERMO)):
            codigo, saida = self.principal()
        self.assertEqual(codigo, 1)
        linha = linha_de(self.corpo, TITULO)
        self.assertIn(f"origem não classificada, linha {linha}: {VOCABULARIO}", saida)
        self.assertIn("não foi possível classificar; interrompa a publicação", saida)
        self.assertNotIn(TERMO, saida)

    def test_corpo_sem_achado_passa_calado(self):
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": [rf"\b{TERMO}\b"]})
        self.escrever(self.mesa, [{"texto": REAL}])
        feito = self.conferir_texto(self.corpo, "--corpo-pr")
        self.assertEqual((feito.returncode, feito.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
