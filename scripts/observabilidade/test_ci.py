import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.observabilidade import ci

RODADAS = json.loads(Path(__file__).with_name("test_ci_rodadas.json").read_text(encoding="utf-8"))
PASTA = None


def setUpModule():
    global PASTA
    temporaria = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temporaria.cleanup)
    PASTA = Path(temporaria.name)
    for nome, rodada in RODADAS.items():
        (PASTA / f"{nome}.json").write_text(json.dumps(rodada), encoding="utf-8")


def arquivos(*nomes):
    return [PASTA / f"{nome}.json" for nome in nomes]


def resumo(*nomes):
    return ci.resumir(ci.ler(arquivos(*nomes)))


class Relatorio(unittest.TestCase):
    def test_mediana_pior_caso_e_espera(self):
        testes = resumo("normal", "lenta")["jobs"]["Testes"]
        self.assertEqual(testes["duracao"], dict(n=2, ausentes=0, mediana=150, pior=200))
        self.assertEqual(testes["espera"], dict(n=2, ausentes=0, mediana=20, pior=30))
        self.assertEqual(testes["passos"]["Rodar"]["duracao"], dict(n=2, ausentes=0, mediana=115, pior=150))

    def test_passo_sem_horario_e_ausente_e_nao_zero(self):
        passos = resumo("normal", "lenta")["jobs"]["Testes"]["passos"]
        self.assertEqual(passos["Sem horário"]["duracao"], dict(n=0, ausentes=2, mediana=None, pior=None))
        self.assertEqual(passos["Instantâneo"]["duracao"], dict(n=1, ausentes=1, mediana=0, pior=0))

    def test_job_e_passo_pulados_nao_contam(self):
        dados = resumo("normal", "lenta")
        pulado = dados["jobs"]["Publicar"]
        self.assertEqual(pulado["pulados"], 2)
        self.assertEqual(pulado["duracao"], dict(n=0, ausentes=0, mediana=None, pior=None))
        self.assertEqual(pulado["espera"], dict(n=0, ausentes=0, mediana=None, pior=None))
        opcional = dados["jobs"]["Testes"]["passos"]["Opcional"]
        self.assertEqual((opcional["pulados"], opcional["duracao"]["n"]), (2, 0))

    def test_job_mais_longo_segura_o_total_mesmo_sem_terminar_por_ultimo(self):
        dados = resumo("normal", "lenta")
        self.assertEqual(dados["segura"], {"Testes": 2})
        self.assertEqual(dados["sem_segura"], 0)

    def test_rodada_cancelada_fica_fora_com_ou_sem_conclusao(self):
        esperado = resumo("normal", "lenta")
        for cancelada in ("cancelada", "cancelada_so_jobs"):
            dados = resumo("normal", "lenta", cancelada)
            self.assertEqual((dados["rodadas"], dados["canceladas"]), (2, 1))
            self.assertEqual(dados["jobs"], esperado["jobs"])
            self.assertEqual(dados["segura"], esperado["segura"])

    def test_job_sem_fim_impede_apontar_quem_segura(self):
        dados = resumo("andando")
        self.assertEqual((dados["segura"], dados["sem_segura"]), ({}, 1))
        self.assertEqual(dados["jobs"]["Testes"]["duracao"], dict(n=0, ausentes=1, mediana=None, pior=None))

    def test_nova_tentativa_mede_espera_desde_o_proprio_inicio(self):
        jobs = resumo("nova_tentativa")["jobs"]
        self.assertEqual(jobs["Testes"]["espera"]["mediana"], 7)
        self.assertEqual(jobs["Regras"]["espera"], dict(n=0, ausentes=1, mediana=None, pior=None))

    def test_passos_de_nome_repetido_ficam_separados(self):
        passos = resumo("nova_tentativa")["jobs"]["Testes"]["passos"]
        self.assertEqual(passos["Rodar"]["duracao"]["mediana"], 10)
        self.assertEqual(passos["Rodar (2)"]["duracao"]["mediana"], 20)

    def test_sem_inicio_da_rodada_so_a_primeira_tentativa_usa_a_criacao(self):
        job = dict(name="J", startedAt="2026-12-01T10:00:09Z", completedAt="2026-12-01T10:00:10Z")
        rodada = dict(jobs=[job], createdAt="2026-12-01T10:00:00Z")
        casos = (({}, 9), ({"attempt": 1}, 9), ({"attempt": 0}, None), ({"attempt": 2}, None))
        for extra, espera in casos:
            with self.subTest(extra=extra):
                self.assertEqual(ci.resumir([rodada | extra])["jobs"]["J"]["espera"]["mediana"], espera)

    def test_job_cancelado_em_rodada_que_nao_foi_cancelada_nao_conta_tempo(self):
        horario = dict(startedAt="2026-12-01T10:00:00Z", completedAt="2026-12-01T10:00:09Z")
        jobs = [dict(name="J", conclusion="cancelled", **horario)]
        dados = ci.resumir([dict(jobs=jobs, conclusion="failure")] * 2)
        self.assertEqual((dados["rodadas"], dados["canceladas"]), (2, 0))
        self.assertEqual((dados["jobs"]["J"]["cancelados"], dados["jobs"]["J"]["duracao"]["n"]), (2, 0))
        self.assertIn("| J | ausente | ausente | ausente | ausente | 0 medidas, 2 cancelados |", ci.relatorio(dados))

    def test_rodada_sem_conclusao_so_e_cancelada_se_algum_job_foi(self):
        for conclusao, canceladas in (("success", 0), ("failure", 0), ("skipped", 0), ("cancelled", 1)):
            with self.subTest(conclusao=conclusao):
                rodada = dict(jobs=[dict(name="J", conclusion=conclusao)])
                self.assertEqual(ci.resumir([rodada])["canceladas"], canceladas)

    def test_empate_conta_todos_os_mais_longos(self):
        horario = dict(startedAt="2026-12-01T10:00:00Z", completedAt="2026-12-01T10:00:09Z")
        curto = dict(horario, completedAt="2026-12-01T10:00:01Z")
        jobs = [dict(name="A", **horario), dict(name="B", **horario), dict(name="C", **curto)]
        self.assertEqual(ci.resumir([dict(jobs=jobs)])["segura"], {"A": 1, "B": 1})

    def test_job_pulado_sem_horario_nao_esconde_quem_segura(self):
        medido = dict(name="A", startedAt="2026-12-01T10:00:00Z", completedAt="2026-12-01T10:00:09Z")
        dados = ci.resumir([dict(jobs=[medido, dict(name="B", conclusion="skipped")])])
        self.assertEqual((dados["segura"], dados["sem_segura"]), ({"A": 1}, 0))

    def test_aviso_de_total_ausente_so_quando_falta(self):
        aviso = "falta horário de algum job ou nenhum rodou"
        pulada = ci.resumir([dict(jobs=[dict(name="J", conclusion="skipped")])])
        self.assertIn(f"ausente em 1 de 1: {aviso}", ci.relatorio(pulada))
        self.assertNotIn("falta horário", ci.relatorio(resumo("normal")))
        self.assertIn(f"ausente em 1 de 1: {aviso}", ci.relatorio(resumo("andando")))
        self.assertIn(f"ausente em 0 de 0: {aviso}", ci.relatorio(resumo("cancelada")))

    def test_formato_do_tempo(self):
        for valor, texto in ((0, "0s"), (59, "59s"), (60, "1m00s"), (61, "1m01s"), (150.5, "2m30.5s")):
            with self.subTest(valor=valor):
                self.assertEqual(ci.tempo(valor), texto)

    def test_comando_escreve_relatorio(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            ci.main([str(a) for a in arquivos("normal", "lenta", "cancelada")])
        texto = saida.getvalue()
        self.assertIn("Rodadas medidas: 2. Canceladas, fora das contas: 1.", texto)
        self.assertIn("Testes: o mais longo em 2 de 2", texto)
        self.assertIn("| ↳ Sem horário | ausente | ausente | - | - | 0 medidas, 2 ausentes |", texto)
        self.assertIn("| Publicar | ausente | ausente | ausente | ausente | 0 medidas, 2 pulados |", texto)

    def test_arquivo_sem_jobs_falha_com_aviso(self):
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro), self.assertRaises(SystemExit) as saida:
            ci.main([str(PASTA / "sem_jobs.json")])
        self.assertEqual(saida.exception.code, 1)
        self.assertIn("sem_jobs.json", erro.getvalue())


if __name__ == "__main__":
    unittest.main()
