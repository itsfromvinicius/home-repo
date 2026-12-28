import io
import json
import os
import shlex
import shutil
import stat
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts import crew_agy
from scripts.crew_pasta import pasta_temporaria
from scripts.test_crew import CrewCase


class AbreAbaDoAgy(CrewCase):
    def spawn(self, model):
        args = types.SimpleNamespace(
            repo="Test",
            task="job",
            type=None,
            model=model,
            request="do it",
            request_file=None,
            done="done",
            context=None,
            host="local",
            start_timeout=5,
            prompt_timeout=10,
            dry_run=False,
        )
        return self.crew.cmd_spawn(args)

    def pane_run(self, step, *args):
        self.herdr.launched[args[2]] = args[3]
        self.herdr.write_state(args[2], "working", 0)
        return {}

    def test_agy_model_opens_the_wrapper_with_the_request_in_a_file(self):
        self.herdr.handlers[("pane", "run")] = self.pane_run
        result = self.spawn("agy/gemini-4-neon-medium")
        launched = self.herdr.launched[result["pane"]]
        self.assertIn("crew_agy.py", launched)
        self.assertIn("--modelo gemini-4-neon-medium", launched)
        self.assertNotIn("pi --session-id", launched)
        pedido = os.path.join(os.path.dirname(result["state_file"]), "pedido.md")
        texto = self.crew.file_text(pedido)
        self.assertIn("do it", texto)
        regra = next(linha for linha in self.crew.BRIEF.splitlines() if linha.startswith("O que mudou para"))
        self.assertEqual(texto.count(regra), 1)
        argv = shlex.split(launched)
        self.assertEqual(argv[argv.index("--pedido") + 1], self.crew.posix(pedido))
        self.assertTrue(texto.rstrip().endswith(regra))

    def test_other_models_still_open_pi(self):
        result = self.spawn("opus")
        self.assertIn("pi --session-id", self.herdr.launched[result["pane"]])

    def test_an_agy_pane_is_not_flagged_as_a_lost_pi(self):
        self.add_worker(agent="agy", model="agy/gemini-helium-medium")
        self.watch()
        self.assertNotIn("not_pi", [e["kind"] for e in self.events()])


class AgyFalso(unittest.TestCase):
    def setUp(self):
        self.tmp = pasta_temporaria(self, "crew-agy-")
        casa = os.path.join(self.tmp, "casa")
        os.makedirs(os.path.join(casa, "bin"))
        self.contador = os.path.join(self.tmp, "n")
        self.agy = os.path.join(casa, "bin", "agy")
        contas = crew_agy.agy_contas
        self.addCleanup(setattr, contas, "CONTAS", contas.CONTAS)
        contas.CONTAS = (casa, casa + "2")
        os.symlink(casa, casa + "2", target_is_directory=True)
        estado = patch.dict(os.environ, CREW_STATE_DIR=self.tmp)
        estado.start()
        self.addCleanup(estado.stop)

    def ler(self, pasta, nome):
        with open(os.path.join(pasta, nome), encoding="utf-8") as f:
            return f.read()

    def roda(self, respostas, atraso=0, escritas=()):
        self.pasta = pasta = os.path.join(self.tmp, "w")
        os.makedirs(pasta, exist_ok=True)
        relatorio = shlex.quote(os.path.join(pasta, "report.md"))
        corpo = "".join(
            "if [ $n = %d ]; then printf '%%s\\n' %s > %s; fi\n" % (i + 1, shlex.quote(t), relatorio)
            for i, t in enumerate(escritas)
            if t
        )
        corpo += "".join("if [ $n = %d ]; then echo '%s'; fi\n" % (i + 1, r) for i, r in enumerate(respostas))
        if os.path.exists(self.contador):
            os.remove(self.contador)
        with open(self.agy, "w") as f:
            f.write(
                "#!/bin/sh\nn=$(($(cat %s 2>/dev/null || echo 0)+1)); echo $n > %s\nsleep %s\n%s"
                % (self.contador, self.contador, atraso, corpo)
            )
        os.chmod(self.agy, os.stat(self.agy).st_mode | stat.S_IEXEC)
        self.codigo = crew_agy.main(
            [
                "--estado",
                os.path.join(pasta, "state.json"),
                "--pasta",
                pasta,
                "--worktree",
                self.tmp,
                "--modelo",
                "m",
                "--pedido",
                "p.md",
            ]
        )
        return pasta

    def guardados(self):
        nomes = sorted(n for n in os.listdir(self.pasta) if n.startswith("report-worker-"))
        return [self.ler(self.pasta, n) for n in nomes]

    def antigo(self, texto):
        pasta = os.path.join(self.tmp, "w")
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, "report.md"), "w", encoding="utf-8") as f:
            f.write(texto)
        crew_agy.estado(os.path.join(pasta, "state.json"), "idle", 1)


class RodaOAgy(AgyFalso):
    def test_final_answer_becomes_the_report_and_state_goes_idle(self):
        pasta = self.roda(['{"event":"result","result":{"response":"feito"}}'])
        self.assertEqual(self.ler(pasta, "report.md"), "feito")
        estado = json.loads(self.ler(pasta, "state.json"))
        self.assertEqual((estado["state"], estado["turns"], estado["pid"]), ("idle", 1, None))
        self.assertIn("result", self.ler(pasta, "saida.jsonl"))

    def test_troca_por_cota(self):
        erro = (
            'AGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): Individual quota reached. Resets in 58h18m39s.","error_code":429}\n'
            '{"event":"result","result":{"status":"ERROR","error":"Individual quota reached. Resets in 58h18m39s","response":"parcial"}}'
        )
        pasta = self.roda([erro, '{"event":"result","result":{"status":"SUCCESS","response":"ok"}}'])
        self.assertEqual(self.ler(pasta, "report.md"), "ok")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "agy-1.reset")))

    def test_erro_de_rede_nao_troca_por_429_na_resposta(self):
        resposta = "Implementei a troca no 429 (Resets in 95h0m0s)"
        pasta = self.roda(
            [
                json.dumps(
                    {
                        "event": "result",
                        "result": {"status": "ERROR", "error": "connection reset by peer", "response": resposta},
                    }
                )
            ]
        )
        self.assertEqual(self.ler(pasta, "report.md"), resposta)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "agy-1.reset")))

    def test_linha_solteira_nao_e_erro_de_cota(self):
        pasta = self.roda(
            ['tentativa recebeu 429\n{"event":"result","result":{"status":"ERROR","error":"falha","response":"pare"}}']
        )
        self.assertEqual(self.ler(pasta, "report.md"), "pare")

    def test_passing_model_error_is_retried(self):
        pasta = self.roda(
            [
                '{"event":"result","result":{"status":"ERROR","response":"invalid model selection"}}',
                '{"event":"result","result":{"response":"ok"}}',
            ]
        )
        self.assertEqual(self.ler(pasta, "report.md"), "ok")

    def test_success_quoting_the_phrase_runs_once(self):
        self.roda(['{"event":"result","result":{"status":"SUCCESS","response":"invalid model selection"}}'] * 3)
        with open(self.contador) as f:
            self.assertEqual(f.read().strip(), "1")

    def test_heartbeat_moves_while_the_agy_is_silent(self):
        crew_agy.BATIDA = 0.05
        self.addCleanup(setattr, crew_agy, "BATIDA", 30)
        batidas = []
        original = crew_agy.estado
        crew_agy.estado = lambda *a, **k: (batidas.append(a[1]), original(*a, **k))
        self.addCleanup(setattr, crew_agy, "estado", original)
        self.roda(['{"event":"result","result":{"response":"ok"}}'], atraso=0.6)
        self.assertGreaterEqual(batidas.count("working"), 4)
        self.assertEqual(batidas[-1], "idle")

    def test_no_result_line_still_leaves_a_report(self):
        pasta = self.roda(['{"event":"x"}'] * 3)
        self.assertIn("saida.jsonl", self.ler(pasta, "report.md"))


RASCUNHO = "rascunho longo\nVeredito: CLEAN"
OK = '{"event":"result","result":{"status":"SUCCESS","response":"feito"}}'


class PreservaODocumentoDoWorker(AgyFalso):
    def conferir_separado(self, pasta, resposta):
        relatorio = self.ler(pasta, "report.md")
        self.assertTrue(relatorio.startswith(resposta), relatorio)
        self.assertNotIn("Veredito", relatorio)
        self.assertEqual(self.guardados(), [RASCUNHO + "\n"])
        (nome,) = [n for n in os.listdir(pasta) if n.startswith("report-worker-")]
        self.assertIn(os.path.join(pasta, nome), relatorio.splitlines())

    def test_sucesso(self):
        self.conferir_separado(self.roda([OK], escritas=[RASCUNHO]), "feito\n\n")
        self.assertEqual(self.codigo, 0)

    def test_falha(self):
        erro = '{"event":"result","result":{"status":"ERROR","error":"falha"}}'
        self.conferir_separado(self.roda([erro], escritas=[RASCUNHO]), "O agy terminou sem")

    def test_resposta_vazia(self):
        vazia = '{"event":"result","result":{"status":"SUCCESS","response":" "}}'
        self.conferir_separado(self.roda([vazia], escritas=[RASCUNHO]), "O agy terminou sem")

    def test_sem_cota_nas_duas_contas(self):
        cota = 'AGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): quota. Resets in 58h0m0s.","error_code":429}'
        self.conferir_separado(self.roda([cota, cota], escritas=[RASCUNHO]), "Gemini sem cota")
        self.assertEqual(self.codigo, 3)

    def test_cada_tentativa_guarda_o_que_escreveu(self):
        ruim = '{"event":"result","result":{"status":"ERROR","response":"invalid model selection"}}'
        self.roda([ruim, OK], escritas=["primeira", "segunda"])
        self.assertEqual(self.guardados(), ["primeira\n", "segunda\n"])

    def test_relatorio_final_anterior_nao_e_documento_do_turno(self):
        self.roda([OK])
        pasta = self.roda([OK])
        self.assertEqual((self.ler(pasta, "report.md"), self.guardados()), ("feito", []))

    def test_relatorio_final_reescrito_com_o_mesmo_tamanho_e_preservado(self):
        self.roda([OK])
        self.roda([OK], escritas=["abcd"])
        self.assertEqual(self.guardados(), ["abcd\n"])
        self.roda([OK.replace("feito", "outro")])
        self.assertEqual(self.ler(self.pasta, "report.md"), "outro")
        antes = len(self.guardados())
        with open(os.path.join(self.pasta, "report.md"), "w", encoding="utf-8") as f:
            f.write("OUTRO")
        self.roda([OK])
        self.assertEqual(len(self.guardados()), antes + 1)
        self.assertIn("OUTRO", self.guardados())

    def test_arquivo_que_o_wrapper_nao_escreveu_e_guardado_antes_de_rodar(self):
        self.antigo(RASCUNHO + "\n")
        self.conferir_separado(self.roda([OK]), "feito")

    def test_estado_ilegivel_nao_impede_o_turno_nem_aprova_o_rascunho(self):
        for conteudo in (b"", b"{", b"\xff"):
            with self.subTest(conteudo=conteudo):
                shutil.rmtree(os.path.join(self.tmp, "w"), ignore_errors=True)
                self.antigo(RASCUNHO + "\n")
                with open(os.path.join(self.tmp, "w", "state.json"), "wb") as f:
                    f.write(conteudo)
                self.conferir_separado(self.roda([OK]), "feito")

    def test_marca_ilegivel_guarda_em_vez_de_sobrescrever(self):
        self.antigo(RASCUNHO + "\n")
        with open(os.path.join(self.tmp, "w", "report.md.sha256"), "wb") as f:
            f.write(b"\xff")
        self.conferir_separado(self.roda([OK]), "feito")

    def test_cita_todos_os_documentos(self):
        ruim = '{"event":"result","result":{"status":"ERROR","response":"invalid model selection"}}'
        pasta = self.roda([ruim, OK], escritas=["primeira", "segunda"])
        nomes = sorted(n for n in os.listdir(pasta) if n.startswith("report-worker-"))
        linhas = self.ler(pasta, "report.md").splitlines()
        self.assertEqual(linhas[-2:], [os.path.join(pasta, n) for n in nomes])

    def test_original_mantido_pela_falha_sobrevive_a_rodada_seguinte(self):
        self.roda([OK])
        with patch.object(crew_agy.os, "rename", side_effect=PermissionError("negado")):
            self.roda([OK], escritas=[RASCUNHO])
            self.assertEqual(self.codigo, 4)
            self.roda([OK])
            self.assertEqual((self.codigo, os.path.exists(self.contador)), (4, False))
        self.assertEqual(self.ler(self.pasta, "report.md"), RASCUNHO + "\n")
        self.conferir_separado(self.roda([OK]), "feito")

    def test_retomada_nao_apaga_o_que_ja_foi_guardado(self):
        self.roda([OK], escritas=["primeiro turno"])
        self.roda([OK], escritas=["segundo turno"])
        self.assertEqual(self.guardados(), ["primeiro turno\n", "segundo turno\n"])

    def test_falha_ao_preservar_nao_destroi_o_original_nem_tenta_de_novo(self):
        ruim = '{"event":"result","result":{"status":"ERROR","response":"invalid model selection"}}'
        tela = io.StringIO()
        with patch.object(crew_agy.os, "rename", side_effect=PermissionError("negado")), redirect_stdout(tela):
            pasta = self.roda([ruim, OK], escritas=[RASCUNHO, "outro"])
        self.assertIn("não consegui preservar", tela.getvalue())
        self.assertNotIn("Veredito", tela.getvalue())
        self.assertEqual(self.ler(pasta, "report.md"), RASCUNHO + "\n")
        self.assertEqual(self.codigo, 4)
        self.assertEqual(self.ler(self.tmp, "n").strip(), "1")
        self.assertEqual(json.loads(self.ler(pasta, "state.json"))["state"], "idle")


if __name__ == "__main__":
    unittest.main()
