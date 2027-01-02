import contextlib
import ctypes
import json
import os
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from scripts.mutar import aqui, processos, python_cosmic, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo
from scripts.mutar.pedido import Pedido

PROGRAMA = """
import json, sys, time
from pathlib import Path

sessao = Path(sys.argv[-1])
if sys.argv[1] == "init":
    sessao.write_text(Path("jobs.json").read_text())
    raise SystemExit
dados = json.loads(sessao.read_text())
for job in dados["jobs"]:
    if job in dados["resultados"]:
        continue
    if job.startswith("morre"):
        raise SystemExit("caiu de proposito")
    if job.startswith("trava-mutado"):
        Path("m.py").write_text("x = 1\\ny = 3\\n")
        Path(".git/mutar-em-teste").write_bytes(Path("m.py").read_bytes())
    if job.startswith("trava"):
        time.sleep(60)
    maior = job.startswith("fraco") and "test_porta" not in Path(sys.argv[-2]).read_text()
    desfecho = "survived" if job.startswith("vivo") or maior else "killed"
    dados["resultados"][job] = [desfecho, "timeout" if job.startswith("lento") else ""]
    sessao.write_text(json.dumps(dados))
"""


class Banco:
    def __init__(self, caminho):
        self.caminho = Path(caminho)

    def ler(self):
        return json.loads(self.caminho.read_text())

    @property
    def work_items(self):
        for numero, job in enumerate(self.ler()["jobs"]):
            mutacao = types.SimpleNamespace(start_pos=(2, 0), end_pos=(2, 1), operator_name="op", occurrence=numero)
            yield types.SimpleNamespace(job_id=job, mutations=[mutacao])

    @property
    def results(self):
        for job, (desfecho, saida) in self.ler()["resultados"].items():
            yield job, types.SimpleNamespace(diff="", output=saida, test_outcome=types.SimpleNamespace(value=desfecho))

    def set_multiple_results(self, jobs, _):
        dados = self.ler()
        dados["resultados"] |= {job: ["pulado", ""] for job in jobs}
        self.caminho.write_text(json.dumps(dados))


@contextlib.contextmanager
def use_db(caminho, _modo):
    yield Banco(caminho)


FALSOS = {
    "cosmic_ray": types.ModuleType("cosmic_ray"),
    "cosmic_ray.work_db": types.SimpleNamespace(
        use_db=use_db, WorkDB=types.SimpleNamespace(Mode=types.SimpleNamespace(open=1))
    ),
    "cosmic_ray.work_item": types.SimpleNamespace(
        WorkResult=lambda **_: None, WorkerOutcome=types.SimpleNamespace(SKIPPED="s")
    ),
}


class Paralelo(Repo):
    def rodar(self, jobs, quantos=3, prazo_s=60, fatia=(0, 1), **outros):
        self.commitar(**outros)
        programa = self.pasta / "cosmic-ray"
        programa.write_text(f"#!{sys.executable}\n{PROGRAMA}")
        programa.chmod(0o755)
        sessao = json.dumps({"jobs": jobs, "resultados": {}})
        self.commitar(
            m="x = 1\n",
            test_m="import unittest\nimport m\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n",
        )
        self.escrever("jobs.json", sessao)
        self.escrever("m.py", "x = 1\ny = 2\n")
        self.avisos = []
        with mock.patch.dict(sys.modules, FALSOS), mock.patch.object(python_cosmic, "_programa", lambda: str(programa)):
            return aqui.rodar(self.raiz, "HEAD", limites=aqui.Limites(prazo_s, quantos, self.avisos.append, fatia))

    def test_fatias_cobrem_todos_uma_vez(self):
        for total, quantas in ((10, 3), (2, 8), (0, 4), (7, 1)):
            partes = python_cosmic.fatias(list(range(total)), quantas)
            self.assertEqual(sorted(job for parte in partes for job in parte), list(range(total)))
            self.assertEqual(len(partes), min(total, quantas))

    def test_cada_mutante_roda_uma_vez_e_morto_por_tempo_conta_a_parte(self):
        dados = self.rodar([f"morto{n}" for n in range(5)] + ["vivo", "lento"])
        self.assertEqual(sorted(m["estado"] for m in dados["mutantes"]), ["morto"] * 6 + ["vivo"])
        self.assertEqual(sum(m.get("por_tempo", False) for m in dados["mutantes"]), 1)
        self.assertIn("1 mortos por tempo", relatorio.texto(dados))
        self.assertIn("andamento: m.py: 7/7 mutantes, 1 vivos", " ".join(self.avisos))

    def test_grupos_de_copias_diferentes_nao_dividem_arquivo_do_cosmic(self):
        usados = []

        def iniciar(_copia, _init, _cfg, sessao):
            Path(sessao).write_text(json.dumps({"jobs": ["a", "b"], "resultados": {}}))

        def motores(tarefas, *_):
            usados.append({caminho for args, _ in tarefas for caminho in args[2:]})
            return [processos.Feito(0, 1, "") for _ in tarefas]

        with (
            mock.patch.dict(sys.modules, FALSOS),
            mock.patch.object(python_cosmic, "_cosmic", iniciar),
            mock.patch.object(processos, "rodar_motores", motores),
        ):
            for grupo in ((0, 1), (2, 3)):
                copias = tuple(self.pasta / f"copia-{n}" for n in grupo)
                python_cosmic.mutar(Pedido(self.raiz, copias[0], "m.py", {2}, "", 3, copias, avisar=lambda _: None))
        self.assertEqual([len(u) for u in usados], [3, 3])
        self.assertEqual(usados[0] & usados[1], set())

    def test_maquina_nao_roda_o_mutante_de_outra(self):
        dados = self.rodar([f"morto{n}" for n in range(6)] + ["trava"], quantos=2, prazo_s=20, fatia=(1, 3))
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"] * 2)
        self.assertEqual(dados["problemas"], [])

    def test_divisao_nao_depende_do_identificador_sorteado(self):
        def spec(vez):
            return types.SimpleNamespace(start_pos=(2, 0), operator_name="op", occurrence=vez)

        banco = mock.Mock()
        with mock.patch.dict(sys.modules, FALSOS):
            um = python_cosmic._so_desta_maquina(banco, {"b": spec(0), "a": spec(1)}, (0, 2))
            outro = python_cosmic._so_desta_maquina(banco, {"c": spec(0), "d": spec(1)}, (1, 2))
        self.assertEqual((um, outro), (["b"], ["d"]))

    def test_so_o_sobrevivente_volta_ao_cosmic_com_os_testes_de_quem_importa(self):
        pela_porta = (
            "import unittest\nimport porta\n\n\nclass T(unittest.TestCase):\n    def test_b(self):\n        pass\n"
        )
        with mock.patch.object(python_cosmic, "_executar", wraps=python_cosmic._executar) as executar:
            dados = self.rodar(["morto", "fraco"], porta="import m\n", test_porta=pela_porta)
        self.assertEqual([chamada.args[-1] for chamada in executar.call_args_list], [["morto", "fraco"], ["fraco"]])
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto", "morto"])
        self.assertIn("andamento: m.py: 1 mutantes em 1 processos", self.avisos)

    def test_segunda_maquina_repete_o_seu_sobrevivente_sem_repartir_de_novo(self):
        teste = "import unittest, porta\nclass T(unittest.TestCase):\n    def test_b(self): porta.m.x\n"
        dados = self.rodar(["trava", "fraco"], fatia=(1, 2), porta="import m\n", test_porta=teste)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual([(m["id"], m["estado"]) for m in dados["mutantes"]], [(["op", 1], "morto")])
        self.assertEqual(dados["arquivos"][0]["repeticao"], {"sobreviventes": 1, "testes": ["test_porta.py"]})

    def test_prazo_estourado_entrega_parcial_reprovado(self):
        inicio = time.monotonic()
        dados = self.rodar(["morto", "trava"], quantos=2, prazo_s=4)
        self.assertLess(time.monotonic() - inicio, 30)
        self.assertEqual(sorted(m["estado"] for m in dados["mutantes"]), ["morto", "nao_rodado"])
        self.assertIn("PARCIAL: prazo interno de 4 s estourado, faltaram 1 mutantes: m.py (1)", dados["problemas"])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)
        self.assertNotIn("APROVADO", relatorio.texto(dados))

    def test_prazo_com_alvo_pendente_preserva_so_o_resultado_concluido(self):
        def mudar(fonte, operador, indice):
            self.assertEqual((fonte, operador, indice), ("x = 1\ny = 2\n", "op", 1))
            return "x = 1\ny = 3\n"

        plugins = types.SimpleNamespace(get_operator=lambda nome: lambda: nome)
        mutating = types.SimpleNamespace(mutate_code=mudar)
        with mock.patch.dict(
            sys.modules,
            {"cosmic_ray.plugins": plugins, "cosmic_ray.mutating": mutating},
        ):
            dados = self.rodar(["morto", "trava-mutado"], quantos=1, prazo_s=7)
        self.assertEqual(
            [m["estado"] for m in dados["mutantes"]],
            ["morto", "nao_rodado"],
            dados["problemas"],
        )
        self.assertIn("PARCIAL: prazo interno", relatorio.texto(dados))
        self.assertNotIn("diverge", relatorio.texto(dados))
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_processo_que_morre_nao_some_calado(self):
        dados = self.rodar(["morre", "morto"], quantos=2)
        self.assertIn("morreu em m.py (código 1):\ncaiu de proposito", " ".join(dados["problemas"]))
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_falham_juntos_roda_com_um_so_e_diz_qual_teste(self):
        self.commitar(m="x = 1\n")
        marca = self.pasta / "em-uso"
        self.escrever(
            "test_m.py",
            (
                "import os, time, unittest\nimport m\n\n\nclass T(unittest.TestCase):\n    def test_pasta_comum(self):\n"
                f"        os.mkdir({str(marca)!r})\n        time.sleep(1)\n        os.rmdir({str(marca)!r})\n"
            ),
        )
        self.escrever("m.py", "x = 2\n")
        usados = []

        def motor(pedido):
            usados.append(len(pedido.copias))
            return 0, []

        dados = aqui.rodar(self.raiz, "HEAD", motor, aqui.Limites(processos=3, avisar=lambda _: None))
        self.assertEqual((usados, dados["problemas"]), ([1], []))
        self.assertIn("test_pasta_comum", " ".join(dados["avisos"]))


class Cortes(Repo):
    def setUp(self):
        super().setUp()
        self.commitar(m="x = 0\n", outro="original")
        self.copias = tuple(self.pasta / f"copia-{i}" for i in range(2))
        for copia in self.copias:
            aqui.copiar(self.raiz, copia)
        self.pendente = "x = 3\n"
        self.alvo = self.copias[1] / "m.py"
        self.marca = self.copias[1] / ".git/mutar-em-teste"

    def cortar(self, codigo=None, fim=0, recuperar=False):
        copia, outra = self.copias
        pedido = Pedido(self.raiz, copia, "m.py", {1}, "", 3, self.copias, fim, self.avisos)
        partes = [(copia, ["outro"]), (outra, ["feito", "pendente"])]
        feitos = [processos.Feito(None, 1, ""), processos.Feito(codigo, 2, "")]
        ficam = {"outro": "x = 1\n", "feito": "x = 2\n", "pendente": self.pendente}
        with (
            mock.patch.object(python_cosmic, "_repartir", return_value=partes),
            mock.patch.object(processos, "rodar_motores", return_value=feitos),
            mock.patch.object(python_cosmic, "_andamento"),
            mock.patch.object(python_cosmic, "_resultados", side_effect=[{}, {"feito": mock.sentinel.morto}]),
            mock.patch.object(python_cosmic, "_recriar", side_effect=lambda _, spec: spec),
        ):
            resultados = python_cosmic._executar(pedido, self.pasta / "sessao", ficam, list(ficam))
        self.assertEqual(resultados, {"feito": mock.sentinel.morto})
        if recuperar:
            self.assertEqual(self.alvo.read_text(), "x = 0\n")
        rodada = aqui.Rodada(self.raiz, self.copias, None, fim, self.avisos)
        aqui._conferir_copias(rodada, "m.py")

    def avisos(self, _):
        pass

    def test_so_recupera_pendente_do_processo_cortado_com_bytes_exatos(self):
        for valor in (1, 2, 4):
            with self.subTest(valor=valor), self.assertRaisesRegex(aqui.CopiaSuja, "copia-1 diverge"):
                self.alvo.write_text(f"x = {valor}\n")
                self.marca.write_bytes(self.alvo.read_bytes())
                self.cortar()
        self.alvo.write_text("x = 3\n")
        with self.assertRaises(aqui.CopiaSuja):
            self.cortar()
        self.marca.write_bytes(self.alvo.read_bytes())
        self.cortar(recuperar=True)

    def test_corte_exato_recupera_tambem_mutacao_menor_que_o_original(self):
        self.pendente = "x = -1\n"
        self.alvo.write_text(self.pendente)
        self.marca.write_bytes(self.alvo.read_bytes())
        with mock.patch.object(time, "monotonic", return_value=5):
            self.cortar(fim=5, recuperar=True)

    def test_divergencia_com_indice_silencioso_ou_marca_menor_e_fatal(self):
        self.alvo.write_text(self.pendente)
        self.marca.write_text("x = 2\n")
        with self.assertRaises(aqui.CopiaSuja):
            self.cortar()
        self.marca.write_bytes(self.alvo.read_bytes())
        aqui.diff.git(self.copias[1], "update-index", "--assume-unchanged", "m.py")
        with self.assertRaises(aqui.CopiaSuja):
            self.cortar()

    def test_arquivo_ignorado_tambem_impede_reposicao(self):
        self.alvo.write_text(self.pendente)
        self.marca.write_bytes(self.alvo.read_bytes())
        (self.copias[1] / ".git/info/exclude").write_text("/resto\n")
        (self.copias[1] / "resto").touch()
        with self.assertRaises(aqui.CopiaSuja):
            self.cortar()

    def test_nao_perdoa_motor_que_saiu_nem_corte_antes_do_prazo_nem_outra_diferenca(self):
        self.alvo.write_text("x = 3\n")
        self.marca.write_bytes(self.alvo.read_bytes())
        for codigo, fim in ((0, 0), (1, 0), (None, float("inf"))):
            with self.subTest(codigo=codigo), self.assertRaises(aqui.CopiaSuja):
                self.cortar(codigo, fim)
        for nome in ("outro.py", "novo"):
            with self.subTest(nome=nome), self.assertRaises(aqui.CopiaSuja):
                (self.copias[1] / nome).write_text("extra")
                self.cortar()


class Processos(Repo):
    NETO = "import subprocess, sys, time\np = subprocess.Popen(['sleep', '60'], start_new_session=True)\nprint(p.pid, flush=True)\n"

    def vivo(self, pid):
        estado = Path(f"/proc/{pid}/stat")
        return estado.exists() and estado.read_text().rsplit(")", 1)[1].split()[0] not in "ZX"

    def test_limite_de_espera_e_comum_e_nao_reinicia_quando_muda_o_filho(self):
        grupos = [["PID 13 (a)"], ["PID 14 (b)"], ["PID 14 (b)"]]
        with (
            mock.patch.object(processos, "_vivos", side_effect=grupos),
            mock.patch.object(time, "monotonic", side_effect=[10, 10.1, 10.59, 10.6]),
            mock.patch.object(time, "sleep") as dormir,
            self.assertRaisesRegex(processos.FalhaDeProcesso, "PID 14"),
        ):
            processos._conferir_descendentes(set())
        self.assertEqual(dormir.call_args_list, [mock.call(0.05), mock.call(0.05)])

    def test_preserva_adocao_de_orfaos_quando_o_chamador_ja_a_ativou(self):
        prctl = ctypes.CDLL(None).prctl
        anterior, depois = ctypes.c_int(), ctypes.c_int()
        self.assertEqual(prctl(37, ctypes.byref(anterior)), 0)
        self.addCleanup(prctl, 36, anterior.value)
        self.assertEqual(prctl(36, 1), 0)
        with mock.patch.object(processos, "rodar", side_effect=OSError("interrompido")), self.assertRaises(OSError):
            processos.rodar_motores([], 0)
        self.assertEqual(prctl(37, ctypes.byref(depois)), 0)
        self.assertEqual(depois.value, 1)

    def test_recolhe_orfao_durante_a_espera_sem_perder_codigos_e_desliga_adocao(self):
        prctl = ctypes.CDLL(None).prctl
        anterior, depois = ctypes.c_int(), ctypes.c_int()
        self.assertEqual(prctl(37, ctypes.byref(anterior)), 0)
        self.addCleanup(prctl, 36, anterior.value)
        self.assertEqual(prctl(36, 0), 0)
        programa = """
import os, subprocess, time
pid = int(subprocess.check_output(["sh", "-c", "sleep 0.1 >/dev/null 2>&1 & echo $!"]))
fim = time.monotonic() + 4
while time.monotonic() < fim:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        raise SystemExit(17)
    time.sleep(0.05)
raise SystemExit(9)
"""
        tarefas = [([sys.executable, "-c", programa], self.pasta), (["sh", "-c", "exit 23"], self.pasta)]
        feitos = processos.rodar_motores(tarefas, time.monotonic() + 10)
        self.assertEqual([f.codigo for f in feitos], [17, 23])
        self.assertEqual(prctl(37, ctypes.byref(depois)), 0)
        self.assertEqual(depois.value, 0)

    def test_nao_recolhe_um_filho_anterior_ao_motor(self):
        import subprocess

        with subprocess.Popen(["sleep", "3"]) as filho:
            try:
                feito = processos.rodar_motores([(["true"], self.pasta)], time.monotonic() + 10, None)
                self.assertEqual(feito[0].codigo, 0)
                self.assertIsNone(filho.poll())
            finally:
                filho.kill()

    def recolher(self, registro):
        if not registro.exists():
            return
        pid, inicio = registro.read_text().split()
        fim = time.monotonic() + 4
        with contextlib.suppress(FileNotFoundError):
            while self.vivo(pid):
                campos = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
                if campos[19] != inicio:
                    return
                self.assertLess(time.monotonic(), fim)
                time.sleep(0.05)
            with contextlib.suppress(ChildProcessError):
                os.waitpid(int(pid), os.WNOHANG)

    def neto_sem_ambiente(self, duracao):
        self.addCleanup(self.recolher, self.pasta / "neto")
        neto = self.NETO.replace("start_new_session=True", "start_new_session=True, env={}")
        return (
            neto.replace("'60'", repr(duracao))
            + """
from pathlib import Path
inicio = Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
Path("neto").write_text(f"{p.pid} {inicio}")
"""
        )

    def test_neto_em_saida_tem_tolerancia_antes_do_diagnostico(self):
        programa = self.neto_sem_ambiente("0.45")
        feitos = processos.rodar_motores([([sys.executable, "-c", programa], self.pasta)], time.monotonic() + 10, None)
        self.assertEqual(feitos[0].codigo, 0)
        self.assertFalse(self.vivo(int(feitos[0].saida)))

    def test_motor_com_neto_vivo_sem_ambiente_nao_autoriza_recuperacao(self):
        programa = self.neto_sem_ambiente("2")
        inicio = time.monotonic()
        with self.assertRaisesRegex(processos.FalhaDeProcesso, "descendente") as erro:
            processos.rodar_motores([([sys.executable, "-c", programa], self.pasta)], time.monotonic() + 10, None)
        registro = self.pasta / "neto"
        self.assertTrue(registro.exists())
        pid = int(registro.read_text().split()[0])
        gasto = time.monotonic() - inicio
        self.assertTrue(self.vivo(pid))
        self.assertIn(f"PID {pid} (sleep)", str(erro.exception))
        self.assertGreaterEqual(gasto, 0.5)

    def test_nenhum_neto_sobra_no_prazo_nem_no_fim(self):
        for resto, prazo_s, codigo in (("time.sleep(60)\n", 2, None), ("", 60, 0)):
            feito = processos.rodar(
                [([sys.executable, "-c", self.NETO + resto], self.pasta)], time.monotonic() + prazo_s
            )[0]
            self.assertEqual(feito.codigo, codigo)
            self.assertFalse(self.vivo(int(feito.saida)))


if __name__ == "__main__":
    unittest.main()
