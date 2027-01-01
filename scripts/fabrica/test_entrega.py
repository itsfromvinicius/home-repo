import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import entrega, registro_do_revisor
from scripts.fabrica.atualiza_git import IDENTIDADE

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
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, **getattr(self, "identidade", nomes)},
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

    def test_conserto_linear_inclui_ate_arquivo_restaurado(self):
        self.identidade = IDENTIDADE
        self.git("switch", "-c", "outro")
        alheio = self.commit("outro.txt", "um")
        self.git("switch", "main")
        meio = self.commit("scripts/fabrica/graves.py", "um")
        self.git("rm", "scripts/fabrica/graves.py")
        novo = self.commit("b.txt", "dois")
        self.passar()
        pacote = self.raiz / "pacote"
        commits = registro_do_revisor.commits_conferidos(pacote, self.base, novo)
        self.assertEqual([meio, self.git("rev-parse", f"{novo}^"), novo], [commits[0], *commits[-2:]])
        with self.assertRaises(registro_do_revisor.Recusa):
            registro_do_revisor.commits_conferidos(pacote, self.base, meio)
        with self.assertRaises(registro_do_revisor.Recusa):
            registro_do_revisor.commits_conferidos(pacote, novo, novo)
        self.git("fetch", str(self.raiz / "origem"), "outro")
        with self.assertRaises(registro_do_revisor.Recusa):
            registro_do_revisor.commits_conferidos(pacote, alheio, novo)

    def test_commit_alheio_entre_a_leitura_e_o_conserto_nao_vale(self):
        self.commit("outra.txt", "texto")
        self.identidade = IDENTIDADE
        novo = self.commit("b.txt", "dois")
        self.passar()
        with self.assertRaises(registro_do_revisor.Recusa):
            registro_do_revisor.commits_conferidos(self.raiz / "pacote", self.base, novo)

    def test_merge_no_conserto_nao_vale(self):
        self.identidade = IDENTIDADE
        self.git("switch", "-c", "lado")
        self.commit("lado.txt", "texto")
        self.git("switch", "main")
        self.commit("b.txt", "dois")
        self.git("merge", "--no-edit", "lado")
        novo = self.git("rev-parse", "HEAD")
        self.passar()
        with self.assertRaises(registro_do_revisor.Recusa):
            registro_do_revisor.commits_conferidos(self.raiz / "pacote", self.base, novo)

    def test_os_commits_chegam_ao_job_limpo(self):
        novo = self.commit("b.txt", "dois\n")
        self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())

    def test_resgate_preserva_so_commits_e_recusa_caminhos_e_segredos(self):
        pasta = self.raiz / "resgate"
        entrega.parcial(pasta, self.base)
        self.assertFalse(pasta.exists())
        self.commit("b.txt", "dois")
        head = self.commit("c.txt", "três")
        Path("b.txt").write_text("rascunho")
        entrega.parcial(pasta, self.base)
        self.git("fetch", str(pasta / "commits.bundle"), "HEAD")
        self.assertEqual(head, self.git("rev-parse", "FETCH_HEAD"))
        self.assertEqual("dois", self.git("show", "FETCH_HEAD:b.txt"))
        for nome, conteudo in ((".github/workflows/a.yml", "x"), ("a.txt", FALSO)):
            self.git("reset", "--hard", head)
            self.commit(nome, conteudo)
            with self.assertRaises(entrega.Recusa):
                entrega.parcial(self.raiz / "recusado", self.base)
            self.assertFalse((self.raiz / "recusado/commits.bundle").exists())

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

    def trazer_main_confiavel(self, arquivo="na-main.txt", confiavel=True):
        self.git("switch", "-qc", "proposta")
        self.base = self.commit(".github/workflows/x.yml", "name: ja-estava-no-head\n")
        self.git("switch", "-q", "main")
        principal = self.commit(arquivo, "mudança aprovada\n")
        refs = ("main", "proposta") if confiavel else ("proposta",)
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", *refs)
        self.git("switch", "-q", "proposta")
        self.git("merge", "-q", "--no-edit", principal)
        return principal

    def test_merge_da_main_aceita_o_delta_exato_mesmo_com_github_diferente_do_segundo_pai(self):
        principal = self.trazer_main_confiavel()
        self.assertIn(".github/workflows/x.yml", self.git("diff", "--name-only", principal, "HEAD"))
        self.assertEqual("", self.git("diff", "--name-only", self.base, "HEAD", "--", ".github"))
        novo = self.commit("b.txt", "conserto\n")
        self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())

    def test_merge_da_main_pode_herdar_arquivo_github_identico_ao_merge_automatico(self):
        self.trazer_main_confiavel(".github/workflows/novo.yml")
        novo = self.git("rev-parse", "HEAD")
        self.passar()
        self.assertEqual(f"head={novo}\nworkflow_refused=\n", self.saida())

    def test_merge_de_ramo_fora_da_main_nao_usa_a_excecao(self):
        self.trazer_main_confiavel(confiavel=False)
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()

    def test_recusa_mudanca_em_github_escondida_no_merge_da_main(self):
        principal = self.trazer_main_confiavel()
        Path(".github/workflows/x.yml").write_text("name: injetado\n", encoding="utf-8")
        self.git("add", ".github/workflows/x.yml")
        self.git("commit", "-q", "--amend", "--no-edit")
        self.assertEqual(principal, self.git("rev-parse", "HEAD^2"))
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()

    def test_recusa_renomeacao_da_main_que_levaria_edicao_do_agente_para_github(self):
        raiz = self.commit("config.yml", "name: main\n")
        self.git("switch", "-qc", "proposta")
        self.base = self.commit("proposta.txt", "proposta\n")
        self.commit("config.yml", "name: alterado\n")
        self.git("switch", "-q", "main")
        Path(".github/workflows").mkdir(parents=True)
        self.git("mv", "config.yml", ".github/workflows/x.yml")
        self.git("commit", "-qm", "move arquivo na main")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main", "proposta")
        self.git("switch", "-q", "proposta")
        self.git("merge", "-q", "--no-edit", "main")
        self.assertEqual("name: alterado", self.git("show", "HEAD:.github/workflows/x.yml"))
        self.assertEqual(raiz, self.git("merge-base", "HEAD^1", "HEAD^2"))
        with self.assertRaisesRegex(entrega.Recusa, "x.yml"):
            self.passar()

    def test_recusa_excecao_sem_ref_da_main_confiavel(self):
        self.trazer_main_confiavel()
        self.git("-C", str(self.raiz / "limpo"), "update-ref", "-d", "refs/remotes/origin/main")
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()

    def test_recusa_excecao_se_merge_tree_falha_sem_conflito(self):
        self.trazer_main_confiavel()
        git = entrega.git

        def falhar(*args):
            if args[0] == "merge-tree":
                raise subprocess.CalledProcessError(128, args, output=git(*args))
            return git(*args)

        with patch.object(entrega, "git", side_effect=falhar), self.assertRaisesRegex(entrega.Recusa, "não consegui"):
            self.passar()

    def conflito(self, arquivo, versoes, *, novo_workflow=False):
        antes, lado, principal = versoes
        self.commit(arquivo, antes)
        self.git("switch", "-qc", "proposta")
        self.base = self.commit(arquivo, lado)
        self.git("switch", "-q", "main")
        self.commit(arquivo, principal)
        if novo_workflow:
            self.commit(".github/workflows/x.yml", "name: main\n")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main", "proposta")
        self.git("switch", "-q", "proposta")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "-q", "--no-edit", "main")

    def test_recusa_conflito_no_github_ainda_que_o_git_use_os_bytes_de_um_pai(self):
        arquivo = ".github/workflows/dados"
        self.conflito(arquivo, ("\0base", "\0proposta", "\0main"))
        novo = self.commit(arquivo, "\0proposta")
        self.assertEqual("", self.git("diff", "--name-only", self.base, novo))
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()

    def test_aceita_conflito_so_fora_do_github(self):
        self.conflito("fora.txt", ("base", "proposta", "main"), novo_workflow=True)
        novo = self.commit("fora.txt", "resolvido\n")
        self.passar()
        self.assertIn(f"head={novo}\n", self.saida())

    def test_recusa_merge_octopus_que_traria_mudanca_em_github(self):
        self.git("switch", "-qc", "proposta")
        self.base = self.commit("proposta.txt", "proposta\n")
        self.git("switch", "-q", "main")
        principal = self.commit(".github/workflows/x.yml", "name: main\n")
        self.git("switch", "-qc", "terceiro", "main^")
        terceiro = self.commit("terceiro.txt", "terceiro\n")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main", "proposta")
        self.git("switch", "-q", "proposta")
        self.git("merge", "-q", "--no-edit", principal, terceiro)
        self.assertEqual([self.base, principal, terceiro], self.git("show", "-s", "--format=%P", "HEAD").split())
        with self.assertRaisesRegex(entrega.Recusa, ".github"):
            self.passar()

    def test_aceita_merge_octopus_com_github_intacto_em_todos_os_pais(self):
        inicio = self.base
        self.git("switch", "-qc", "proposta")
        self.base = self.commit("proposta.txt", "proposta\n")
        self.git("switch", "-q", "main")
        self.commit(".github/workflows/x.yml", "name: main\n")
        self.git("rm", "-q", "-r", ".github")
        self.git("commit", "-qm", "retira workflow da main")
        principal = self.commit("main.txt", "main\n")
        self.git("switch", "-qc", "terceiro", inicio)
        terceiro = self.commit("terceiro.txt", "terceiro\n")
        self.git("-C", str(self.raiz / "limpo"), "fetch", "-q", "origin", "main", "proposta")
        self.git("switch", "-q", "proposta")
        self.git("merge", "-q", "--no-edit", principal, terceiro)
        novo = self.git("rev-parse", "HEAD")
        self.assertEqual([self.base, principal, terceiro], self.git("show", "-s", "--format=%P", novo).split())
        self.assertTrue(self.git("rev-list", "--full-history", f"{self.base}..{novo}", "--", ".github"))
        self.passar()
        self.assertIn(f"head={novo}\n", self.saida())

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

    def esconder(self, *nomes):
        exclusoes = Path(".git/info/exclude")
        exclusoes.parent.mkdir(exist_ok=True)
        exclusoes.write_text("".join(f"/{nome}\n" for nome in nomes), encoding="utf-8")

    def escrever(self, nome, texto):
        Path(nome).parent.mkdir(parents=True, exist_ok=True)
        Path(nome).write_text(texto, encoding="utf-8")

    def test_package_json_escondido_com_conteudo_recusa_a_entrega(self):
        self.esconder("package.json")
        self.escrever("package.json", '{"name": "novo"}\n')
        self.commit("b.txt", "dois\n")
        self.assertEqual("", self.git("status", "--porcelain"))
        with self.assertRaisesRegex(entrega.Recusa, r"'package\.json'.*git add -f"):
            self.passar()
        self.assertFalse((self.raiz / "pacote" / "commits.bundle").exists())

    def test_package_json_vazio_tambem_deixou_de_ser_o_marcador(self):
        self.esconder("package.json")
        self.escrever("package.json", "")
        with self.assertRaisesRegex(entrega.Recusa, "package.json"):
            self.passar()

    def test_outros_nomes_escondidos_com_conteudo_recusam_a_entrega(self):
        self.esconder("package-lock.json", ".npmrc", ".vscode", ".claude/settings.json")
        for nome in ("package-lock.json", ".npmrc", ".vscode/tasks.json", ".claude/settings.json"):
            with self.subTest(nome=nome):
                self.escrever(nome, '{"a": 1}\n')
                with self.assertRaises(entrega.Recusa) as erro:
                    entrega.exigir_nada_escondido()
                self.assertIn(f": '{nome}'. ", str(erro.exception))
                Path(nome).unlink()

    def test_link_simbolico_escondido_recusa_a_entrega(self):
        self.esconder(".npmrc")
        Path(".npmrc").symlink_to("nao-existe")
        with self.assertRaisesRegex(entrega.Recusa, ".npmrc"):
            entrega.exigir_nada_escondido()

    def test_repositorio_dentro_de_pasta_escondida_recusa_a_entrega(self):
        self.esconder(".vscode")
        self.git("init", "-q", ".vscode")
        self.escrever(".vscode/tasks.json", "x")
        with self.assertRaisesRegex(entrega.Recusa, ".vscode"):
            entrega.exigir_nada_escondido()

    def test_nome_de_arquivo_nao_abre_linha_nova_no_log(self):
        self.esconder(".vscode")
        self.escrever(".vscode/a\n::error::b", "x")
        with self.assertRaises(entrega.Recusa) as erro:
            entrega.exigir_nada_escondido()
        self.assertNotIn("\n", str(erro.exception))

    def test_marcadores_do_isolamento_nao_travam_a_entrega(self):
        marcadores = {"package.json": "{}\n", "yarn.lock": "", ".npmrc": "\n", ".mcp.json": "{}", ".idea": ""}
        self.esconder(*marcadores)
        for nome, texto in marcadores.items():
            self.escrever(nome, texto)
        novo = self.commit("b.txt", "dois\n")
        self.passar()
        self.assertIn(f"head={novo}\n", self.saida())

    def test_arquivo_escondido_ja_no_commit_chega_ao_job_limpo(self):
        self.esconder("package.json")
        self.escrever("package.json", '{"name": "novo"}\n')
        self.git("add", "-f", "package.json")
        novo = self.commit("b.txt", "dois\n")
        self.passar()
        self.assertIn(f"head={novo}\n", self.saida())
        self.assertIn("novo", self.git("show", f"{novo}:package.json"))

    def test_sem_lista_de_exclusoes_a_entrega_segue(self):
        Path(".git/info/exclude").unlink(missing_ok=True)
        novo = self.commit("package.json", '{"name": "novo"}\n')
        self.passar()
        self.assertIn(f"head={novo}\n", self.saida())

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
