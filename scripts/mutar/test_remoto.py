import json
import re
import unittest
from pathlib import Path
from unittest import mock

from scripts.mutar import __main__ as principal
from scripts.mutar import diff, remoto
from scripts.mutar.apoio_de_teste_mutar import Repo

RODADA = {"databaseId": 7, "status": "completed", "url": "u/7"}


class Envio(Repo):
    def setUp(self):
        super().setUp()
        self.origem = self.pasta / "origem.git"
        diff.git(self.pasta, "init", "-q", "--bare", str(self.origem))
        self.commitar(m="x = 1\n")
        self.escrever(remoto.MOLDE, "base: __BASE__\n")
        self.escrever(".gitignore", "ignorado.py\n")
        for gancho in ("pre-commit", "commit-msg"):
            self.escrever(f".githooks/{gancho}", f"! git grep -q --cached proibido_{gancho[:3]} -- '*.py'\n")
        self.escrever(
            remoto.VAZAMENTO,
            "import subprocess, sys\n"
            "achou = subprocess.run('git grep -q --cached proibido_vaz -- m.py', shell=True).returncode == 0\n"
            "sys.exit(achou and '--tudo-que-sobe' in sys.argv)\n",
        )
        self.commitar()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.publicado = self.git("rev-parse", "HEAD").strip()
        self.git("remote", "add", "origin", str(self.origem))
        for nome, valor in (("user.name", "t"), ("user.email", "t@localhost")):
            self.git("config", nome, valor)
        self.escrever("m.py", "x = 2\n")
        self.escrever("novo.py", "y = 1\n")
        self.git("add", "-N", "novo.py")
        self.escrever("ignorado.py", "z = 1\n")
        self.escrever("anotacao.txt", "privado")
        remendo = mock.patch.object(remoto, "repositorio", lambda _: "dono/repo")
        remendo.start()
        self.addCleanup(remendo.stop)

    def ramos(self):
        return diff.git(self.origem, "branch", "--format=%(refname:short)").split()

    def gh(self, rodada, vistos):
        def chamar(*args):
            vistos.append(args[:2])
            if args[1] == "list":
                ramo = [r for r in self.ramos() if r.startswith("medida/mutar-")][0]
                vistos.append(diff.git(self.origem, "ls-tree", "-r", "--name-only", ramo).split())
                vistos.append(diff.git(self.origem, "show", f"{ramo}:{remoto.WORKFLOW}"))
                return json.dumps([rodada])
            if args[1] == "download":
                Path(args[-1], "mutar.json").write_text('{"ok": 1}', encoding="utf-8")
            return ""

        return chamar

    def test_envia_o_estado_atual_traz_o_relatorio_e_apaga_o_ramo(self):
        antes, vistos = self.git("status", "--porcelain"), []
        avisos = []
        dados = remoto.rodar(self.raiz, self.publicado, remoto.Ganchos(avisos.append, chamar=self.gh(RODADA, vistos)))
        self.assertEqual(dados, {"ok": 1})
        self.assertEqual(
            [c for c in vistos[1] if not c.startswith((".githooks", "scripts/aprender"))],
            [".github/workflows/mutar-remoto.yml", ".gitignore", "m.py", "novo.py", remoto.MOLDE],
        )
        self.assertEqual(vistos[2], f"base: {self.publicado}\n")
        self.assertIn("anotacao.txt", " ".join(avisos))
        self.assertEqual(self.git("status", "--porcelain"), antes)
        self.assertEqual(self.ramos(), [])

    def montar(self, base=None):
        pasta = self.pasta / "envio"
        pasta.mkdir(exist_ok=True)
        return remoto.montar_commit(self.raiz, base or self.publicado, pasta)[0]

    def test_o_workflow_enviado_leva_as_maquinas_e_as_opcoes(self):
        self.escrever(remoto.MOLDE, "fatia: __FATIAS__\nn: __MAQUINAS__ > 1, x/__MAQUINAS__\nrun: __OPCOES__\n")
        for maquinas, fatias in ((1, "[0]"), (3, "[0, 1, 2]")):
            with self.subTest(maquinas=maquinas):
                pasta = self.pasta / f"envio-{maquinas}"
                pasta.mkdir()
                ajustes = remoto.Ajustes("--prazo 9", maquinas)
                commit, _ = remoto.montar_commit(self.raiz, self.publicado, pasta, ajustes)
                self.assertEqual(
                    self.git("show", f"{commit}:{remoto.WORKFLOW}"),
                    f"fatia: {fatias}\nn: {maquinas} > 1, x/{maquinas}\nrun: --prazo 9\n",
                )

    def test_cada_trava_recusa_o_conteudo_solto_e_o_do_commit_local(self):
        for trava in ("proibido_pre", "proibido_com", "proibido_vaz"):
            with self.subTest(trava=trava, onde="solto"):
                self.escrever("m.py", f"{trava} = 1\n")
                with self.assertRaisesRegex(remoto.Falhou, "nada foi enviado"):
                    self.montar()
            with self.subTest(trava=trava, onde="commit local"):
                self.commitar()
                with self.assertRaisesRegex(remoto.Falhou, "nada foi enviado"):
                    self.montar()
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)

    def recusa_sem_a_trava(self, base):
        recusa = f"nada foi enviado.*{re.escape(remoto.VAZAMENTO)}"
        with self.assertRaisesRegex(remoto.Falhou, recusa):
            self.montar(base)
        with self.assertRaisesRegex(remoto.Falhou, recusa):
            remoto.rodar(self.raiz, base, remoto.Ganchos(str, chamar=self.fail))
        self.assertEqual(self.ramos(), [])
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)

    def test_sem_a_trava_de_conversa_na_arvore_nada_sai(self):
        Path(self.raiz, remoto.VAZAMENTO).unlink()
        self.recusa_sem_a_trava(self.publicado)

    def test_base_local_sem_a_trava_de_conversa_nao_sai(self):
        trava = Path(self.raiz, remoto.VAZAMENTO)
        conteudo = trava.read_text(encoding="utf-8")
        trava.unlink()
        self.commitar()
        local = self.git("rev-parse", "HEAD").strip()
        self.escrever(remoto.VAZAMENTO, conteudo)
        self.commitar()
        self.recusa_sem_a_trava(local)

    def test_base_local_com_conteudo_recusado_nao_sai(self):
        self.commitar(m="proibido_pre = 1\n")
        local = self.git("rev-parse", "HEAD").strip()
        self.commitar(m="x = 3\n")
        with self.assertRaisesRegex(remoto.Falhou, "nada foi enviado"):
            self.montar(local)

    def test_commit_local_nao_vai_no_historico(self):
        self.commitar(m="proibido_pre = 1\n")
        self.commitar(m="x = 3\n")
        commit = self.montar()
        self.assertEqual(self.git("log", "--format=%H", f"{commit}^").split()[0], self.publicado)

    def test_codigo_nao_rastreado_recusa_e_pede_git_add(self):
        self.escrever("solto.py", "a = 1\n")
        with self.assertRaisesRegex(remoto.Falhou, "git add -N em: solto.py"):
            self.montar()

    def test_ctrl_c_cancela_a_rodada_e_apaga_o_ramo(self):
        vistos, antes = [], self.git("status", "--porcelain")

        def interrompe(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            remoto.rodar(
                self.raiz,
                self.publicado,
                remoto.Ganchos(str, interrompe, self.gh(RODADA | {"status": "in_progress"}, vistos)),
            )
        self.assertIn(("run", "cancel"), vistos)
        self.assertEqual((self.ramos(), self.git("status", "--porcelain")), ([], antes))

    def test_interrompido_logo_depois_do_push_apaga_o_ramo(self):
        real = diff.git

        def cai_depois_do_push(raiz, *args, **opcoes):
            saida = real(raiz, *args, **opcoes)
            if args[:1] == ("push",) and "--delete" not in args:
                raise KeyboardInterrupt
            return saida

        with mock.patch.object(remoto.diff, "git", cai_depois_do_push), self.assertRaises(KeyboardInterrupt):
            remoto.rodar(self.raiz, self.publicado, remoto.Ganchos(str, chamar=self.fail))
        self.assertEqual(self.ramos(), [])

    def test_falha_ao_cancelar_nao_esconde_o_erro(self):
        avisos = []

        def interrompe(_):
            raise KeyboardInterrupt

        def chamar(*args):
            if "lista" in avisos:
                raise remoto.Falhou("sem rede")
            avisos.append("lista")
            return json.dumps([RODADA | {"status": "queued"}])

        with self.assertRaises(KeyboardInterrupt):
            remoto.rodar(self.raiz, self.publicado, remoto.Ganchos(avisos.append, interrompe, chamar))
        self.assertIn("não consegui cancelar", " ".join(avisos))
        self.assertEqual(self.ramos(), [])

    def test_rodada_sem_relatorio_reprova(self):
        def chamar(*args):
            if args[1] == "download":
                raise remoto.Falhou("sem artefato")
            return json.dumps([RODADA])

        with self.assertRaisesRegex(remoto.Falhou, "sem relatório: u/7"):
            remoto.rodar(self.raiz, self.publicado, remoto.Ganchos(str, chamar=chamar))
        self.assertEqual(self.ramos(), [])

    def test_espera_que_estoura(self):
        with mock.patch.object(remoto, "PRAZO_S", 0), self.assertRaisesRegex(remoto.Falhou, r"não\sterminou"):
            remoto.esperar("d/r", "ramo", chamar=self.fail)


class Guardas(unittest.TestCase):
    def test_dono_e_nome_do_origin(self):
        for url in ("https://github.com/d/r\n", "https://github.com/d/r.git", "git@github.com:d/r.git"):
            with mock.patch.object(remoto.diff, "git", return_value=url):
                self.assertEqual(remoto.repositorio("."), "d/r")
        with mock.patch.object(remoto.diff, "git", return_value="/tmp/x.git"):
            self.assertRaises(remoto.Falhou, remoto.repositorio, ".")

    def test_fatia_invalida_nao_mede(self):
        for valor in ("0/-1", "3/3", "1/0", "um", "1/2/3"):
            args = principal.argumentos(["--aqui", f"--fatia={valor}"])
            with self.subTest(valor=valor), self.assertRaisesRegex(remoto.Falhou, "fatia inválida"):
                principal.executar(".", args, True)

    def test_fora_do_actions_nao_muta(self):
        with self.assertRaisesRegex(remoto.Falhou, "não roda nesta máquina"):
            principal.executar(".", principal.argumentos(["--aqui"]), False)

    def test_sem_codigo_ou_com_problema_nao_vai_ao_actions(self):
        sem_teste = {"arquivo": "a.py", "testes": []}
        casos = (
            ({"problemas": [], "arquivos": []}, {}),
            ({"problemas": ["p"], "arquivos": [sem_teste]}, {"a.py": {1}}),
        )
        for dados, codigo in casos:
            with mock.patch.object(principal.aqui, "planejar", return_value=(dados, codigo)):
                with mock.patch.object(principal.remoto, "rodar", self.fail):
                    self.assertEqual(principal.executar(".", principal.argumentos([]), False), dados)

    def test_parte_com_teste_vai_ao_actions_mesmo_com_outra_sem(self):
        arquivos = [{"arquivo": "a.ts", "testes": []}, {"arquivo": "b.py", "testes": ["test_b.py"]}]
        dados = {"base": "abc", "problemas": ["p"], "arquivos": arquivos}
        with mock.patch.object(principal.aqui, "planejar", return_value=(dados, {"a.ts": {1}, "b.py": {1}})):
            with mock.patch.object(principal.remoto, "rodar", return_value="rodou") as enviar:
                self.assertEqual(principal.executar(".", principal.argumentos([]), False), "rodou")
        enviar.assert_called_once()


if __name__ == "__main__":
    unittest.main()
