import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.aprender.amostra import LISTAS
from scripts.aprender.test_corpo_pr import COM_CARTAO, HEAD
from scripts.freios.contexto import carregar_json

REPO = Path(__file__).resolve().parents[2]
REAL = "turquesa voa baixo sobre o farol"
CURTA = "girafa lilás"
DA_IA = "o pinguim coleciona selos antigos"
DO_LAVISH = "uma bicicleta verde atravessou nuvens"
DA_MESA = "três marmotas dançam no telhado"
INVENTADO = "conteúdo inventado"
EMAIL_DO_DONO = carregar_json("limites.json")["autoria"]["emails_do_dono"][0]
SEM_GANCHO = ("core.hooksPath=/dev/null",)


class Vazamento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        cls.modelo = Path(pasta.name) / "repo"
        shutil.copytree(REPO / "scripts", cls.modelo / "scripts", ignore=shutil.ignore_patterns("__pycache__", "video"))
        shutil.copytree(REPO / ".githooks", cls.modelo / ".githooks")
        (cls.modelo / "scripts/aprender/nota.md").write_text("base\n", encoding="utf-8")
        identidade = ["-c", "user.name=t", "-c", f"user.email={EMAIL_DO_DONO}", "-c", SEM_GANCHO[0], "-c", "gc.auto=0"]
        for comando in (
            ["init", "-q"],
            ["add", "-A"],
            ["commit", "-q", "-m", "inicio"],
            ["update-ref", "refs/remotes/origin/main", "HEAD"],
        ):
            limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")} | {
                "GIT_CONFIG_NOSYSTEM": "1",
                "HOME": pasta.name,
            }
            subprocess.run(["git", *identidade, *comando], cwd=cls.modelo, env=limpo, check=True)

    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa, self.repo = Path(pasta.name) / "casa", Path(pasta.name) / "repo"
        self.persona = self.casa / "video-dados/persona"
        self.mesa = self.casa / "home-repo/state/crew/_mesa/conversa-do-dono.jsonl"
        self.escrever(self.persona / "bruto/whatsapp.jsonl", [{"texto": REAL}, {"texto": CURTA}])
        self.escrever(self.persona / "bruto/ia.jsonl", [{"texto": DA_IA}])
        self.escrever(self.persona / "bruto/lavish.jsonl", [{"texto": DO_LAVISH}])
        self.escrever(self.mesa, [{"resposta": DA_MESA}])
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": [r"\bberinjela\b"]})
        self.escrever(self.persona / "terceiros.txt", "Sicrana\n")
        shutil.copytree(self.modelo, self.repo)

    def escrever(self, arquivo, dados):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(dados, list):
            dados = "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in dados)
        arquivo.write_text(dados if isinstance(dados, str) else json.dumps(dados), encoding="utf-8")

    def git(self, *args):
        limpo = {nome: valor for nome, valor in os.environ.items() if not nome.startswith("GIT_")}
        limpo["PATH"] = f"{self.casa / 'bin'}{os.pathsep}{limpo['PATH']}"
        limpo |= {"HOME": str(self.casa), "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        nome = ["-c", "user.name=t", "-c", f"user.email={EMAIL_DO_DONO}"]
        return subprocess.run(["git", *nome, *args], cwd=self.repo, env=limpo, capture_output=True, text=True)

    def commitar(self, mensagem, conteudo, onde="scripts/aprender/nota.md", config=()):
        self.escrever(self.repo / onde, conteudo + "\n")
        self.git("add", "-A")
        opcoes = [opcao for par in ("core.hooksPath=.githooks", *config) for opcao in ("-c", par)]
        return self.git(*opcoes, "commit", "-q", "-m", mensagem)

    def recusado(self, feito, trecho):
        self.assertNotEqual(feito.returncode, 0, feito.stderr)
        self.assertIn(trecho, feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def aceito(self, feito, aviso=""):
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn(aviso, feito.stderr)
        self.assertNotIn("Traceback", feito.stderr)

    def test_o_que_sobe_e_conferido_fora_de_aprender_tambem(self):
        self.escrever(self.repo / "scripts/outra/nota.md", REAL + "\n")
        self.git("add", "-A")
        mensagem = self.casa / "mensagem"
        self.escrever(mensagem, "x\n")
        for extra, codigo in (([], 0), (["--tudo-que-sobe"], 1)):
            feito = subprocess.run(
                [sys.executable, "-m", "scripts.aprender.vazamento", *extra, str(mensagem)],
                cwd=self.repo,
                capture_output=True,
                text=True,
                env=os.environ | {"HOME": str(self.casa), "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(feito.returncode, codigo, feito.stderr)

    def conferir_texto(self, texto, *modo):
        mensagem = self.casa / "mensagem"
        self.escrever(mensagem, texto)
        return subprocess.run(
            [sys.executable, "-m", "scripts.aprender.vazamento", "--tudo-que-sobe", *modo, str(mensagem)],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=os.environ | {"HOME": str(self.casa), "PYTHONDONTWRITEBYTECODE": "1"},
        )

    def corpo_da_pr(self):
        head = self.git("rev-parse", "HEAD").stdout.strip()
        return (
            "## Summary\nX\n## Evidence\nY\n## Merge Danger\n**Door:** two-way\n**Blast Radius:** legenda\n"
            "**Atenção:** " + "ALTA\n**Categoria:** conserto\nSem issue\n"
            f"## Prova real\nBLOQUEADA-parcial\nHead: {head}\nApenas o leitor foi exercitado com entradas artificiais."
        )

    def test_so_no_corpo_validado_o_campo_nao_e_fala(self):
        campo = "**Atenção:** " + "ALTA"
        self.escrever(self.mesa, [{"texto": campo}, {"texto": "Prova" + " real"}])
        corpo = self.corpo_da_pr()
        self.recusado(self.conferir_texto(campo), "frase de mensagem real")
        self.recusado(self.conferir_texto(corpo), "frase de mensagem real")
        self.aceito(self.conferir_texto(corpo, "--corpo-pr"))
        self.recusado(self.conferir_texto(campo, "--corpo-pr"), "não conferido: os títulos")
        self.recusado(self.conferir_texto(f"{corpo}\n## {CURTA}", "--corpo-pr"), "não conferido: os títulos")
        self.recusado(self.conferir_texto(corpo, "--corpo-pr", "--corpo-pr"), "nesta ordem")
        for extra in (CURTA, f"### {CURTA}", f'"{campo}"'):
            self.recusado(self.conferir_texto(f"{corpo}\n{extra}", "--corpo-pr"), "frase de mensagem real")
        self.recusado(self.commitar(campo, "x"), "frase de mensagem real")
        self.escrever(self.repo / "nota.md", campo)
        self.git("add", "nota.md")
        self.recusado(self.conferir_texto(corpo, "--corpo-pr"), "nota.md:1: frase de mensagem real")

    def test_campo_continua_passando_pelas_listas(self):
        self.escrever(self.persona / "terceiros.txt", "Alta\n")
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": [r"\balta\b"]})
        feito = self.conferir_texto(self.corpo_da_pr(), "--corpo-pr")
        self.recusado(feito, "nome de terceiro")
        self.recusado(feito, "vocabulário das conversas")

    def test_as_outras_linhas_do_cartao_nao_sao_isentas(self):
        head = self.git("rev-parse", "HEAD").stdout.strip()
        corpo = COM_CARTAO.replace(HEAD, head)
        self.aceito(self.conferir_texto(corpo, "--corpo-pr"))
        com_fala = corpo.replace("quem publica à mão", REAL)
        self.recusado(self.conferir_texto(com_fala, "--corpo-pr"), "frase de mensagem real")

    def test_recusa_frase_nome_e_vocabulario_das_conversas(self):
        for conteudo, tipo in (
            (f"antes {REAL} depois", "frase de mensagem real"),
            (f'x = "{CURTA}"', "frase de mensagem real"),
            ("vi a Sicrana", "nome de terceiro"),
            ("uma berinjela", "vocabulário das conversas"),
        ):
            with self.subTest(tipo=tipo, conteudo=conteudo):
                feito = self.commitar("nota", conteudo)
                self.assertNotEqual(feito.returncode, 0)
                self.assertIn(f"scripts/aprender/nota.md:1: {tipo}", feito.stderr)

    def test_recusa_frase_real_na_mensagem_do_commit(self):
        feito = self.commitar(REAL, "conteúdo inventado")
        self.assertNotEqual(feito.returncode, 0)
        self.assertIn("mensagem do commit:1", feito.stderr)

    def test_texto_inventado_passa(self):
        self.aceito(self.commitar("nota", INVENTADO))

    def test_branch_que_nao_toca_o_codigo_da_voz_nao_e_conferida(self):
        self.aceito(self.commitar("nota", REAL, onde="outro.md"))

    def test_confere_ia_lavish_e_mesa(self):
        for frase in (DA_IA, DO_LAVISH, DA_MESA):
            with self.subTest(frase=frase):
                self.recusado(self.commitar("nota", frase), "frase de mensagem real")

    def test_o_mesmo_gancho_recusa_coautor(self):
        antes = self.git("rev-parse", "HEAD").stdout
        self.assertNotEqual(self.commitar("nota\n\nCo-authored-by: A <a@example.com>", INVENTADO).returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, antes)
        self.aceito(self.commitar("nota", INVENTADO))

    def test_arquivo_privado_que_falta_recusa_dizendo_qual(self):
        for arquivo, trecho in (
            ("terceiros.txt", "falta terceiros.txt"),
            ("bruto/whatsapp.jsonl", "falta bruto/whatsapp.jsonl"),
            ("bruto/ia.jsonl", "falta bruto/ia.jsonl"),
            ("bruto/lavish.jsonl", "falta bruto/lavish.jsonl"),
            ("sensiveis.json", "sensiveis.json sem"),
        ):
            with self.subTest(arquivo=arquivo):
                caminho = self.persona / arquivo
                guardado = caminho.read_bytes()
                caminho.unlink()
                self.recusado(self.commitar("nota", INVENTADO), trecho)
                caminho.write_bytes(guardado)

    def test_lista_vazia_recusa(self):
        self.escrever(self.persona / "terceiros.txt", "\n")
        self.recusado(self.commitar("nota", INVENTADO), "falta terceiros.txt")
        self.escrever(self.persona / "terceiros.txt", "Sicrana\n")
        self.escrever(self.persona / "sensiveis.json", LISTAS | {"das_conversas": []})
        self.recusado(self.commitar("nota", INVENTADO), "sem das_conversas")

    def test_linha_partida_no_acervo_nao_atrapalha(self):
        with open(self.persona / "bruto/ia.jsonl", "a", encoding="utf-8") as arquivo:
            arquivo.write('{"texto": "parti\n')
        self.aceito(self.commitar("nota", INVENTADO))

    def test_mensagem_que_comeca_com_cerquilha_e_conferida(self):
        self.recusado(self.commitar(f"# {REAL}", INVENTADO), "mensagem do commit:1")

    def test_comentario_do_editor_que_o_git_apaga_nao_conta(self):
        editor = self.casa / "editor.sh"
        self.escrever(editor, f"printf 'titulo\\n# {REAL}\\n' > \"$1\"\n")
        self.escrever(self.repo / "scripts/aprender/nota.md", INVENTADO)
        self.git("add", "-A")
        self.aceito(self.git("-c", "core.hooksPath=.githooks", "-c", f"core.editor=sh {editor}", "commit", "-q"))

    def test_sem_origin_main_confere_e_avisa(self):
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.aceito(self.commitar("nota", INVENTADO, onde="outro.md"), "sem origin/main")
        self.recusado(self.commitar("nota", REAL), "frase de mensagem real")

    def test_merge_nao_confere_o_que_veio_do_outro_lado(self):
        self.git("checkout", "-q", "-b", "voz")
        self.commitar("nota", INVENTADO)
        self.git("checkout", "-q", "-b", "principal", "HEAD~1")
        self.commitar("de fora", REAL, onde="scripts/outro.md", config=SEM_GANCHO)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "voz")
        self.assertEqual(self.git("merge", "-q", "--no-commit", "--no-ff", "principal").returncode, 0)
        self.aceito(self.git("-c", "core.hooksPath=.githooks", "commit", "-q", "-m", "junta"))

    def test_juntar_branch_mais_velha_so_confere_o_que_a_main_nao_tem(self):
        self.commitar("de fora", REAL, onde="scripts/outro.md", config=SEM_GANCHO)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "-b", "velha", "HEAD~1")
        self.commitar("nota", INVENTADO, config=SEM_GANCHO)
        self.git("checkout", "-q", "-b", "nova", "origin/main")
        self.assertEqual(self.git("merge", "-q", "--no-commit", "--no-ff", "velha").returncode, 0)
        self.recusado(
            self.commitar("junta", f"{INVENTADO}\n{REAL}"), "scripts/aprender/nota.md:2: frase de mensagem real"
        )
        self.aceito(self.commitar("junta", INVENTADO))

    def branch_antiga(self, conteudo, onde="scripts/outro.md"):
        self.commitar("a main anda", INVENTADO, onde="scripts/aprender/da-main.md", config=SEM_GANCHO)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "-b", "velha", "HEAD~1")
        self.commitar("da velha", conteudo, onde=onde, config=SEM_GANCHO)

    def juntar(self, em, outra):
        self.git("checkout", "-q", *em)
        self.git("merge", "-q", "--no-commit", "--no-ff", outra)

    def test_frase_que_so_existe_no_lado_que_chega_e_recusada(self):
        self.branch_antiga(REAL)
        self.juntar(("-b", "nova", "origin/main"), "velha")
        self.recusado(self.commitar("junta", INVENTADO), "scripts/outro.md:1: frase de mensagem real")

    def test_conflito_resolvido_com_a_linha_que_chega_e_recusado(self):
        self.branch_antiga(REAL, onde="scripts/aprender/da-main.md")
        self.juntar(("-b", "nova", "origin/main"), "velha")
        self.recusado(
            self.commitar("junta", REAL, onde="scripts/aprender/da-main.md"),
            "scripts/aprender/da-main.md:1: frase de mensagem real",
        )

    def test_sem_origin_main_a_juncao_confere_os_dois_lados(self):
        self.branch_antiga(REAL)
        self.juntar(("-b", "nova", "origin/main"), "velha")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.recusado(self.commitar("junta", INVENTADO), "scripts/outro.md:1: frase de mensagem real")

    def test_trazer_a_main_nao_conta_a_mudanca_dela_como_da_branch(self):
        self.branch_antiga(REAL)
        self.juntar(("velha",), "origin/main")
        self.aceito(self.git("-c", "core.hooksPath=.githooks", "commit", "-q", "-m", "junta"))
        self.aceito(self.commitar("segue fora da area", INVENTADO, onde="scripts/outro.md"))

    def branch_ja_commitada(self):
        self.git("checkout", "-q", "-b", "voz")
        self.commitar("c", REAL, config=SEM_GANCHO)
        self.git("checkout", "-q", "-b", "anda", "origin/main")
        self.commitar("a main anda", DA_IA, onde="scripts/aprender/da-main.md", config=SEM_GANCHO)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "voz")

    def test_merge_que_so_traz_a_main_passa(self):
        self.branch_ja_commitada()
        self.aceito(self.git("-c", "core.hooksPath=.githooks", "merge", "-q", "--no-edit", "origin/main"))
        self.assertEqual(self.git("rev-parse", "HEAD^2").stdout, self.git("rev-parse", "origin/main").stdout)

    def test_merge_com_conflito_que_so_traz_a_main_passa(self):
        self.branch_ja_commitada()
        self.commitar("c", INVENTADO, onde="scripts/aprender/da-main.md", config=SEM_GANCHO)
        self.assertNotEqual(self.git("merge", "-q", "origin/main").returncode, 0)
        self.aceito(self.commitar("junta", f"{INVENTADO}\n{DA_IA}", onde="scripts/aprender/da-main.md"))

    def test_vazamento_que_o_merge_traz_sem_conflito_e_recusado(self):
        self.branch_antiga(REAL)
        self.git("checkout", "-q", "-b", "nova", "origin/main")
        self.commitar("area", INVENTADO, config=SEM_GANCHO)
        antes = self.git("rev-parse", "HEAD").stdout
        self.recusado(
            self.git("-c", "core.hooksPath=.githooks", "merge", "-q", "--no-edit", "velha"),
            "scripts/outro.md:1: frase de mensagem real",
        )
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, antes)

    def test_vazamento_escrito_na_resolucao_do_conflito_e_recusado(self):
        self.branch_ja_commitada()
        self.commitar("c", INVENTADO, onde="scripts/aprender/da-main.md", config=SEM_GANCHO)
        self.assertNotEqual(self.git("merge", "-q", "origin/main").returncode, 0)
        feito = self.commitar("junta", DO_LAVISH, onde="scripts/aprender/da-main.md")
        self.recusado(feito, "scripts/aprender/da-main.md:1: frase de mensagem real")
        self.assertNotIn("nota.md", feito.stderr)

    def test_commit_normal_confere_a_linha_que_volta_a_ser_como_na_main(self):
        self.commitar("c", REAL, config=SEM_GANCHO)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.commitar("c", INVENTADO, config=SEM_GANCHO)
        self.escrever(self.repo / "scripts/aprender/outra.md", INVENTADO)
        self.recusado(self.commitar("c", REAL), "scripts/aprender/nota.md:1: frase de mensagem real")

    def test_merge_confere_tudo_quando_a_branch_ainda_nao_tocou_a_area(self):
        self.git("checkout", "-q", "-b", "lado")
        self.commitar("c", INVENTADO, onde="scripts/aprender/do-lado.md", config=SEM_GANCHO)
        self.git("checkout", "-q", "-b", "voz", "origin/main")
        self.aceito(self.commitar("c", REAL, onde="scripts/outro.md"))
        feito = self.git("-c", "core.hooksPath=.githooks", "merge", "-q", "--no-edit", "lado")
        self.recusado(feito, "scripts/outro.md:1: frase de mensagem real")

    def test_o_primeiro_commit_na_area_confere_o_que_a_branch_acumulou(self):
        self.aceito(self.commitar("c", REAL, onde="scripts/outro.md"))
        self.recusado(self.commitar("c", INVENTADO), "scripts/outro.md:1: frase de mensagem real")

    def test_contagem_de_um_digito_nao_e_frase_mas_numero_comprido_e(self):
        self.escrever(
            self.persona / "bruto/ia.jsonl", [{"texto": "gavetas 1, 2, 3, 4"}, {"texto": "ramal 55 11 90000 1234"}]
        )
        self.aceito(self.commitar("c", "parte: [1, 2, 3, 4]"))
        self.recusado(self.commitar("c", "gavetas 1, 2, 3"), "nota.md:1: frase de mensagem real")
        self.recusado(self.commitar("c", "55 11 90000 1234"), "nota.md:1: frase de mensagem real")

    def test_linha_ja_publicada_na_branch_que_chega_continua_recusada(self):
        self.branch_antiga(REAL)
        self.git("update-ref", "refs/remotes/origin/velha", "velha")
        self.juntar(("-b", "nova", "origin/main"), "velha")
        self.recusado(self.commitar("junta", INVENTADO), "scripts/outro.md:1: frase de mensagem real")

    def test_sem_os_dados_privados_passa_dizendo_que_nao_conferiu(self):
        shutil.rmtree(self.persona)
        self.aceito(self.commitar("nota", REAL), "não conferido: sem os dados privados")

    def test_python_ausente_ou_antigo_nao_trava(self):
        falso = self.casa / "bin/python3"
        self.escrever(falso, "#!/bin/sh\nexit 49\n")
        falso.chmod(0o755)
        self.aceito(self.commitar("nota", REAL), "não conferido: sem Python")

    def test_desliga_so_a_trava_com_uma_linha(self):
        desligada = ("aprender.travaVazamento=false",)
        self.aceito(self.commitar("nota", REAL, config=desligada), "não conferido: trava desligada")


if __name__ == "__main__":
    unittest.main()
