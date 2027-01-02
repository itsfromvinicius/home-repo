import json
import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import resolvido
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.fabrica.test_tempo_implementacao import comando

PROVA = "import unittest\n\n\nclass Prova(unittest.TestCase):\n    def test_a(self):\n        {}\n"
GH = '#!/bin/sh\nif [ "$2" = view ]; then echo agent:in-progress; else echo "$*" >> "$LOG"; fi\n'
RELATO_DA_1253 = "Não fiz commit nem abri PR: o defeito já está corrigido nesta branch.\n\n"
CONSERTADO = "from scripts import defeito\n        self.assertEqual(2, defeito.VALOR)"


class Repositorio(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = self.pasta / "repo"
        (self.repo / "scripts").mkdir(parents=True)
        pacote = f"__path__.append({str(RAIZ / 'scripts')!r})\n"
        (self.repo / "scripts/__init__.py").write_text(pacote, encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        for nome, corpo in {
            "solto": "self.assertTrue(True)",
            "errado": "self.fail()",
            "pulado": "self.skipTest('x')",
        }.items():
            (self.repo / f"scripts/test_{nome}.py").write_text(PROVA.format(corpo), encoding="utf-8")
        (self.repo / "scripts/vazio.py").write_text("", encoding="utf-8")
        self.escrever("scripts/defeito.py", "VALOR = 1\n")
        self.raiz = self.commit("raiz")
        self.escrever("nota.txt", "nada a ver\n")
        self.alheio = self.commit("sem relação")
        self.escrever("scripts/defeito.py", "VALOR = 2\n")
        self.escrever("scripts/test_certo.py", PROVA.format(CONSERTADO))
        self.conserto = self.commit("conserto")
        self.git("checkout", "-q", "-b", "fora")
        self.fora = self.commit("fora da main")
        self.git("checkout", "-q", "main")
        self.commit("depois")
        self.saida = self.pasta / "saida"

    def escrever(self, caminho, texto):
        (self.repo / caminho).write_text(texto, encoding="utf-8")

    def evento(self, corpo):
        arquivo = self.pasta / "evento.json"
        arquivo.write_text(json.dumps({"issue": {"body": corpo}}), encoding="utf-8")
        return str(arquivo)

    def git(self, *args):
        autor = ("-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "core.hooksPath=/dev/null")
        return subprocess.check_output(["git", *autor, *args], cwd=self.repo, text=True).strip()

    def commit(self, texto):
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", texto)
        return self.git("rev-parse", "HEAD")

    def rodar(self, script, **extras):
        self.saida.write_text("")
        env = {"PATH": os.environ["PATH"], "RAIZ": str(RAIZ), "GITHUB_OUTPUT": str(self.saida), **extras}
        feito = subprocess.run(
            ["bash", "-e", "-c", script.replace("/var/lib/fabrica-base", str(RAIZ))],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        linhas = (linha.partition("=") for linha in self.saida.read_text().splitlines())
        return feito.returncode, {nome: valor for nome, _, valor in linhas}


class Conferencia(Repositorio):
    def declarar(self, arquivo=None, comando="declarar"):
        self.saida.write_text("")
        if arquivo is not None:
            (self.pasta / "relato.txt").write_bytes(arquivo)
        with mock.patch.dict(os.environ, RUNNER_TEMP=str(self.pasta), GITHUB_OUTPUT=str(self.saida)):
            return resolvido.main(comando), self.saida.read_text()

    def relato(self, tamanho):
        dita = f"Já resolvido: {self.conserto}\nTeste: scripts.test_certo\n".encode()
        return dita + b"x" * (tamanho - len(dita))

    def test_declara_ate_o_limite_de_tamanho(self):
        codigo, dito = self.declarar(self.relato(16000))
        self.assertEqual((0, f"ja_na_main={self.conserto} scripts.test_certo\n"), (codigo, dito))
        self.assertEqual((1, ""), self.declarar(self.relato(16001)))

    def test_relato_ilegivel_ou_que_nao_e_arquivo_comum_nao_declara(self):
        self.assertEqual((1, ""), self.declarar())
        self.assertEqual((1, ""), self.declarar(b"\xff"))
        relato = self.pasta / "relato.txt"
        outro = self.pasta / "outro.txt"
        outro.write_bytes(self.relato(200))
        relato.unlink()
        relato.symlink_to(outro)
        self.assertEqual((1, ""), self.declarar())

    def test_outro_comando_nao_declara(self):
        with (
            mock.patch.dict(os.environ, RESOLVIDO="", GH_REPO="a/b"),
            mock.patch.object(resolvido, "print", create=True),
        ):
            codigo, dito = self.declarar(self.relato(200), "publicar")
        self.assertEqual(1, codigo)
        self.assertNotIn("ja_na_main", dito)

    def test_carregar_com_outro_nome_nao_executa(self):
        self.assertIn("main", runpy.run_path(resolvido.__file__, run_name="Importado"))

    def conferir(self, dita, corpo="", evento=None):
        ambiente = dict(GITHUB_OUTPUT=str(self.saida), RESOLVIDO=dita, GH_REPO="a/b")
        ambiente["GITHUB_EVENT_PATH"] = self.evento(corpo) if evento is None else evento
        with (
            mock.patch.dict(os.environ, ambiente),
            mock.patch.object(resolvido, "print", create=True),
        ):
            anterior = Path.cwd()
            os.chdir(self.repo)
            self.saida.write_text("")
            try:
                return resolvido.main("conferir"), self.saida.read_text()
            finally:
                os.chdir(anterior)

    def test_prova_com_commit_curto_na_main_e_teste_que_passa(self):
        codigo, dito = self.conferir(f"{self.conserto[:8]} scripts.test_certo")
        self.assertEqual(0, codigo, dito)
        self.assertTrue(dito.startswith("prova="))
        self.assertIn(f"https://github.com/a/b/commit/{self.conserto}", dito)
        self.assertIn("1 passaram", dito)

    def recusa(self, dita, motivo, corpo=""):
        codigo, dito = self.conferir(dita, corpo)
        self.assertEqual(1, codigo, dito)
        self.assertTrue(dito.startswith("falta="), dito)
        self.assertIn(motivo, dito)

    def test_commit_raiz_com_teste_que_passa_nao_prova(self):
        self.recusa(f"{self.raiz} scripts.test_solto", f"o commit `{self.raiz[:8]}` não tem commit anterior")

    def test_teste_em_pasta_que_o_commit_ainda_nao_tinha(self):
        (self.repo / "scripts/novo/fundo").mkdir(parents=True)
        self.escrever("scripts/novo/fundo/test_certo.py", PROVA.format(CONSERTADO))
        self.commit("pasta nova")
        codigo, dito = self.conferir(f"{self.conserto} scripts.novo.fundo.test_certo")
        self.assertEqual(0, codigo, dito)

    def test_commit_sem_relacao_nao_prova(self):
        curto = f"`{self.alheio[:8]}`"
        self.recusa(f"{self.alheio} scripts.test_solto", f"passa também sem o commit {curto}")
        self.recusa(f"{self.alheio} scripts.test_certo", f"não passa no commit {curto}")
        fora_do_onde = f"o commit {curto} não altera"
        self.recusa(f"{self.alheio} scripts.test_certo", fora_do_onde, "Onde: scripts/defeito.py:1")
        self.recusa(f"{self.git('rev-parse', 'HEAD')} scripts.test_certo", "passa também sem o commit")

    def test_o_commit_precisa_mudar_o_arquivo_do_onde(self):
        dita = f"{self.conserto} scripts.test_certo"
        codigo, dito = self.conferir(dita, "PR: x\r\nOnde: ./scripts/defeito.py:1\r\n")
        self.assertEqual(0, codigo, dito)
        self.recusa(dita, "não altera o arquivo do `Onde:`", "Onde: scripts/vazio.py:1")
        self.recusa(dita, "não altera o arquivo do `Onde:`", "Onde: scripts/test_certo.py:1")

    def test_evento_sem_issue_confere_so_o_teste(self):
        sem = self.pasta / "sem.json"
        sem.write_text('{"schedule": "x"}', encoding="utf-8")
        for evento in (str(sem), ""):
            with self.subTest(evento):
                codigo, dito = self.conferir(f"{self.conserto} scripts.test_certo", evento=evento)
                self.assertEqual(0, codigo, dito)

    def test_teste_criado_ou_ampliado_depois_do_conserto_ainda_prova(self):
        novo = PROVA.format(CONSERTADO)
        self.escrever("scripts/test_tardio.py", novo)
        self.escrever("scripts/test_certo.py", novo + "\n    def test_b(self):\n        from scripts import futuro\n")
        self.escrever("scripts/futuro.py", "")
        self.commit("testes depois")
        for teste in ("test_tardio", "test_tardio.Prova", "test_certo", "test_certo.Prova.test_a"):
            with self.subTest(teste):
                codigo, dito = self.conferir(f"{self.conserto} scripts.{teste}")
                self.assertEqual(0, codigo, dito)
                self.assertIn("falha sem o commit", dito)

    def test_teste_que_ja_existia_e_so_cobriu_o_conserto_depois_ainda_prova(self):
        self.escrever("scripts/defeito.py", "VALOR = 2\nOUTRO = 2\n")
        conserto = self.commit("só o conserto")
        cobre = "from scripts import defeito\n        self.assertEqual(2, defeito.OUTRO)"
        self.escrever("scripts/test_solto.py", PROVA.format(cobre))
        self.commit("teste em outro commit")
        codigo, dito = self.conferir(f"{conserto} scripts.test_solto", "Onde: scripts/defeito.py:2")
        self.assertEqual(0, codigo, dito)
        self.recusa(f"{self.conserto} scripts.test_solto", "passa também sem o commit")

    def test_um_so_prazo_vale_para_todas_as_rodadas(self):
        prazos = []
        rodar = subprocess.run

        def anotar(comando, **opcoes):
            if "unittest" in comando:
                prazos.append(opcoes["timeout"])
            return rodar(comando, **opcoes)

        with mock.patch.object(resolvido.subprocess, "run", anotar):
            self.conferir(f"{self.conserto} scripts.test_certo")
        self.assertEqual(3, len(prazos))
        self.assertEqual(sorted(set(prazos), reverse=True), prazos)
        self.assertLessEqual(prazos[0], 180)
        self.assertGreater(prazos[0], 170)

    def test_sem_prova_diz_o_que_falta(self):
        casos = {
            f"{self.fora} scripts.test_certo": "não está na main",
            f"{'0' * 40} scripts.test_certo": "não está na main",
            "--help scripts.test_certo": "commit válido",
            "": "commit válido",
            self.conserto: "falta dizer qual teste",
            f"{self.conserto} scripts.test_certo -h": "falta dizer qual teste",
            f"{self.conserto} scripts.test_errado": "não passa",
            f"{self.conserto} scripts.test_sumiu": "não passa",
            f"{self.conserto} scripts.test_pulado": "não passa",
            f"{self.conserto} scripts.vazio": "não passa",
            f"{self.conserto} scripts.test_certo scripts.test_errado": "não passa",
            f"{self.conserto} scripts.test_classe_pulada": "não passa",
            f"{self.conserto} scripts.test_sai_calado": "não passa",
        }
        pulo = "@classmethod\n    def setUpClass(cls):\n        raise unittest.SkipTest('x')\n\n    def test_a"
        classe = PROVA.format("pass").replace("def test_a", pulo)
        (self.repo / "scripts/test_classe_pulada.py").write_text(classe, encoding="utf-8")
        (self.repo / "scripts/test_sai_calado.py").write_text("import os\n\nos._exit(0)\n", encoding="utf-8")
        for dita, motivo in casos.items():
            with self.subTest(dita):
                codigo, dito = self.conferir(dita)
                self.assertEqual(1, codigo)
                self.assertTrue(dito.startswith("falta="))
                self.assertIn(motivo, dito)

    def test_o_teste_da_prova_nao_ve_as_variaveis_do_github(self):
        limpo = "self.assertEqual([], [n for n in __import__('os').environ if n.startswith('GITHUB_')])"
        self.escrever("scripts/test_limpo.py", PROVA.format(f"{CONSERTADO}\n        {limpo}"))
        self.commit("limpo")
        codigo, dito = self.conferir(f"{self.conserto} scripts.test_limpo")
        self.assertEqual(0, codigo, dito)

    def test_o_prazo_da_prova_sao_tres_minutos(self):
        rodar = subprocess.run

        def estourar(comando, **opcoes):
            if "unittest" in comando:
                raise subprocess.TimeoutExpired(comando, opcoes["timeout"])
            return rodar(comando, **opcoes)

        with mock.patch.object(resolvido.subprocess, "run", estourar):
            self.assertIn("não terminou em 180 s", self.conferir(f"{self.conserto} scripts.test_certo")[1])

    def test_teste_que_nao_termina_e_falta(self):
        (self.repo / "scripts/test_lento.py").write_text(PROVA.format("import time; time.sleep(60)"))
        with mock.patch.object(resolvido, "PRAZO", 1):
            self.assertIn("não terminou", self.conferir(f"{self.conserto} scripts.test_lento")[1])


class Fluxo(Repositorio):
    def depois_do_agente(self, relato, sujeira=False):
        temp = self.pasta / "temp"
        temp.mkdir(exist_ok=True)
        (temp / "relato.txt").write_text(relato, encoding="utf-8")
        if sujeira:
            (self.repo / "solto.txt").write_text("x")
        copia = (
            'git() { if [ "$1" = archive ]; then tar -c -C "$RAIZ" scripts/__init__.py scripts/fabrica scripts/freios; '
        )
        copia += 'else command git "$@"; fi; }\n'
        base = self.git("rev-parse", "HEAD")
        script = copia + comando("implement", "Check the agent committed")
        return self.rodar(script, BASE=base, GITHUB_SHA=base, RUNNER_TEMP=str(temp))

    def finalizar(self, relato, dita, corpo=""):
        gh = self.pasta / "gh"
        gh.write_text(GH)
        gh.chmod(0o700)
        log = self.pasta / "log"
        log.unlink(missing_ok=True)
        script = comando("finish", "Check that main already has the fix")
        codigo, provas = self.rodar(script, RESOLVIDO=dita, GH_REPO="a/b", GITHUB_EVENT_PATH=self.evento(corpo))
        env = dict(PATH=f"{self.pasta}:{os.environ['PATH']}", LOG=str(log), ISSUE_NUMBER="1253", RUN_URL="url")
        env.update(JOB_STATUS="failure" if codigo else "success", RELATO=relato)
        env.update(PROVA=provas.get("prova", ""), FALTA=provas.get("falta", ""))
        for passo in ("Transition ticket", "Report back on the ticket"):
            feito, _ = self.rodar(comando("finish", passo), **env)
            self.assertEqual(0, feito)
        return log.read_text()

    def test_a_prova_cita_o_commit_do_repo_de_trabalho(self):
        script = comando("finish", "Check that main already has the fix")
        dita = f"{self.conserto} scripts.test_certo"
        for pedido, esperado in (({"REPO_DE_TRABALHO": "a/c"}, "a/c"), ({}, "a/b")):
            _, provas = self.rodar(script, RESOLVIDO=dita, GH_REPO="a/b", GITHUB_REPOSITORY="a/b", **pedido)
            self.assertIn(f"https://github.com/{esperado}/commit/{self.conserto}", provas.get("prova", ""))

    def test_1253_fecha_com_a_prova_e_nao_bloqueia(self):
        texto = RELATO_DA_1253 + f"Já resolvido: {self.conserto}\nTeste: scripts.test_certo\n"
        codigo, saidas = self.depois_do_agente(texto)
        self.assertEqual(0, codigo)
        feito = self.finalizar(saidas["relato"], saidas["ja_na_main"])
        self.assertIn("issue close 1253 --reason completed", feito)
        self.assertIn(self.conserto, feito)
        self.assertNotIn("agent:blocked", feito)

    def test_1253_sem_prova_continua_parada_com_o_que_falta(self):
        texto = RELATO_DA_1253 + f"Já resolvido: {self.fora}\nTeste: scripts.test_certo\n"
        codigo, saidas = self.depois_do_agente(texto)
        self.assertEqual(0, codigo)
        feito = self.finalizar(saidas["relato"], saidas["ja_na_main"])
        self.assertIn("--add-label agent:blocked", feito)
        self.assertIn("não está na main", feito)
        self.assertIn(RELATO_DA_1253.strip(), feito)
        self.assertNotIn("issue close", feito)

    def test_1327_commit_fora_do_onde_deixa_a_issue_parada(self):
        texto = RELATO_DA_1253 + f"Já resolvido: {self.conserto}\nTeste: scripts.test_certo\n"
        _, saidas = self.depois_do_agente(texto)
        feito = self.finalizar(saidas["relato"], saidas["ja_na_main"], "Onde: scripts/vazio.py:1")
        self.assertIn("--add-label agent:blocked", feito)
        self.assertNotIn("issue close", feito)

    def test_sem_declaracao_ou_com_mudanca_solta_segue_falha(self):
        dita = f"Já resolvido: {self.conserto}\nTeste: scripts.test_certo\n"
        for texto, sujeira in (
            (RELATO_DA_1253, False),
            (dita + "ghp_" + "x" * 40, False),
            (dita + f"Já resolvido: {self.fora}", False),
            ("nota: " + dita, False),
            (dita, True),
        ):
            with self.subTest(texto=texto[:20], sujeira=sujeira):
                codigo, saidas = self.depois_do_agente(texto, sujeira)
                self.assertEqual(1, codigo)
                self.assertNotIn("ja_na_main", saidas)

    def test_ligacoes_do_fluxo(self):
        partes = jobs("implement")[1]
        self.assertIn("resolvido: ${{ steps.commits.outputs.ja_na_main }}", partes["implement"])
        self.assertEqual(3, partes["implement"].count("if: steps.commits.outputs.ja_na_main == ''"))
        self.assertIn("if: needs.implement.outputs.resolvido == ''", partes["publish"])
        conferencia, resto = partes["finish"].split("- name: Transition ticket")
        self.assertNotIn("FACTORY_PAT", conferencia)
        estado = (
            "needs.implement.outputs.resolvido && steps.resolvido.outcome != 'success' && 'failure' || env.JOB_STATUS"
        )
        self.assertEqual(2, resto.count(estado))

    def test_o_pedido_ao_agente_usa_a_forma_que_a_fabrica_le(self):
        prompt = (RAIZ / ".sandcastle/agent-workflows/implement/prompt.md").read_text(encoding="utf-8")
        linhas = [parte for parte in prompt.split("`") if parte.startswith(("Já resolvido:", "Teste:"))]
        texto = "\n".join(linhas).replace("<commit>", self.conserto).replace("<module>", "test_certo")
        self.assertEqual(f"{self.conserto} scripts.test_certo", resolvido.declaracao(texto))


if __name__ == "__main__":
    unittest.main()
