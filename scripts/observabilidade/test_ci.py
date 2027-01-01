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
