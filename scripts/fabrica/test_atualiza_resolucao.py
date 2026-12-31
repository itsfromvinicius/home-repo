import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore

ALVO = "scripts/mutar/equivalentes.json"


class Resolucao(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(os.chdir, Path.cwd())
        self.addCleanup(self.destravar)
        self.origem = self.temp / "workspace/pr"
        self.mesa = self.temp / "runner/mesa"
        self.pr = self.mesa / "pr"
        self.saidas = self.temp / "entrega"
        self.origem.mkdir(parents=True)
        os.chdir(self.origem)
        arvore.git("init", "-q", "-b", "main")
        arvore.git("config", "user.name", "Teste")
        arvore.git("config", "user.email", "teste@example.org")
        self.commit({"inicio.txt": "inicial"})

    def destravar(self):
        for pasta, _, arquivos in os.walk(self.temp):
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
        os.chdir(self.origem)
        self.estado = json.loads(self.rodar("preparar"))
        os.chdir(self.temp)
        return self.estado is not None

    def concluir(self):
        os.chdir(self.temp)
        self.rodar("devolver", self.estado)
        self.rodar("concluir", self.estado)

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
        os.chdir(self.origem)
        self.assertEqual(self.ler("should_push.txt"), "true")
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

    def violar(self, violacao):
        self.conflito()
        self.pede_agente()
        self.destravar()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        os.chdir(self.pr)
        violacao()
        self.concluir()

    def test_mudar_arquivo_fora_do_conflito_e_recusado(self):
        self.violar(lambda: Path("inicio.txt").write_text("trocado\n", encoding="utf-8"))
        self.recusado("fora do conflito", "inicio.txt")
        os.chdir(self.origem)
        self.assertEqual(arvore.git("rev-parse", "HEAD"), self.pais.split()[0])

    def test_arquivo_novo_e_recusado(self):
        self.violar(lambda: Path("novo.txt").write_text("x\n", encoding="utf-8"))
        self.recusado("fora do conflito", "novo.txt")

    def test_mudanca_posta_no_indice_e_recusada(self):
        def preparar_fora():
            Path("inicio.txt").write_text("trocado\n", encoding="utf-8")
            arvore.git("add", "inicio.txt")

        self.violar(preparar_fora)
        self.recusado("índice")

    def test_commit_do_agente_e_recusado(self):
        def commitar():
            arvore.git("add", ALVO)
            arvore.git("commit", "-qm", "sozinho")

        self.violar(commitar)
        self.recusado("commit ou o merge")

    def test_marcador_que_sobrou_e_recusado(self):
        self.conflito()
        self.pede_agente()
        self.concluir()
        self.recusado("marcadores")

    def test_link_no_lugar_do_arquivo_e_recusado(self):
        def trocar():
            Path(ALVO).unlink()
            Path(ALVO).symlink_to("/etc/hostname")

        self.violar(trocar)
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

    def test_a_mesa_so_tem_a_pr_e_um_git_proprio(self):
        self.conflito()
        self.pede_agente()
        self.assertEqual(sorted(p.name for p in self.mesa.iterdir()), [".git", "package.json", "pr"])
        self.assertEqual(self.estado["conflitos"], [ALVO])
        self.assertFalse(self.origem.exists())


if __name__ == "__main__":
    unittest.main()
