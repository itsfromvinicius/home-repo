import io
import json
import os
import shutil
import stat
import subprocess
import sys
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
        self.assertEqual(self.rodar("recolher", self.estado), "")

    def juntar(self):
        if not self.resolucao.exists():
            self.saidas.rename(self.resolucao)
        os.environ["RESOLUCAO"] = str(self.resolucao)
        os.chdir(self.limpo)
        self.assertEqual(self.rodar("juntar"), "")
        os.chdir(self.temp)

    def ler(self, nome):
        return (self.saidas / nome).read_text(encoding="utf-8")

    def recusado(self, *trechos):
        self.assertEqual(self.ler("should_push.txt"), "false")
        for trecho in trechos:
            self.assertIn(trecho, self.ler("comment.md"))

    def quebra_fora_do_conflito(self, outro="usa.py"):
        self.divergir({"a.py": "0", outro: "velho"}, {"a.py": "pr", outro: "pr"}, {"a.py": "main"})
        self.pede_agente()
        (self.pr / "a.py").write_text("pr e main\n", encoding="utf-8")

    def test_arquivo_da_pr_sem_conflito_aceita_o_ajuste_da_juncao(self):
        self.quebra_fora_do_conflito()
        (self.pr / "usa.py").write_text("ajustado\n", encoding="utf-8")
        self.concluir()
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        os.chdir(self.limpo)
        self.assertEqual(arvore.git("show", "HEAD:usa.py"), "ajustado")
        self.assertEqual(arvore.git("status", "--porcelain"), "")
        head, base = self.pais.split()
        self.assertEqual(arvore.ajustes_extras(head, base, "HEAD"), ["usa.py"])

    def test_juncao_sem_ajuste_nao_tem_extra(self):
        self.quebra_fora_do_conflito()
        self.concluir()
        os.chdir(self.limpo)
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        self.assertEqual(arvore.ajustes_extras(*self.pais.split(), "HEAD"), [])

    def test_arquivo_intocado_com_fim_de_linha_convertido_nao_vira_ajuste(self):
        self.commit({".gitattributes": "*.bat text eol=crlf"})
        self.quebra_fora_do_conflito("usa.bat")
        self.assertEqual((self.pr / "usa.bat").read_bytes(), b"pr\r\n")
        self.concluir()
        os.chdir(self.limpo)
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        self.assertEqual(arvore.ajustes_extras(*self.pais.split(), "HEAD"), [])

    def test_so_arquivo_gravavel_que_a_pr_mudou_e_ajustavel(self):
        comum = {"a.py": "0", "sai.py": "0", "scripts/freios/x.py": "0", "so_main.py": "0"}
        na_pr = {"a.py": "pr", "sai.py": None, "scripts/freios/x.py": "pr", "b.bin": b"\0", "novo.py": "pr"}
        self.divergir(comum, na_pr, {"a.py": "main", "so_main.py": "main"})
        self.pede_agente()
        self.assertEqual(self.estado["ajustaveis"], ["novo.py"])

    def test_arquivo_so_da_main_ou_dos_freios_segue_travado(self):
        for nome in ("so_main.py", "scripts/freios/x.py"):
            with self.subTest(nome=nome):
                self.setUp()
                na_pr = {"a.py": "pr"} | ({nome: "pr"} if "freios" in nome else {})
                self.divergir({"a.py": "0", nome: "velho"}, na_pr, {"a.py": "main", "m.txt": "main"})
                self.pede_agente()
                (self.pr / "a.py").write_text("pr e main\n", encoding="utf-8")
                self.destravar(self.pr)
                (self.pr / nome).write_text("trocado\n", encoding="utf-8")
                self.concluir()
                self.recusado("fora do conflito", nome)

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
            ".antes": lambda: Path(".antes").mkdir(),
            "scripts/mutar/.git": lambda: Path("scripts/mutar/.git").mkdir(),
        }
        for nome, violacao in casos.items():
            with self.subTest(nome=nome):
                self.setUp()
                abrir = {"outro.txt": [], "scripts/mutar/.git": ["scripts/mutar"]}.get(nome, ["."])
                self.violar(violacao, *abrir)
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

    def test_modo_reduzido_do_arquivo_em_conflito_e_recusado(self):
        self.violar(lambda: Path(ALVO).chmod(0o600))
        self.recusado("modo do arquivo", ALVO)

    def test_trava_tira_so_a_escrita(self):
        pasta = self.temp / "travada"
        pasta.mkdir()
        (pasta / "a").write_text("x", encoding="utf-8")
        (pasta / "a").chmod(0o777)
        arvore.travar(str(pasta))
        self.assertEqual(stat.S_IMODE((pasta / "a").stat().st_mode), 0o555)

    def test_leitura_nao_segue_link_nem_pasta_trocada(self):
        raiz = self.temp.resolve()
        for real, atalho in (("real", "atalho"), ("a_real", "z_atalho")):
            (raiz / real).mkdir()
            (raiz / real / "a").write_text("x", encoding="utf-8")
            (raiz / atalho).symlink_to(raiz / real)
            with self.subTest(atalho=atalho), self.assertRaisesRegex(arvore.Recusa, "durante a leitura"):
                arvore.ler_arquivo_comum(raiz / atalho / "a", "a")
        (raiz / "link").symlink_to(raiz / "real/a")
        with patch.object(Path, "is_symlink", return_value=False), self.assertRaises(OSError):
            arvore.ler_arquivo_comum(raiz / "link", "a")

    def test_juntar_so_publica_com_o_sim_exato(self):
        self.conflito()
        self.pede_agente()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        self.recolher()
        (self.saidas / "should_push.txt").write_text("truex", encoding="utf-8")
        self.juntar()
        self.assertEqual(self.ler("should_push.txt"), "false")

    def test_pasta_de_saida_e_criada_com_as_de_cima(self):
        self.conflito()
        self.pede_agente()
        os.environ["OUTPUT_DIR"] = str(self.temp / "nova/saida")
        self.rodar("recolher", self.estado)
        self.assertEqual((self.temp / "nova/saida/resolvidos/0").read_text(encoding="utf-8")[:7], "<<<<<<<")

    def test_ramo_que_andou_e_recusado(self):
        self.conflito()
        for sha in ("0" * 40, "f" * 40):
            with self.subTest(sha=sha):
                os.environ["HEAD_SHA"] = sha
                self.assertFalse(self.pede_agente())
                self.recusado("andou")

    def test_modo_desconhecido_nao_chama_o_modelo(self):
        self.conflito()
        os.environ["FABRICA_ATUALIZA"] = "zzz"
        self.nao_gravavel("modo tudo", ALVO)

    def test_comando_do_workflow_responde_no_terminal(self):
        self.divergir({}, {"pr.txt": "pr"}, {"main.txt": "main"})
        feito = subprocess.run(
            [sys.executable, "-P", "-m", "scripts.fabrica.atualiza_git", "preparar"],
            cwd=self.origem,
            env={**os.environ, "PYTHONPATH": str(Path(arvore.__file__).parents[2])},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(feito.stdout, "null\n")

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
        self.assertIn(f"(`{os.environ['BASE_SHA'][:7]}`)", self.ler("comment.md"))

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
