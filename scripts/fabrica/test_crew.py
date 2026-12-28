import unittest
from itertools import product
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada, porta_crew, test_passo
from scripts.fabrica.test_passo import CORPO, HEAD, REPO, VELHO, check, registro

PASTA = "scripts/crew_pasta.py"
CASOS = {
    834: (PASTA, "scripts/test_crew_vigia.py"),
    835: (
        "scripts/crew_decisoes.py",
        "scripts/crew_resposta.py",
        "scripts/test_crew_decisoes_corridas.py",
    ),
    836: (
        "scripts/crew_notas.py",
        "scripts/test_crew_aviso_dono.py",
        "scripts/test_crew_decisoes_recibo.py",
    ),
}


class Crew(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch("scripts.freios.registro_da_pr.categorias_desde", return_value=""))

    def preparar(self, *nomes):
        self.caso = test_passo.Passo()
        self.caso.setUp()
        diff = self.caso.diff
        self.numstat = f"1\t0\t{nomes[0]}\0".encode()

        def simular(comando, **opcoes):
            if "--numstat" not in comando:
                return diff(comando, **opcoes)
            self.assertEqual(["git", "diff", "--numstat", "--no-renames", "-z", f"origin/main...{HEAD}", "--"], comando)
            return mock.Mock(stdout=self.numstat)

        self.caso.diff = simular
        self.api = self.caso.github
        self.api.arquivos = [{"filename": nome} for nome in nomes]

    def entrada(self, etiqueta):
        evento = {"label": {"name": etiqueta}, "pull_request": self.api.pr}
        with (
            mock.patch.object(
                entrada,
                "gh",
                side_effect=lambda url: self.api.pedir("GET", url.removeprefix(f"repos/{REPO}/")),
            ),
            mock.patch.object(entrada, "paginas", return_value=self.api.arquivos),
            mock.patch.object(entrada, "revisada", return_value=False),
        ):
            return entrada.resultado(evento, REPO, None)

    def test_revisao_e_conserto_antes_da_decisao_de_merge(self):
        for numero, arquivos in CASOS.items():
            with self.subTest(numero=numero):
                self.preparar(*arquivos)
                if numero == 836:
                    self.api.pr["body"] = CORPO.replace("BAIXA", "MÉDIA")
                for etiqueta in ("agent:review", "agent:implement"):
                    self.assertEqual("liberado=sim", self.entrada(etiqueta))
                self.api.revisoes = [registro(VELHO)]
                self.assertIn(": revisar ", self.caso.rodar())
                self.api.revisoes = [registro(HEAD, achado=test_passo.ACHADO)]
                self.assertIn(": corrigir ", self.caso.rodar())
                self.api.revisoes = [registro(HEAD)]
                self.caso.feitos.clear()
                if numero == 834:
                    self.assertIn(": juntar ", self.caso.rodar())
                    self.assertEqual(HEAD, self.caso.feitos[0][-1])
                else:
                    self.assertIn(": pessoa ", self.caso.rodar())
                    self.caso.parou("crew")

    def test_manual_antes_da_revisao(self):
        nomes = (
            ".github/x",
            "scripts/crew_mesclar.py",
            "scripts/crew_ciclo_recursos.py",
            "scripts/crew_cota_inline.py",
            ".pi/x",
            ".agents/skills/x",
        )
        for nome, antigo in product(nomes, (True, False)):
            with self.subTest(nome=nome, antigo=antigo):
                self.preparar(PASTA, nome)
                if antigo:
                    self.api.arquivos[1] = {
                        "filename": "x",
                        "previous_filename": nome,
                    }
                self.assertIn("manual", self.entrada("agent:review"))
                self.assertIn(": pessoa ", self.caso.rodar())

    def test_todo_modulo_tem_uma_classificacao_com_motivo(self):
        nomes = {p.stem[5:] for p in Path(__file__).resolve().parents[1].glob("crew_*.py")}
        comuns, pessoa = porta_crew.COMUNS, porta_crew.PESSOA
        self.assertFalse(comuns.keys() & pessoa.keys())
        classificados = comuns | pessoa
        self.assertFalse(classificados.keys() - nomes)
        self.assertTrue(all(motivo.strip() for motivo in classificados.values()))
        for nome in (nomes - classificados.keys()) | {"novo_sem_classificacao"}:
            with self.subTest(nome=nome):
                caminho = f"scripts/crew_{nome}.py"
                self.assertFalse(porta_crew.comum(caminho))
                self.preparar(caminho)
                self.assertIn(": pessoa ", self.caso.rodar())
                self.caso.parou("crew")

    def test_aviso_da_mesa_do_commit_6fa892dc(self):
        self.preparar("scripts/crew_mesa_texto.py", "scripts/test_crew_ganchos.py")
        self.numstat = b"1\t2\tscripts/crew_mesa_texto.py\x003\t3\tscripts/test_crew_ganchos.py\0"
        self.assertIn(": juntar ", self.caso.rodar())

    def test_teto_soma_adicoes_e_remocoes_de_producao_inclusive_fora_do_crew(self):
        for apagadas, acao in ((10, "juntar"), (11, "pessoa")):
            self.preparar(PASTA, "scripts/x.py", "scripts/test_crew_vigia.py")
            self.numstat = (
                f"20\t10\t{PASTA}\x0010\t{apagadas}\tscripts/x.py\x0065\t9\tscripts/test_crew_vigia.py\0".encode()
            )
            self.assertIn(f": {acao} ", self.caso.rodar())
        self.numstat = b"-\t-\tscripts/x.py\0"
        self.assertIn(": pessoa ", self.caso.rodar())

    def test_so_da_fabrica(self):
        self.preparar(PASTA)
        self.api.pr["body"] = CORPO.split("Built unattended")[0]
        self.assertIn("manual", self.entrada("agent:implement"))
        self.assertIn(": pessoa ", self.caso.rodar())

    def test_texto_da_fabrica_nao_basta_se_a_execucao_era_de_outro_fluxo(self):
        self.preparar(PASTA)
        pedir = self.api.pedir

        def resposta(metodo, caminho):
            if caminho == "actions/runs/99":
                return {"path": "outro", "event": "issues"}
            return pedir(metodo, caminho)

        self.api.pedir = resposta
        self.assertIn("manual", self.entrada("agent:review"))
        self.assertIn(": pessoa ", self.caso.rodar())

    def test_a_porta_decide_depois_da_revisao_mesmo_com_duas_baixas(self):
        for nome in (
            "crew",
            "crew_porta",
            "crew_prs",
            "crew_pronto",
            "crew_passar",
            "crew_chefes_portao",
            "crew_entregas",
            "crew_novo",
        ):
            with self.subTest(nome=nome):
                self.preparar(f"scripts/{nome}.py")
                self.assertEqual("liberado=sim", self.entrada("agent:review"))
                self.api.revisoes = []
                self.assertIn(": revisar ", self.caso.rodar())
                self.api.revisoes = [registro(HEAD)]
                self.assertIn(": pessoa ", self.caso.rodar())

    def test_renomear_nao_rebaixa_o_risco(self):
        self.preparar(PASTA)
        self.api.arquivos[0]["previous_filename"] = "scripts/crew_prs.py"
        self.assertIn(": pessoa ", self.caso.rodar())

    def test_sem_unanimidade_nao_junta(self):
        for autor, revisor in (
            ("MÉDIA", "BAIXA"),
            ("BAIXA", "MÉDIA"),
            ("", "BAIXA"),
            ("BAIXA", ""),
            ("BAIXA", "ALTA"),
        ):
            with self.subTest(autor=autor, revisor=revisor):
                self.preparar(PASTA)
                self.api.pr["body"] = CORPO.replace("BAIXA", autor)
                self.api.revisoes = [registro(HEAD), registro(HEAD, revisor)]
                self.assertIn(": pessoa ", self.caso.rodar())

    def test_checks_cortados_nao_valem_e_fluxo_que_nao_se_aplica_nao_prende(self):
        self.preparar(PASTA)
        self.api.checks.append(check("implement-pr", "skipped"))
        pedir = self.api.pedir

        def resposta(metodo, caminho):
            lote = pedir(metodo, caminho)
            if caminho.startswith("commits/"):
                lote["total_count"] = total
            return lote

        self.api.pedir = resposta
        total = len(self.api.checks)
        self.assertIn(": juntar ", self.caso.rodar())
        total += 1
        self.assertIn(": pessoa ", self.caso.rodar())

    def test_check_extra_vermelho_ou_pendente_nao_junta(self):
        for resultado in ("failure", "cancelled", None):
            self.preparar(PASTA)
            self.api.checks.append(check("Testes", resultado))
            self.assertNotIn(": juntar ", self.caso.rodar())
