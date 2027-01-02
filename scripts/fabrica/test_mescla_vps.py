import copy
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts.fabrica import comparar_vps, entrada, mescla_vps as vps, passo
from scripts.fabrica.simulador import Interrompido
from scripts.fabrica.test_passo import HEAD, VELHO, GitHub, simulado
from scripts.freios.github_api import ErroDoGitHub


def pronta():
    api = simulado()
    pr = api.recursos["pulls/12"]
    pr["updated_at"] = "2027-01-02T00:01:00Z"
    pr["base"]["sha"] = VELHO
    api.recursos["issues/12/events"] = GitHub().eventos
    api.recursos["pulls"] = [pr]
    for nome in (vps.REVISAO, vps.MODO, "FABRICA_AGENTES", "FABRICA_REVISAO", "FABRICA_DESTRAVA"):
        valor = "observar" if nome == vps.MODO else "ligada"
        api.recursos[f"actions/variables/{nome}"] = {"value": valor}
    return api


class Comparacao(unittest.TestCase):
    def test_nao_conta_repeticao_nem_omite_decisao_diferente_na_mesma_ponta(self):
        linha = f"passo #12 {HEAD} mesclar"
        atual = comparar_vps.propostas(["log: " + linha, f"passo #13 {HEAD} mesclar"])
        igual = comparar_vps.propostas([linha] * 20)
        self.assertEqual((1, []), comparar_vps.comparar(atual, igual))
        outro = comparar_vps.propostas([linha, f"passo #12 {HEAD} agent:review"])
        self.assertEqual((1, [("12", HEAD)]), comparar_vps.comparar(atual, outro))


class Observacao(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ"))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch.object(entrada, "teto_da_pr", return_value=None))
        self.api = pronta()
        self.pr = self.api.recursos["pulls/12"]

    def test_diff_com_a_agenda_mesma_decisao_sem_escrita(self):
        for limpa in (True, False):
            with self.subTest(limpa=limpa):
                api = pronta()
                if not limpa:
                    api.recursos["pulls/12/reviews"] = []
                with redirect_stdout(io.StringIO()) as novo:
                    vps.rodada(api, {})
                self.assertEqual([], api.efeitos)
                with redirect_stdout(io.StringIO()) as antigo, patch.object(passo, "exigir", api.gh):
                    passo.automatico(api, 12, "agenda", HEAD)
                self.assertTrue(api.efeitos)
                self.assertEqual(antigo.getvalue().splitlines()[0], novo.getvalue().splitlines()[0])
                self.assertEqual(limpa, f"pronta #12 {HEAD}" in novo.getvalue())

    def test_nao_busca_nem_herda_por_git(self):
        anterior = self.api.recursos["pulls/12/reviews"][0]
        corpo = anterior["body"].replace(HEAD, VELHO).replace("pessoa: não", "pessoa: sim\nSim do dono: pode")
        anterior.update(commit_id=VELHO, body="Registro de revisão independente\n\n" + corpo)
        with (
            patch("subprocess.run", side_effect=AssertionError),
            self.assertRaisesRegex(ErroDoGitHub, "sim anterior"),
        ):
            vps.avaliar(self.api, 12, HEAD)

    def test_para_se_o_commit_etiquetas_parecer_ou_checks_mudarem(self):
        for mudar in (
            lambda r: r["pulls/12"]["head"].update(sha=VELHO),
            lambda r: r["pulls/12"]["labels"].append({"name": "needs-a-human"}),
            lambda r: r["pulls/12/reviews"].clear(),
            lambda r: r[f"commits/{HEAD}/check-runs?per_page=100"]["check_runs"].pop(),
        ):
            api = pronta()
            api.trocar_depois(f"git/trees/{HEAD}?recursive=1", mudar)
            self.assertIsNone(vps.avaliar(api, 12, HEAD))
            self.assertEqual([], api.efeitos)

    def test_repeticao_e_verde_novo(self):
        vistos = {}
        with patch.object(vps, "avaliar", wraps=vps.avaliar) as avaliar:
            vps.rodada(self.api, vistos)
            vps.rodada(self.api, vistos)
            avaliar.assert_called_once()
            check = self.api.recursos[f"commits/{HEAD}/check-runs?per_page=100"]["check_runs"][0]
            check.update(status="queued")
            vps.rodada(self.api, vistos)
            avaliar.assert_called_once()
            check.update(status="completed")
            vps.rodada(self.api, vistos)
            self.assertEqual(2, avaliar.call_count)

    def test_erro_repetido_espera_cinco_minutos_e_mudanca_na_pr_nao_espera(self):
        vistos = {}
        with (
            patch.object(vps, "avaliar", side_effect=ErroDoGitHub("sim anterior")) as avaliar,
            patch.object(vps.time, "time", return_value=1000) as relogio,
        ):
            for instante, esperadas in ((1000, 1), (1025, 2), (1050, 2), (1324, 2), (1325, 3), (1350, 3)):
                relogio.return_value = instante
                vps.rodada(self.api, vistos)
                self.assertEqual(esperadas, avaliar.call_count, instante)
            self.pr["updated_at"] = "2027-01-02T00:02:00Z"
            vps.rodada(self.api, vistos)
            self.assertEqual(4, avaliar.call_count)

    def duas_prs(self):
        outra = copy.deepcopy(self.pr)
        outra["number"] = 13
        self.api.recursos["pulls"].append(outra)

    def test_recusa_do_gh_numa_pr_nao_impede_a_seguinte(self):
        self.duas_prs()
        with patch.object(vps, "observar", side_effect=[SystemExit("o gh recusou pr edit"), True]) as observar:
            try:
                vps.rodada(self.api, {})
            except SystemExit:
                self.fail("a recusa da #12 derrubou a rodada")
        self.assertEqual([12, 13], [chamada.args[1] for chamada in observar.call_args_list])

    def test_rodada_cortada_pelo_tempo_guarda_as_prs_ja_vistas(self):
        self.duas_prs()
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        vps.os.environ.update(STATE_DIRECTORY=pasta, VPS_PERMITE_AGIR="")
        with (
            patch.object(vps, "Leitura", return_value=self.api),
            patch.object(vps, "observar", side_effect=[True, Interrompido, True, True]) as observar,
        ):
            with self.assertRaises(Interrompido):
                vps.main()
            vps.main()
        self.assertEqual([12, 13, 13], [chamada.args[1] for chamada in observar.call_args_list])

    def test_sem_sim_para_mudar_a_trava(self):
        self.api.recursos["pulls/12/files"] = [{"filename": "scripts/fabrica/passo.py"}]
        self.assertIsNone(vps.avaliar(self.api, 12, HEAD))
        self.assertFalse(self.api.efeitos)
