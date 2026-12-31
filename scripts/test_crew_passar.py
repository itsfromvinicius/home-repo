import io
import os
import subprocess
import tarfile
import types
import unittest
from unittest import mock

from scripts import crew, crew_pasta

SKILL = "---\nname: nova\ndescription: Faz algo.\n---\n\n# Nova\n"
WORKFLOW = "name: x\non: push\njobs:\n  a:\n    runs-on: ubuntu-24.04 # maquina\n    # so um passo\n    steps: []\n"


class Passar(unittest.TestCase):
    def setUp(self):
        crew_pasta.ambiente_isolado(self)
        self.passar = crew.module("crew_passar")
        self.base = crew_pasta.pasta_temporaria(self, "crew-passar-")
        crew_pasta.sem_manutencao_do_git(self.base)
        self.raiz = os.path.dirname(os.path.dirname(os.path.abspath(crew.__file__)))

    def por(self, caminho, texto):
        alvo = os.path.join(self.base, caminho)
        os.makedirs(os.path.dirname(alvo), exist_ok=True)
        with open(alvo, "wb") as f:
            f.write(texto if isinstance(texto, bytes) else texto.encode())
        return alvo

    def preparar(self, origem, destino=None):
        return self.passar.preparar(os.path.join(self.base, origem), destino, self.raiz)

    def recusa(self, trecho, *args):
        with self.assertRaises(crew.Fail) as erro:
            self.preparar(*args)
        self.assertIn(trecho, erro.exception.error)

    def test_skill_vai_para_a_pasta_das_skills_com_o_link(self):
        self.por("nova/SKILL.md", SKILL)
        self.por("nova/scripts/a.sh", "#!/bin/sh\n# explica\necho oi # fim\n")
        destino, entrega = self.preparar("nova")
        self.assertEqual(destino, ".agents/skills/nova")
        self.assertEqual(entrega[".agents/skills/nova/scripts/a.sh"][1], b"#!/bin/sh\necho oi\n")
        arvore = os.path.join(self.base, "arvore")
        caminhos = self.passar.escrever(arvore, destino, entrega)
        self.assertIn(".claude/skills/nova", caminhos)
        self.assertEqual(os.readlink(os.path.join(arvore, ".claude/skills/nova")), "../../.agents/skills/nova")
        self.assertTrue(os.access(os.path.join(arvore, destino, "scripts/a.sh"), os.X_OK))

    def test_workflow_entra_desligado_e_sem_comentario(self):
        self.por("robo.yml", WORKFLOW)
        destino, entrega = self.preparar("robo.yml")
        self.assertEqual(destino, ".github/workflows-desligados/robo.yml")
        self.assertNotIn(b"#", entrega[destino][1])
        self.assertIn(b"    runs-on: ubuntu-24.04\n    steps: []\n", entrega[destino][1])
        self.assertIn("entra desligado", self.passar.corpo(destino, entrega, []))

    def test_prova_antes_de_gravar_nao_atesta_o_destino(self):
        corpo = self.passar.corpo("docs/x.md", {"docs/x.md": (b"original", b"limpo")}, [])
        self.assertIn("original e conteúdo preparado", corpo)
        self.assertIn("Falta provar: leitura e uso no destino", corpo)

    def test_documento_troca_so_o_fim_de_linha(self):
        self.por("guia.md", "# Guia\r\n\r\ntexto # nao e comentario\r\n")
        destino, entrega = self.preparar("guia.md")
        self.assertEqual((destino, entrega[destino][1]), ("docs/guia.md", b"# Guia\n\ntexto # nao e comentario\n"))

    def test_recusa_destino_fora_das_tres_pastas(self):
        self.por("guia.md", "# Guia\n")
        self.por("robo.yml", WORKFLOW)
        for destino in (
            "AGENTS.md",
            "docs/../AGENTS.md",
            "docs//x.md",
            "/docs/x.md",
            ".github/workflows/robo.yml",
            "scripts/x.py",
            ".pi/x.md",
        ):
            self.recusa("recusado", "guia.md", destino)
        self.recusa("recusado", "robo.yml", ".github/workflows/robo.yml")
        self.recusa("não combina", "guia.md", ".agents/skills/guia")
        self.recusa("regra de agente", "guia.md", "docs/video/AGENTS.md")

    def test_recusa_atalho_binario_python_comentado_e_tipo_desconhecido(self):
        self.por("nova/SKILL.md", SKILL)
        os.symlink("/etc/hostname", os.path.join(self.base, "nova/segredo"))
        self.recusa("atalho não entra", "nova")
        self.por("bin/SKILL.md", SKILL)
        self.por("bin/a.dat", b"\xff\xfe\x00")
        self.recusa("binário", "bin")
        self.por("cobra/SKILL.md", SKILL)
        self.por("cobra/a.py", "x = 1  # um\n")
        self.recusa("Python", "cobra")
        self.por("solto.txt", "oi\n")
        self.recusa("não sei onde", "solto.txt")

    def test_arquivo_igual_sai_e_diferente_para(self):
        self.por("guia.md", "# Guia\n")
        destino, entrega = self.preparar("guia.md")
        self.por("arvore/docs/guia.md", "# Guia\n")
        arvore = os.path.join(self.base, "arvore")
        self.assertEqual(self.passar.so_o_que_falta(entrega, arvore), {})
        self.por("arvore/docs/guia.md", "# Outro\n")
        with self.assertRaises(crew.Fail) as erro:
            self.passar.so_o_que_falta(entrega, arvore)
        self.assertIn("O dono decide", erro.exception.error)
        self.assertEqual(destino, "docs/guia.md")

    def test_a_frase_e_a_origem_vao_para_o_corpo_sem_a_pasta_pessoal(self):
        self.por("guia.md", "# Guia\n")
        destino, entrega = self.preparar("guia.md")
        origem = "mac:/Users/" + "alguem/Downloads/guia.md"
        rastro = self.passar.rastro(
            types.SimpleNamespace(do_dono="coloca esse <guia>", origem=origem), "2026-12-26T20:30:00+01:00"
        )
        corpo = self.passar.corpo(destino, entrega, rastro)
        self.assertIn("\nFrase: «coloca esse &lt;guia&gt;»\n", corpo)
        self.assertIn("\nOrigem: mac:~/Downloads/guia.md\n", corpo)
        self.assertIn(self.passar.soma(b"# Guia\n"), corpo)
        self.assertNotIn("Entrega do dono", self.passar.corpo(destino, entrega, []))

    def pedido(self, **mudancas):
        return types.SimpleNamespace(
            **{"origem": "mac:~/guia.md", "destino": None, "dry_run": False, "do_dono": "pode por", **mudancas}
        )

    def test_worker_nao_passa_e_frase_sem_maquina_dele_nao_vale(self):
        for pedido, ambiente, trecho in (
            (self.pedido(), {"CREW_AGENT_NAME": "w"}, "é o chief"),
            (self.pedido(origem="/tmp/x.md"), {}, "máquina dele"),
            (self.pedido(do_dono=" "), {}, "faltou a frase"),
        ):
            with self.subTest(trecho), mock.patch.dict(os.environ, ambiente), self.assertRaises(crew.Fail) as erro:
                self.passar.passar(pedido)
            self.assertIn(trecho, erro.exception.error)

    def clone(self):
        clone, remoto = os.path.join(self.base, "clone"), os.path.join(self.base, "remoto.git")
        os.makedirs(os.path.join(clone, "scripts"))
        for comando in (
            ["init", "-q", "--bare", "-b", "main", remoto],
            ["init", "-q", "-b", "main", clone],
            ["-C", clone, "commit", "-q", "--allow-empty", "-m", "x"],
            ["-C", clone, "remote", "add", "origin", remoto],
            ["-C", clone, "push", "-q", "origin", "main"],
        ):
            subprocess.run(["git", *comando], check=True, capture_output=True)
        return clone

    def abrir(self, pedidos, *entregas):
        identidade = {
            "GIT_%s_%s" % (quem, o): v
            for quem in ("AUTHOR", "COMMITTER")
            for o, v in (("NAME", "a"), ("EMAIL", "a@example.com"))
        }
        verdadeiro, fila = self.passar.rodar, []

        def rodar(argv, cwd, entrada=None):
            if argv[0] == "gh":
                pedidos.append(entrada)
                return "https://github.com/dono/repo/pull/1"
            return verdadeiro(argv, cwd, entrada)

        with mock.patch.dict(os.environ, identidade):
            clone = self.clone()
            with (
                mock.patch.object(self.passar, "rodar", rodar),
                mock.patch.object(self.passar, "__file__", os.path.join(clone, "scripts", "crew_passar.py")),
                mock.patch.object(self.passar, "limpar", lambda _caminho, conteudo, _raiz: conteudo),
                mock.patch.object(crew.module("crew_mesclar"), "comando", fila.append),
                mock.patch.object(
                    crew.module("crew_origem"), "pacote", lambda _maquina, _comando: pacote({"guia.md": b"# Guia\n"})
                ),
            ):
                return clone, fila, [self.passar.passar(pedido) for pedido in entregas]

    def test_entrega_do_dono_abre_a_pr_e_entra_na_fila(self):
        corpos = []
        clone, fila, (feito,) = self.abrir(corpos, self.pedido())
        self.assertEqual([(p.alvo, p.sha) for p in fila], [("1", feito["head"])])
        self.assertIn("## Entrega do dono", corpos[0])
        arvores = subprocess.run(
            ["git", "-C", clone, "worktree", "list"], capture_output=True, text=True, check=True
        ).stdout
        self.assertEqual(len(arvores.splitlines()), 1)

    def test_sem_a_frase_a_pr_segue_com_revisor(self):
        corpos = []
        _, fila, (feito,) = self.abrir(corpos, self.pedido(do_dono=None))
        self.assertEqual(fila, [])
        self.assertIn("revisor", feito["next"])
        self.assertNotIn("## Entrega do dono", corpos[0])

    def test_a_mesma_entrega_nao_abre_duas_prs(self):
        with self.assertRaises(crew.Fail) as erro:
            self.abrir([], self.pedido(), self.pedido())
        self.assertIn("já foi passada", erro.exception.error)


def pacote(arquivos):
    memoria = io.BytesIO()
    with tarfile.open(fileobj=memoria, mode="w") as tar:
        for nome, conteudo in arquivos.items():
            membro = tarfile.TarInfo("./" + nome)
            membro.size = len(conteudo)
            tar.addfile(membro, io.BytesIO(conteudo))
    return memoria.getvalue()


class Origem(unittest.TestCase):
    def setUp(self):
        self.origem = crew.module("crew_origem")

    def test_o_caminho_vai_fechado_entre_aspas(self):
        mac = self.origem.comando_do_tar("mac", "~/Baixados; rm x/a'b")
        self.assertIn("""-C "$HOME"'/Baixados; rm x' './a'"'"'b'""", mac)
        self.assertEqual(
            self.origem.comando_do_tar("pc", "~/Downloads/nova"), 'tar -cf - -C "%USERPROFILE%/Downloads" "./nova"'
        )
        for maquina, caminho in (
            ("pc", 'C:/a" & del x'),
            ("pc", "C:/%TEMP%/x"),
            ("mac", "Downloads/x"),
            ("mac", "~/a\nb"),
            ("mac", "~/.."),
        ):
            with self.subTest(caminho), self.assertRaises(crew.Fail):
                self.origem.comando_do_tar(maquina, caminho)

    def test_o_pacote_tira_lixo_do_sistema_e_recusa_atalho_e_fuga(self):
        self.assertEqual(
            self.origem.abrir_pacote(pacote({"nova/a.md": b"x", "nova/.DS_Store": b"y"}), "nova"), {"a.md": b"x"}
        )
        with self.assertRaises(crew.Fail):
            self.origem.abrir_pacote(pacote({"nova/../../fora.md": b"x"}), "nova")
        with self.assertRaises(crew.Fail):
            self.origem.abrir_pacote(pacote({"nova/%d.md" % n: b"x" for n in range(61)}), "nova")


if __name__ == "__main__":
    unittest.main()
