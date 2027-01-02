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

    def entregue(self, caminho):
        os.chdir(self.limpo)
        return arvore.git("show", f"HEAD:{caminho}")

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

    def test_funcao_que_a_main_moveu_recebe_a_mudanca_da_pr_no_arquivo_novo(self):
        antigo = "def decidir():\n    return 1\n\n\ndef outra():\n    return 0"
        self.divergir(
            {"passo.py": antigo},
            {"passo.py": antigo.replace("return 1", "return 2")},
            {"passo.py": "def outra():\n    return 0", "escolha.py": "def decidir():\n    return 1"},
        )
        self.assertTrue(self.pede_agente())
        (self.pr / "passo.py").write_text("def outra():\n    return 0\n", encoding="utf-8")
        (self.pr / "escolha.py").write_text("def decidir():\n    return 2\n", encoding="utf-8")
        self.saidas.mkdir(exist_ok=True)
        motivos = [{"file": "escolha.py", "reason": "a main moveu a função"}]
        (self.saidas / "motivos.json").write_text(json.dumps(motivos), encoding="utf-8")
        self.concluir()
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        self.assertIn("- `escolha.py`: a main moveu a função", self.ler("comment.md"))
        self.assertEqual(self.entregue("escolha.py"), "def decidir():\n    return 2")

    def test_muda_cria_move_e_apaga_em_qualquer_pasta(self):
        comum = {"a.py": "0", ".github/a.yml": "v", "scripts/freios/x.py": "v", "AGENTS.md": "v", "sai.py": "v"}
        self.divergir(comum, {"a.py": "pr"}, {"a.py": "main"})
        self.pede_agente()
        (self.pr / "a.py").write_text("pr e main\n", encoding="utf-8")
        for nome in (".github/a.yml", "scripts/freios/x.py", "AGENTS.md"):
            (self.pr / nome).write_text("ajustado\n", encoding="utf-8")
        (self.pr / "nova").mkdir()
        (self.pr / "sai.py").rename(self.pr / "nova/entra.py")
        self.concluir()
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        self.assertIn("`sai.py`: o agente não disse o motivo", self.ler("comment.md"))
        for nome in (".github/a.yml", "scripts/freios/x.py", "AGENTS.md"):
            self.assertEqual(self.entregue(nome), "ajustado")
        nomes = arvore.git("ls-files").split()
        self.assertIn("nova/entra.py", nomes)
        self.assertNotIn("sai.py", nomes)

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
    def test_so_o_git_fica_travado(self):
        self.conflito()
        self.pede_agente()
        for nome in ("outro.txt", "novo.txt", "scripts/novo.py"):
            (self.pr / nome).write_text("x", encoding="utf-8")
        for nome in (".git/index", ".git/novo"):
            with self.subTest(nome=nome), self.assertRaises(PermissionError):
                (self.pr / nome).write_text("x", encoding="utf-8")

    def violar(self, violacao):
        self.conflito()
        self.pede_agente()
        (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
        os.chdir(self.pr)
        violacao()
        self.concluir()

    def test_git_aninhado_e_recusado(self):
        self.conflito()
        self.pede_agente()
        (self.pr / "scripts/mutar/.git").mkdir()
        self.saidas.mkdir()
        self.assertEqual(self.rodar("recolher", self.estado), "")
        self.recusado("dentro de `.git/`", "scripts/mutar/.git")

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

    def test_arquivo_em_conflito_pode_ser_apagado(self):
        self.violar(lambda: Path(ALVO).unlink())
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))
        os.chdir(self.limpo)
        self.assertNotIn(ALVO, arvore.git("ls-files").split())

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

    def adulterar_manifesto(self, **item):
        def trocar(alvo):
            manifesto = alvo.parent / "manifesto.json"
            manifesto.write_text(json.dumps([{"tipo": "apagado", **item}]), encoding="utf-8")

        self.entrega_adulterada(trocar)

    def test_escrita_fora_do_repositorio_ou_no_git_e_recusada(self):
        casos = (
            ({"nome": ".git/config"}, "dentro de `.git/`"),
            ({"nome": "a/.GIT/x"}, "dentro de `.git/`"),
            ({"nome": "../fora"}, "fora do repositório"),
            ({"nome": "/etc/hosts"}, "fora do repositório"),
            ({"nome": "l", "tipo": "link", "alvo": "../../x"}, "link para fora"),
            ({"nome": "l", "tipo": "link", "alvo": ".git/config"}, "link para dentro"),
        )
        for item, regra in casos:
            with self.subTest(item=item):
                self.setUp()
                self.adulterar_manifesto(**item)
                self.recusado("barrado pela regra", regra)

    def test_segredo_nao_entra_por_nome_nem_por_conteudo(self):
        chave = "token = 'ghp_" + "a1B2" * 9 + "'"
        casos = ((".env", "X=1"), ("novo.py", chave), ("id_rsa", "x"), ("a.bin", f"\0\n{chave}"))
        for nome, texto in casos:
            with self.subTest(nome=nome):
                self.setUp()
                self.conflito()
                self.pede_agente()
                (self.pr / ALVO).write_text("resolvido\n", encoding="utf-8")
                (self.pr / nome).write_text(texto + "\n", encoding="utf-8")
                self.concluir()
                self.recusado("segredo", nome)

    def test_juntar_recusa_resolucao_que_nao_chegou(self):
        self.entrega_adulterada(Path.unlink)
        self.recusado("arquivo comum", ALVO)

    def test_juntar_recusa_link_entregue(self):
        def trocar(alvo):
            alvo.unlink()
            alvo.symlink_to("/etc/hostname")

        self.entrega_adulterada(trocar)
        self.recusado("arquivo comum", ALVO)

    def test_marcador_que_sobrou_e_recusado(self):
        self.conflito()
        self.pede_agente()
        self.concluir()
        self.recusado(f"`{ALVO}` barrado pela regra", "marcadores")

    def test_link_no_lugar_do_arquivo_para_fora_e_recusado(self):
        def trocar():
            Path(ALVO).unlink()
            Path(ALVO).symlink_to("/etc/hostname")

        self.violar(trocar)
        self.recusado("link para fora", ALVO)

    def nao_gravavel(self, motivo, arquivo):
        self.assertFalse(self.pede_agente())
        self.recusado(motivo, arquivo)

    def test_conflito_em_lugar_antes_vedado_chama_o_agente(self):
        for arquivo in ("scripts/freios/limites.json", ".github/workflows/a.yml", ".githooks/pre-commit"):
            with self.subTest(arquivo=arquivo):
                self.setUp()
                self.conflito(arquivo)
                self.assertTrue(self.pede_agente())

    def test_apagado_de_um_lado_chama_o_agente_e_ele_decide(self):
        self.divergir({ALVO: "base"}, {ALVO: None}, {ALVO: "main"})
        self.assertTrue(self.pede_agente())
        (self.pr / ALVO).unlink()
        self.concluir()
        self.assertEqual(self.ler("should_push.txt"), "true", self.ler("comment.md"))

    def test_o_merge_e_montado_em_job_limpo_e_sem_segredo(self):
        _, partes = jobs("update-branch")
        juntar = partes["juntar"]
        self.assertNotIn("secrets.", juntar)
        self.assertNotIn("claude", juntar.lower())
        self.assertIn("    permissions:\n      contents: read\n", juntar)
        self.assertIn("atualiza_git juntar", juntar)
        self.assertNotIn("git bundle", partes["update-branch"])
        self.assertNotIn("secrets.", partes["prova"])
        self.assertIn("needs: [liberar, update-branch, juntar, prova]", partes["publish"])

    def test_trava_tira_so_a_escrita(self):
        pasta = self.temp / "travada"
        pasta.mkdir()
        (pasta / "a").write_text("x", encoding="utf-8")
        (pasta / "a").chmod(0o777)
        arvore.travar(str(pasta))
        self.assertEqual(stat.S_IMODE((pasta / "a").stat().st_mode), 0o555)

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
