import json
import sys
import tempfile
import time
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from scripts.mutar import js_stryker, processos, python_cosmic
from scripts.mutar.pedido import Pedido


def spec(inicio, fim=None):
    return types.SimpleNamespace(start_pos=(inicio, 0), end_pos=(fim or inicio, 1), operator_name="op", occurrence=0)


class Banco:
    def __init__(self, itens):
        self.work_items = [types.SimpleNamespace(job_id=job, mutations=[m]) for job, m in itens.items()]
        self.resultados, self.pulados = {}, []

    def set_multiple_results(self, jobs, _):
        self.pulados += jobs

    @property
    def results(self):
        return self.resultados.items()


class Cosmic(unittest.TestCase):
    def falso(self, banco):
        @contextmanager
        def use_db(*_):
            yield banco

        work_db = types.SimpleNamespace(use_db=use_db, WorkDB=types.SimpleNamespace(Mode=types.SimpleNamespace(open=1)))
        resultado = mock.Mock()
        work_item = types.SimpleNamespace(WorkResult=resultado, WorkerOutcome=types.SimpleNamespace(SKIPPED="s"))
        nomes = {
            "cosmic_ray": types.ModuleType("cosmic_ray"),
            "cosmic_ray.work_db": work_db,
            "cosmic_ray.work_item": work_item,
        }
        return mock.patch.dict(sys.modules, nomes)

    def rodar(self, itens, linhas, resultados):
        banco, chamadas = Banco(itens), []

        def cosmic(_copia, *args):
            chamadas.append(args[0])
            Path(args[2]).touch()

        def rodar(tarefas, *_):
            chamadas.append(tarefas[0][0][1])
            banco.resultados = resultados
            return [processos.Feito(0, 0, "")]

        with (
            tempfile.TemporaryDirectory() as pasta,
            self.falso(banco),
            mock.patch.object(python_cosmic, "_cosmic", cosmic),
            mock.patch.object(processos, "rodar", rodar),
        ):
            saida = python_cosmic.mutar(Pedido(pasta, Path(pasta, "copia"), "x.py", linhas, "teste", 30))
        return saida, banco.pulados, chamadas

    def test_so_roda_o_que_toca_as_linhas_mudadas(self):
        diferenca = "--- mutation diff ---\n--- ax.py\n+++ bx.py\n@@ -2 +2 @@\n-    a < b\n+    a <= b"
        morto = types.SimpleNamespace(diff=diferenca, test_outcome=types.SimpleNamespace(value="killed"))
        itens = {"fora": spec(1), "dentro": spec(2), "atravessa": spec(1, 2), "depois": spec(3)}
        (total, mutantes), pulados, chamadas = self.rodar(itens, {2}, {"dentro": morto})
        self.assertEqual((total, sorted(pulados), chamadas), (4, ["depois", "fora"], ["init", "exec"]))
        primeiro = {
            "arquivo": "x.py",
            "id": ["op", 0],
            "linha": 2,
            "operador": "op",
            "codigo": "a < b",
            "mutacao": "a <= b",
            "estado": "morto",
        }
        self.assertEqual(mutantes[0], primeiro)
        self.assertEqual(mutantes[1]["estado"], "nao_rodado")

    def test_identifica_ocorrencias_do_mesmo_operador_na_mesma_linha(self):
        segunda = spec(2)
        segunda.occurrence = 1
        (_, mutantes), _, _ = self.rodar({"primeira": spec(2), "segunda": segunda}, {2}, {})
        self.assertCountEqual([m["id"] for m in mutantes], [["op", 0], ["op", 1]])

    def test_troca_que_ninguem_escreveria_fica_de_fora(self):
        fora = (
            "ReplaceBinaryOperator_Add_BitOr",
            "ReplaceBinaryOperator_Sub_LShift",
            "ExceptionReplacer",
            "ReplaceComparisonOperator_LtE_Is",
            "ReplaceComparisonOperator_Eq_IsNot",
        )
        fica = (
            "ReplaceBinaryOperator_Add_Sub",
            "ReplaceBinaryOperator_BitOr_BitAnd",
            "AddNot",
            "ReplaceComparisonOperator_Is_IsNot",
            "ReplaceComparisonOperator_Lt_LtE",
            "ReplaceComparisonOperator_IsNot_Is",
            "NumberReplacer",
            "ReplaceAndWithOr",
            "ReplaceTrueWithFalse",
        )
        self.assertEqual([n for n in fora if not python_cosmic.ruido(f"core/{n}")], [])
        self.assertEqual([n for n in fica if python_cosmic.ruido(f"core/{n}")], [])

    def test_nao_inicia_motor_no_instante_do_prazo_nem_depois(self):
        for agora in (10, 11):
            with (
                self.subTest(agora=agora),
                tempfile.TemporaryDirectory() as pasta,
                self.falso(Banco({"corte": spec(1)})),
                mock.patch.object(python_cosmic, "_cosmic"),
                mock.patch.object(python_cosmic, "_executar", return_value={}) as executar,
                mock.patch.object(python_cosmic.time, "monotonic", return_value=agora),
            ):
                _, mutantes = python_cosmic.mutar(Pedido(pasta, Path(pasta, "copia"), "x.py", {1}, "teste", 30, fim=10))
                executar.assert_not_called()
                self.assertEqual([m["estado"] for m in mutantes], ["nao_rodado"])

    def test_sem_mutante_na_linha_nao_executa(self):
        (total, mutantes), _, chamadas = self.rodar({"fora": spec(1)}, {9}, {})
        self.assertEqual((total, mutantes, chamadas), (1, [], ["init"]))

    def test_configuracao_cita_o_comando(self):
        texto = python_cosmic.configuracao("a/x.py", 'py -m unittest "t"', 42)
        self.assertIn('module-path = "a/x.py"\ntimeout = 42\n', texto)
        self.assertIn('test-command = "py -m unittest \\"t\\""', texto)


class Stryker(unittest.TestCase):
    relatorio = {
        "files": {
            "a.mjs": {
                "source": "const x = 1\nif (a < b) f()\n",
                "mutants": [
                    {
                        "mutatorName": "Eq",
                        "replacement": "a <= b",
                        "status": "Survived",
                        "location": {"start": {"line": 2, "column": 5}, "end": {"line": 2, "column": 10}},
                    },
                ],
            }
        }
    }

    def test_mutante_de_duas_linhas_guarda_o_intervalo_inteiro(self):
        mutante = self.relatorio["files"]["a.mjs"]["mutants"][0] | {
            "location": {"start": {"line": 2, "column": 5}, "end": {"line": 3, "column": 4}},
        }
        arquivo = {"source": "const x = 1\nif (a <\n  b) f()\n", "mutants": [mutante]}
        resultado = js_stryker.interpretar("a.mjs", {"files": {"a.mjs": arquivo}})
        self.assertEqual([(m["linha"], m["ate"]) for m in resultado], [(2, 3)])

    def test_chama_so_os_intervalos_e_le_o_resultado(self):
        visto = {}

        def rodar(tarefas, *_, **__):
            visto.update(json.loads(Path(tarefas[0][0][2]).read_text(encoding="utf-8")))
            Path(visto["jsonReporter"]["fileName"]).write_text(json.dumps(self.relatorio), encoding="utf-8")
            return [processos.Feito(0, 0, "")]

        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.object(processos, "rodar", rodar),
            mock.patch.object(processos, "rodar_motores", wraps=processos.rodar_motores) as vigia,
        ):
            total, mutantes = js_stryker.mutar(Pedido(pasta, Path(pasta, "c"), "a.mjs", {2, 3, 7}, "node --test", 30))
        vigia.assert_called_once()
        self.assertIs(vigia.call_args.kwargs["capturar"], False)
        self.assertEqual(visto["mutate"], ["a.mjs:2-3", "a.mjs:7-7"])
        self.assertEqual((visto["commandRunner"]["command"], visto["timeoutMS"]), ("node --test", 30000))
        self.assertIsNone(total)
        self.assertEqual((mutantes[0]["mutacao"], mutantes[0]["estado"]), ("if (a <= b) f()", "vivo"))
        self.assertEqual((mutantes[0]["linha"], mutantes[0]["ate"]), (2, 2))

    def contar(self, codigo_da_contagem, resta=9):
        comandos = []

        def rodar(tarefas, *_, **__):
            config = json.loads(Path(tarefas[0][0][2]).read_text(encoding="utf-8"))
            comandos.append(config["commandRunner"]["command"])
            if comandos[-1] != "true":
                return [processos.Feito(None, 5, "")]
            Path(config["jsonReporter"]["fileName"]).write_text(json.dumps(self.relatorio), encoding="utf-8")
            return [processos.Feito(codigo_da_contagem, 1, "")]

        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(processos, "rodar_motores", rodar):
            fim = time.monotonic() + resta
            pedido = Pedido(pasta, Path(pasta, "c"), "a.mjs", {2}, "node --test", 30, fim=fim, avisar=lambda _: None)
            _, mutantes = js_stryker.mutar(pedido)
        return comandos, [m["estado"] for m in mutantes], pedido.problemas

    def test_prazo_cortado_conta_os_mutantes_sem_rodar_os_testes(self):
        for resta, esperados in ((9, ["node --test", "true"]), (-1, ["true"])):
            comandos, estados, problemas = self.contar(0, resta)
            self.assertEqual((comandos, estados, len(problemas)), (esperados, ["nao_rodado"], 1))
            self.assertIn("PARCIAL", problemas[0])

    def test_contagem_que_falha_aparece_nos_problemas(self):
        for codigo in (1, None):
            _, estados, problemas = self.contar(codigo)
            self.assertEqual((estados, problemas[1:]), ([], ["não contei os mutantes de a.mjs"]))


if __name__ == "__main__":
    unittest.main()
