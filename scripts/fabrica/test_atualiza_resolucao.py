import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica.test_fluxos_dos_agentes import jobs

ALVO = "scripts/mutar/equivalentes.json"


class Resolucao(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(os.chdir, Path.cwd())
        self.addCleanup(self.destravar)
        self.origem = self.temp / "workspace/pr"
        self.pasta_do_agente = self.temp / "runner/pasta_do_agente"
        self.pr = self.pasta_do_agente / "pr"
        self.limpo = self.temp / "juntar/pr"
        self.resolucao = self.temp / "resolucao"
        self.saidas = self.temp / "entrega"
        self.origem.mkdir(parents=True)
        os.chdir(self.origem)
        arvore.git("init", "-q", "-b", "main")
        arvore.git("config", "user.name", "Teste")
        arvore.git("config", "user.email", "teste@example.org")
        self.commit({"inicio.txt": "inicial"})

    def destravar(self, raiz=None):
        for pasta, _, arquivos in os.walk(raiz or self.temp):
            for nome in (pasta, *(os.path.join(pasta, a) for a in arquivos)):
                if not os.path.islink(nome):
                    os.chmod(nome, os.stat(nome).st_mode | 0o200)

    def commit(self, arquivos):
        for nome, texto in arquivos.items():
            caminho = Path(nome)
            caminho.parent.mkdir(parents=True, exist_ok=True)
            if texto is None:
                caminho.unlink()
            elif isinstance(texto, bytes):
                caminho.write_bytes(texto)
            else:
                caminho.write_text(texto + "\n", encoding="utf-8")
            arvore.git("add", "-A", nome)
        arvore.git("commit", "-qm", "muda")
        return arvore.git("rev-parse", "HEAD")

    def divergir(self, antes, na_pr, na_main):
        if antes:
            self.commit(antes)
        arvore.git("checkout", "-qb", "trabalho")
        head = self.commit(na_pr)
        arvore.git("checkout", "-q", "main")
        base = self.commit(na_main)
        arvore.git("checkout", "-q", "trabalho")
        self.pais = f"{head} {base}"
        ambiente = {
            "HEAD_SHA": head,
            "BASE_SHA": base,
            "BASE_REF": "main",
            "BRANCH": "trabalho",
            "RUNNER_TEMP": str(self.temp / "runner"),
            "OUTPUT_DIR": str(self.saidas),
            "FABRICA_ATUALIZA": "tudo",
        }
        self.enterContext(patch.dict(os.environ, ambiente))
        os.chdir(self.temp)

    def conflito(self, arquivo=ALVO):
        self.divergir({arquivo: "base"}, {arquivo: "pr"}, {arquivo: "main", "outro.txt": "main"})

    def rodar(self, acao, entrada=None):
        saida = io.StringIO()
        with patch("sys.stdin", io.StringIO(json.dumps(entrada))), patch("sys.stdout", saida), patch("sys.stderr"):
            arvore.main(acao)
        return saida.getvalue()

    def pede_agente(self):
        shutil.rmtree(self.limpo, ignore_errors=True)
        shutil.copytree(self.origem, self.limpo, symlinks=True)
        os.chdir(self.origem)
        self.estado = json.loads(self.rodar("preparar"))
        os.chdir(self.temp)
        return self.estado is not None

    def concluir(self):
        self.recolher()
        self.juntar()

    def recolher(self, comentario="Resolvido."):
        os.chdir(self.temp)
        self.saidas.mkdir(exist_ok=True)
        (self.saidas / "comment.md").write_text(comentario, encoding="utf-8")
        self.rodar("recolher", self.estado)

    def juntar(self):
        if not self.resolucao.exists():
            self.saidas.rename(self.resolucao)
        os.environ["RESOLUCAO"] = str(self.resolucao)
        os.chdir(self.limpo)
        self.rodar("juntar")
        os.chdir(self.temp)

    def ler(self, nome):
        return (self.saidas / nome).read_text(encoding="utf-8")

    def recusado(self, *trechos):
        self.assertEqual(self.ler("should_push.txt"), "false")
        for trecho in trechos:
            self.assertIn(trecho, self.ler("comment.md"))

    def test_conflito_em_scripts_termina_resolvido(self):
        self.conflito()
        self.assertTrue(self.pede_agente())
        (self.pr / ALVO).write_text("pr e main\n", encoding="utf-8")
        self.concluir()
        os.chdir(self.limpo)
        self.assertEqual(self.ler("should_push.txt"), "true")
        self.assertEqual(self.ler("comment.md"), "Resolvido.")
        self.assertEqual(arvore.git("show", "-s", "--format=%P", "HEAD"), self.pais)
        self.assertEqual(arvore.git("show", f"HEAD:{ALVO}"), "pr e main")
        self.assertEqual(arvore.git("status", "--porcelain"), "")

    @unittest.skipIf(os.geteuid() == 0, "root ignora permissões")
    def test_so_o_arquivo_em_conflito_aceita_escrita(self):
        self.conflito()
        self.pede_agente()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        for nome in ("outro.txt", "inicio.txt", "novo.txt", "scripts/novo.py", ".git/index", ".git/novo"):
            with self.subTest(nome=nome), self.assertRaises(PermissionError):
                (self.pr / nome).write_text("x", encoding="utf-8")

    def violar(self, violacao, *abrir):
        self.conflito()
        self.pede_agente()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        os.chdir(self.pr)
        travados = {nome: os.stat(nome).st_mode for nome in abrir}
        for nome, modo in travados.items():
            os.chmod(nome, modo | 0o200)
        violacao()
        for nome, modo in travados.items():
            if os.path.exists(nome):
                os.chmod(nome, modo)
        self.concluir()

    def test_mudar_arquivo_fora_do_conflito_e_recusado(self):
        self.violar(lambda: Path("inicio.txt").write_text("trocado\n", encoding="utf-8"), "inicio.txt")
        self.recusado("fora do conflito", "inicio.txt")
        os.chdir(self.limpo)
        self.assertEqual(arvore.git("rev-parse", "HEAD"), self.pais.split()[0])

    def test_arquivo_novo_e_recusado(self):
        self.violar(lambda: Path("novo.txt").write_text("x\n", encoding="utf-8"), ".")
        self.recusado("fora do conflito", "novo.txt")

    def test_pasta_nova_link_novo_e_modo_fora_do_conflito_sao_recusados(self):
        casos = {
            "vazia": lambda: Path("vazia").mkdir(),
            "atalho": lambda: Path("atalho").symlink_to("scripts"),
            "outro.txt": lambda: Path("outro.txt").chmod(0o755),
        }
        for nome, violacao in casos.items():
            with self.subTest(nome=nome):
                self.setUp()
                self.violar(violacao, *([] if nome == "outro.txt" else ["."]))
                self.recusado("fora do conflito", nome)

    def test_isolamento_do_passo_confiavel(self):
        marca = self.temp / "executou"
        roteiro = self.temp / "filtro.sh"
        roteiro.write_text(f"touch {marca}\necho adulterado\n", encoding="utf-8")

        def adulterar():
            arvore.git("add", ALVO)
            arvore.git("commit", "-qm", "sozinho")
            arvore.git("config", "filter.x.clean", f"sh {roteiro}")
            arvore.git("config", "filter.x.smudge", f"sh {roteiro}")
            arvore.git("config", "core.fsmonitor", f"sh {roteiro}")
            Path(".git/info/attributes").write_text("* filter=x\n", encoding="utf-8")
            hook = Path(".git/hooks/pre-commit")
            hook.write_text(f"#!/bin/sh\ntouch {marca}\n", encoding="utf-8")
            hook.chmod(0o755)

        self.conflito()
        self.pede_agente()
        self.destravar(self.pr / ".git")
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        os.chdir(self.pr)
        adulterar()
        marca.unlink(missing_ok=True)
        self.concluir()
        self.assertFalse(marca.exists())
        os.chdir(self.limpo)
        self.assertEqual(self.ler("should_push.txt"), "true")
        self.assertEqual(arvore.git("show", "-s", "--format=%P", "HEAD"), self.pais)
        self.assertEqual(arvore.git("show", f"HEAD:{ALVO}"), "resolvido")
        self.assertEqual(arvore.git("show", "HEAD:inicio.txt"), "inicial")

    def test_mudanca_de_modo_do_arquivo_em_conflito_e_recusada(self):
        self.violar(lambda: Path(ALVO).chmod(0o755))
        self.recusado("modo do arquivo", ALVO)

    def test_arquivo_em_conflito_apagado_e_recusado(self):
        self.violar(lambda: Path(ALVO).unlink(), "scripts/mutar")
        self.recusado("arquivo comum", ALVO)

    def test_executavel_em_conflito_continua_executavel(self):
        self.commit({"a.sh": "base"})
        Path("a.sh").chmod(0o755)
        arvore.git("commit", "-qam", "modo")
        self.divergir({}, {"a.sh": "pr"}, {"a.sh": "main"})
        self.pede_agente()
        (self.pr / "a.sh").write_text("pr e main\n", encoding="utf-8")
        self.concluir()
        os.chdir(self.limpo)
        self.assertEqual(arvore.git("ls-files", "-s", "a.sh").split()[0], "100755")

    def entrega_adulterada(self, adulterar):
        self.conflito()
        self.pede_agente()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        self.recolher()
        adulterar(self.saidas / "resolvidos/0")
        self.juntar()

    def test_juntar_recusa_resolucao_que_nao_chegou(self):
        self.entrega_adulterada(Path.unlink)
        self.recusado("arquivo comum", ALVO)

    def test_juntar_recusa_link_entregue(self):
        def trocar(alvo):
            alvo.unlink()
            alvo.symlink_to("/etc/hostname")

        self.entrega_adulterada(trocar)
        self.recusado("arquivo comum", ALVO)

    def test_juntar_recusa_binario_entregue(self):
        self.entrega_adulterada(lambda alvo: alvo.write_bytes(b"\0"))
        self.recusado("binária", ALVO)

    def test_leitura_recusa_pasta_trocada_por_link(self):
        real = self.temp.resolve() / "real"
        real.mkdir()
        (real / "a").write_text("x", encoding="utf-8")
        (self.temp / "atalho").symlink_to(real)
        with self.assertRaisesRegex(arvore.Recusa, "durante a leitura"):
            arvore.ler_arquivo_comum(self.temp / "atalho/a", "a")

    def test_marcador_que_sobrou_e_recusado(self):
        self.conflito()
        self.pede_agente()
        self.concluir()
        self.recusado("marcadores")

    def test_link_no_lugar_do_arquivo_e_recusado(self):
        def trocar():
            Path(ALVO).unlink()
            Path(ALVO).symlink_to("/etc/hostname")

        self.violar(trocar, "scripts/mutar")
        self.recusado("arquivo comum", ALVO)

    def nao_gravavel(self, motivo, arquivo):
        self.assertFalse(self.pede_agente())
        self.recusado(motivo, arquivo)

    def test_lugar_vedado_para_sem_chamar_o_modelo(self):
        for arquivo in ("scripts/freios/limites.json", ".claude/settings.json", ".githooks/pre-commit"):
            with self.subTest(arquivo=arquivo):
                self.setUp()
                self.conflito(arquivo)
                self.nao_gravavel("não pode gravar", arquivo)

    def test_apagado_de_um_lado_para_sem_chamar_o_modelo(self):
        self.divergir({ALVO: "base"}, {ALVO: None}, {ALVO: "main"})
        self.nao_gravavel("não pode gravar", ALVO)

    def test_binario_para_sem_chamar_o_modelo(self):
        self.divergir({"a.bin": b"\0a"}, {"a.bin": b"\0b"}, {"a.bin": b"\0c"})
        self.nao_gravavel("binário", "a.bin")

    def test_o_merge_e_montado_em_job_limpo_e_sem_segredo(self):
        _, partes = jobs("update-branch")
        juntar = partes["juntar"]
        self.assertNotIn("secrets.", juntar)
        self.assertNotIn("claude", juntar.lower())
        self.assertIn("    permissions:\n      contents: read\n", juntar)
        self.assertIn("atualiza_git juntar", juntar)
        self.assertNotIn("git bundle", partes["update-branch"])
        self.assertIn("needs: [liberar, update-branch, juntar]", partes["publish"])

    def test_modo_limpas_nao_chama_o_modelo(self):
        self.conflito()
        os.environ["FABRICA_ATUALIZA"] = "limpas"
        self.nao_gravavel("modo tudo", ALVO)

    def test_merge_limpo_nao_chama_o_modelo(self):
        self.divergir({}, {"pr.txt": "pr"}, {"main.txt": "main"})
        self.assertFalse(self.pede_agente())
        os.chdir(self.origem)
        self.assertEqual(arvore.git("show", "-s", "--format=%P", "HEAD"), self.pais)
        self.assertEqual(self.ler("should_push.txt"), "true")
        self.assertIn("no conflicts", self.ler("comment.md"))

    def test_ramo_ja_atualizado_nao_empurra(self):
        self.divergir({}, {"pr.txt": "pr"}, {"main.txt": "main"})
        os.environ["BASE_SHA"] = arvore.git("-C", str(self.origem), "rev-parse", "HEAD~1")
        self.assertFalse(self.pede_agente())
        self.assertEqual(self.ler("should_push.txt"), "false")
        self.assertIn("up to date", self.ler("comment.md"))

    def test_a_pasta_do_agente_so_tem_a_pr_e_um_git_proprio(self):
        self.conflito()
        self.pede_agente()
        nomes = sorted(p.name for p in self.pasta_do_agente.iterdir())
        self.assertEqual(nomes, [".git", "package.json", "pr"])
        self.assertEqual(self.estado["conflitos"], [ALVO])
        self.assertFalse(self.origem.exists())


if __name__ == "__main__":
    unittest.main()
