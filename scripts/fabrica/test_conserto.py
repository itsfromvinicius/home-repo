import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from scripts.fabrica import comum, conserto, entrada, falha, porta, veredito
from scripts.fabrica.comum import Recusa
from scripts.fabrica.github_de_ensaio import REPO, GitHub
from scripts.fabrica.test_entrega import FALSO

CORPO = "Conserta x.\n\nDoor: two-way\n\nCloses #1"
ROBO = {"login": "github-actions[bot]", "id": 41898282}


def rodar_git(pasta, *args):
    return subprocess.run(
        ["git", "-C", str(pasta), "-c", "user.name=a", "-c", "user.email=a@b", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class Classe(unittest.TestCase):
    def test_separa_maquina_fila_e_defeito(self):
        casos = (
            ("failure", "Testes", "FAIL: x", "defeito"),
            ("failure", "Testes", "npm error ECONNRESET", "máquina"),
            ("cancelled", "Testes", "", "máquina"),
            ("timed_out", "Testes", "", "máquina"),
            ("failure", "Instalar o ambiente dos testes", "x", "máquina"),
            ("failure", "Freios", "✗ autoria: um (1)", "fila"),
            ("failure", "Freios", "✗ autoria: um (1)\n✗ tamanho: b (1)", "defeito"),
        )
        for conclusao, passo, log, esperada in casos:
            with self.subTest(passo=passo, log=log):
                trabalho = {"conclusion": conclusao, "steps": [{"name": passo, "conclusion": conclusao}]}
                self.assertEqual(falha.classe(trabalho, log), esperada)


class Base(unittest.TestCase):
    def setUp(self):
        temporaria = TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)
        self.casa = self.pasta / "casa"
        self.casa.mkdir()
        rodar_git(self.casa, "init", "-q", "-b", "main")
        self.base = self.mudar({"a.py": "x = 1\n", "test_a.py": "assert 1\n", "limites.json": "{}\n"})
        rodar_git(self.casa, "update-ref", "refs/remotes/origin/main", self.base)
        self.head = self.mudar({"a.py": "x = 2\n"})
        self.github = GitHub()
        self.github.pr(5, self.head, CORPO)
        self.github.prs[5]["title"], self.github.rotulos[5] = "t", ["fabrica:corrigir", "bug"]
        self.empurrados, self.arquivos, self.chamadas = [], [{"filename": "a.py"}], []
        for alvo, nome, troca in (
            (comum, "gh", self.chamar),
            (conserto, "gh", self.chamar),
            (falha, "gh", self.chamar),
            (entrada, "gh", self.chamar),
            (entrada, "paginas", lambda _: self.arquivos),
            (falha, "texto", self.github.texto),
            (conserto, "paginas", self.paginas),
            (conserto.time, "sleep", lambda _: None),
        ):
            um = mock.patch.object(alvo, nome, troca)
            um.start()
            self.addCleanup(um.stop)
        antes = Path.cwd()
        os.chdir(self.casa)
        self.addCleanup(os.chdir, antes)

    def mudar(self, arquivos):
        for nome, texto in arquivos.items():
            (self.casa / nome).write_text(texto, encoding="utf-8")
        rodar_git(self.casa, "add", "-A")
        rodar_git(self.casa, "commit", "-q", "-m", "m")
        return rodar_git(self.casa, "rev-parse", "HEAD")

    def chamar(self, caminho, *args, entrada=None, token=None):
        self.chamadas.append((caminho, entrada))
        if caminho.endswith("/revisar.yml/dispatches"):
            return None
        if token and "/labels" in caminho:
            self.github.rotulos[5] += json.loads(entrada)["labels"]
            return None
        if token:
            self.github.prs[5].update(json.loads(entrada))
            return None
        return self.github(caminho, *args, entrada=entrada)

    def paginas(self, _):
        return [{"body": texto, "user": ROBO} for texto in self.github.comentarios.get(5, [])]

    def ambiente(self, **mais):
        saida = self.pasta / "saida"
        saida.touch()
        return {
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": "9",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_OUTPUT": str(saida),
            "RUNNER_TEMP": str(self.pasta),
            "NUMERO": "5",
            "PRINCIPAL": "main",
            "HEAD": self.head,
            "VEZ": "1",
            "CORPO": porta.marca_do_corpo(CORPO),
            "FABRICA_TOKEN": "t",
            **mais,
        }

    def saiu(self):
        return (self.pasta / "saida").read_text(encoding="utf-8")


class Liberar(Base):
    def test_check_vermelho_leva_o_log_ao_agente(self):
        conserto.liberar(self.ambiente(CORRIDA="500"))
        self.assertIn(f"head={self.head}", self.saiu())
        self.assertIn("FAIL: test_x", (self.pasta / "quebrou.md").read_text(encoding="utf-8"))

    def test_achado_do_revisor_vai_ao_agente(self):
        dado = {
            "veredito": "FINDINGS",
            "risco": "BAIXA",
            "porta": {},
            "achados": [
                {
                    "arquivo": "a.py",
                    "linha": 1,
                    "oque": "soma errada",
                    "repeticao": 3,
                    "perigo": 3,
                    "prova": "2 e 2 dá 5",
                    "seguranca": False,
                },
                {
                    "arquivo": "a.py",
                    "linha": 2,
                    "oque": "nome feio",
                    "repeticao": 3,
                    "perigo": 1,
                    "prova": "linha 2",
                    "seguranca": False,
                },
            ],
        }
        registro = veredito.Registro(self.head, "a", "b", False, "")
        self.github.comentarios[5] = [veredito.marca(dado, registro)]
        conserto.liberar(self.ambiente())
        quebrou = (self.pasta / "quebrou.md").read_text(encoding="utf-8")
        self.assertIn("soma errada", quebrou)
        self.assertNotIn("nome feio", quebrou)

    def test_maquina_nao_gasta_tentativa_nem_agente(self):
        self.github.log = "npm error ECONNRESET"
        conserto.liberar(self.ambiente(CORRIDA="500"))
        self.assertEqual(self.saiu(), "")
        self.assertEqual(self.github.rotulos[5], ["bug", "fabrica:parada"])
        self.assertEqual(conserto.feitos(self.paginas("")), 0)

    def test_teto_do_dia_segura_o_conserto_sem_gastar_tentativa(self):
        self.github.no_dia = 9
        conserto.liberar(self.ambiente(CORRIDA="500", FABRICA_TETO="8"))
        self.assertEqual(self.saiu(), "")
        self.assertEqual(self.github.rotulos[5], ["fabrica:corrigir", "bug"])
        self.assertIn("o teto de 8 execuções por dia acabou", self.github.comentarios[5][-1])
        self.assertEqual(conserto.feitos(self.paginas("")), 0)

    def test_o_conserto_entra_na_conta_do_dia(self):
        self.assertIn("corrigir.yml", entrada.FLUXOS)

    def test_pr_que_mexe_na_fabrica_vai_para_gente(self):
        self.arquivos = [{"filename": ".githooks/pre-commit"}]
        conserto.liberar(self.ambiente(CORRIDA="500"))
        self.assertEqual((self.saiu(), self.github.rotulos[5]), ("", ["bug", "needs-a-human"]))

    def test_na_quarta_vez_chama_gente_com_o_motivo_em_uma_linha(self):
        self.github.comentarios[5] = [f"<!-- fabrica:conserto {'a' * 40} -->"] * 3
        conserto.liberar(self.ambiente(CORRIDA="500"))
        self.assertEqual(self.saiu(), "")
        self.assertEqual(self.github.rotulos[5], ["bug", "needs-a-human"])
        self.assertNotIn("\n", self.github.comentarios[5][-1])

    def test_conserto_contado_so_no_comentario_do_robo(self):
        falso = {"body": f"<!-- fabrica:conserto {'a' * 40} -->", "user": {"login": "outro", "id": 1}}
        self.assertEqual(conserto.feitos([falso]), 0)

    def test_sem_a_etiqueta_nao_comeca(self):
        self.github.rotulos[5] = ["fabrica:dono"]
        with self.assertRaises(Recusa):
            conserto.liberar(self.ambiente())


class Empurrar(Base):
    def agente(self, arquivos):
        novo = self.mudar(arquivos)
        destino = self.pasta / "conserto"
        destino.mkdir()
        rodar_git(self.casa, "bundle", "create", str(destino / "commits.bundle"), "HEAD", f"^{self.head}")
        rodar_git(self.casa, "reset", "-q", "--hard", self.head)
        return novo

    def empurrar(self):
        original = subprocess.run

        def sem_rede(comando, **mais):
            if "push" in comando:
                self.empurrados.append(comando[-1])
                self.github.prs[5]["head"]["sha"] = comando[-1].partition(":")[0]
                return None
            return original(comando, **mais)

        self.github.prs[5]["head"]["ref"] = "pr"
        with mock.patch.object(conserto.subprocess, "run", sem_rede):
            conserto.empurrar(self.ambiente())

    def conferencias(self):
        return [entrada for caminho, entrada in self.chamadas if caminho.endswith("/revisar.yml/dispatches")]

    def test_conserto_de_tela_volta_para_quem_tira_a_foto(self):
        self.agente({"a.css": "a {}\n"})
        self.empurrar()
        self.assertEqual((self.conferencias(), self.github.rotulos[5]), ([], ["bug", "agent:review"]))

    def test_conserto_do_codigo_so_chama_a_conferencia(self):
        novo = self.agente({"a.py": "x = 3\n", "test_novo.py": "assert 1\n"})
        self.empurrar()
        self.assertEqual(self.empurrados, [f"{novo}:refs/heads/pr"])
        self.assertEqual(self.github.rotulos[5], ["bug"])
        self.assertEqual([json.loads(um) for um in self.conferencias()], [{"ref": "main", "inputs": {"numero": "5"}}])
        self.assertEqual(conserto.feitos(self.paginas("")), 1)

    def test_afrouxar_para_e_chama_gente(self):
        for arquivos in ({"test_a.py": "pass\n"}, {"limites.json": '{"a": 9}\n'}, {"a.py": "x = 3  # noqa\n"}):
            with self.subTest(arquivos=arquivos):
                self.agente(arquivos)
                self.empurrar()
                self.assertEqual((self.empurrados, self.github.rotulos[5]), ([], ["bug", "needs-a-human"]))
                self.github.rotulos[5] = ["fabrica:corrigir", "bug"]
                (self.pasta / "conserto/commits.bundle").unlink()
                (self.pasta / "conserto").rmdir()

    def test_o_que_veio_da_main_nao_e_do_agente(self):
        rodar_git(self.casa, "checkout", "-q", self.base)
        principal = self.mudar({"test_a.py": "assert 2\n"})
        rodar_git(self.casa, "checkout", "-q", self.head)
        rodar_git(self.casa, "merge", "-q", "--no-edit", principal)
        novo = self.mudar({"a.py": "x = 3\n"})
        self.assertEqual(conserto.afrouxa(self.head, principal, novo), [])

    def test_mutante_posto_na_lista_de_equivalentes_e_afrouxar(self):
        lista = "scripts/mutar/equivalentes.json"
        (self.casa / lista).parent.mkdir(parents=True)
        head = self.mudar({"a.py": "x = 5\n"})
        novo = self.mudar({lista: '[{"arquivo": "a.py"}]\n'})
        self.assertEqual(conserto.afrouxa(head, self.base, novo), [lista])

    def test_teste_da_pr_apagado_ou_devolvido_a_main_e_afrouxar(self):
        head = self.mudar({"test_a.py": "assert 1\nassert 2\n", "test_novo.py": "assert 3\n"})
        rodar_git(self.casa, "checkout", "-q", self.base, "--", "test_a.py")
        rodar_git(self.casa, "rm", "-q", "-f", "test_novo.py")
        novo = self.mudar({"a.py": "x = 3\n"})
        self.assertEqual(conserto.afrouxa(head, self.base, novo), ["test_a.py", "test_novo.py"])

    def test_sem_commit_diz_o_motivo(self):
        (self.pasta / "conserto").mkdir()
        (self.pasta / "conserto/motivo.md").write_text("o teste está errado", encoding="utf-8")
        self.empurrar()
        self.assertEqual(self.github.rotulos[5], ["bug", "needs-a-human"])
        self.assertIn("o teste está errado", self.github.comentarios[5][-1])

    def test_segredo_no_commit_no_motivo_ou_no_corpo_nao_sai(self):
        self.mudar({"a.py": FALSO + "\n"})
        self.agente({"a.py": "x = 3\n"})
        with self.assertRaisesRegex(Recusa, "token do GitHub") as erro:
            self.empurrar()
        self.assertNotIn(FALSO, str(erro.exception))
        (self.pasta / "conserto/commits.bundle").unlink()
        for nome in ("motivo.md", "corpo.md"):
            texto = self.pasta / "conserto" / nome
            texto.write_text(FALSO, encoding="utf-8")
            with self.subTest(nome=nome), self.assertRaisesRegex(Recusa, "token do GitHub"):
                self.empurrar()
            texto.unlink()
        self.assertEqual(self.empurrados, [])
        self.assertNotIn(FALSO, str(self.github.comentarios))

    def test_so_o_corpo_muda_sem_tocar_nas_linhas_fixas(self):
        (self.pasta / "conserto").mkdir()
        corpo = self.pasta / "conserto/corpo.md"
        corpo.write_text(CORPO.replace("two-way", "one-way"), encoding="utf-8")
        with self.assertRaises(Recusa):
            self.empurrar()
        corpo.write_text(CORPO.replace("Conserta x.", "Conserta y."), encoding="utf-8")
        self.empurrar()
        self.assertIn("Conserta y.", self.github.prs[5]["body"])
        self.assertEqual((self.empurrados, self.github.rotulos[5]), ([], ["bug"]))
        self.assertEqual(len(self.conferencias()), 1)

    def test_branch_que_andou_nao_recebe_nada(self):
        self.agente({"a.py": "x = 3\n"})
        self.github.prs[5]["head"]["sha"] = "f" * 40
        with self.assertRaises(Recusa):
            conserto.empurrar(self.ambiente())


if __name__ == "__main__":
    unittest.main()
