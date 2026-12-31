import unittest
from itertools import product
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada, porta_crew, test_passo
from scripts.fabrica.test_passo import CORPO, REPO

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
        self.api = test_passo.GitHub()
        self.api.arquivos = [{"filename": nome} for nome in nomes]
        self.api.pr["changed_files"] = len(nomes)

    def entrada(self, etiqueta):
        evento = {"label": {"name": etiqueta}, "pull_request": self.api.pr}
        with (
            mock.patch.object(
                entrada,
                "gh",
                side_effect=lambda url: self.api.pedir("GET", url.removeprefix(f"repos/{REPO}/")),
            ),
            mock.patch.object(
                entrada,
                "nomes_do_git",
                return_value=[a.get("previous_filename", a["filename"]) for a in self.api.arquivos],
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

    def test_reservado_tem_revisao_so_de_leitura(self):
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
                self.assertEqual("liberado=sim\nprotegida=sim", self.entrada("agent:review"))

    def test_todo_modulo_tem_uma_classificacao_com_motivo(self):
        nomes = {p.stem[5:] for p in Path(__file__).resolve().parents[1].glob("crew_*.py")}
        comuns, pessoa = porta_crew.COMUNS, porta_crew.PESSOA
        self.assertFalse(comuns.keys() & pessoa.keys())
        classificados = comuns | pessoa
        self.assertFalse(classificados.keys() - nomes)
        self.assertTrue(all(motivo.strip() for motivo in classificados.values()))
        self.assertFalse(porta_crew.comum("scripts/crew_ciclo.py.bak"))
        for nome in (nomes - classificados.keys()) | {"novo_sem_classificacao"}:
            with self.subTest(nome=nome):
                caminho = f"scripts/crew_{nome}.py"
                self.assertFalse(porta_crew.comum(caminho))
                self.preparar(caminho)

    def test_ramo_do_repositorio_revisa_sem_vir_da_fabrica(self):
        self.preparar("scripts/crew_filtro.py")
        self.api.pr["body"] = ""
        self.assertEqual("liberado=sim", self.entrada("agent:review"))
        self.assertIn("manual", self.entrada("agent:implement"))
        self.api.pr["head"]["repo"] = {"full_name": "outro/fork"}
        self.assertIn("protegida=sim", self.entrada("agent:review"))

    def test_so_da_fabrica(self):
        self.preparar(PASTA)
        self.api.pr["body"] = CORPO.split("Built unattended")[0]
        self.assertIn("manual", self.entrada("agent:implement"))

    def test_texto_da_fabrica_nao_basta_se_a_execucao_era_de_outro_fluxo(self):
        self.preparar("scripts/crew.py")
        pedir = self.api.pedir

        def resposta(metodo, caminho):
            if caminho == "actions/runs/99":
                return {"path": "outro", "event": "issues"}
            return pedir(metodo, caminho)

        self.api.pedir = resposta
        self.assertIn("protegida=sim", self.entrada("agent:review"))
