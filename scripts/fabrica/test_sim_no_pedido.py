import re
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import destravar, diagnostico, entrada, mescla_vps, paradas, passo
from scripts.fabrica.test_passo import ACHADO, HEAD, PROVA_DEPOIS, RAMO, SEM_PROVA
from scripts.fabrica.test_rigor import ARMA, Protegida, oficial
from scripts.freios.sim_no_pedido import DECIDEM_A_MESCLA

DONO = {"login": "dono", "id": 1}
ISSUE = re.search(r"[0-9]+", RAMO)[0]
TRAVA_QUE_SAI = "AGENTS.md"
DECIDE = "scripts/fabrica/travas.py"
GRAVE_QUE_SAI = "scripts/fabrica/tentativas.py"


class Pedida(Protegida):
    def __init__(self, *arquivos):
        super().__init__(arquivos[0])
        self.arquivos = [{"filename": nome, "patch": "+x", "changes": 1} for nome in arquivos]
        self.pr["user"] = DONO
        self.pr["body"] = self.pr["body"].replace("**Blast Radius:** ", "**Blast Radius:** pequeno, ")
        self.pr["body"] += "\n- **Desfazer:** reverter esta PR.\n"
        self.parecer("two-way", "pequeno")

    def parecer(self, porta, alcance):
        corpo = oficial()["body"]
        ditas = f"Door: {porta}\nBlast Radius: {alcance}\nExige pessoa:"
        self.revisoes = [dict(oficial(), body=corpo.replace("Exige pessoa:", ditas))]

    def sem_volta(self):
        self.pr["body"] = self.pr["body"].replace("two-way", "one-way").replace("pequeno,", "grande,")
        self.parecer("one-way", "grande")

    def pedir(self, metodo, caminho, corpo=None):
        if caminho.startswith("collaborators/"):
            return {"user": DONO, "permission": "write"}
        if metodo == "GET" and caminho == f"issues/{ISSUE}":
            return {"body": "", "user": DONO}
        return super().pedir(metodo, caminho, corpo)

    def todas(self, caminho):
        if caminho == f"issues/{ISSUE}/events":
            return [{"event": "labeled", "label": {"name": "agent:implement"}, "actor": DONO}]
        return super().todas(caminho)


class NoRevisor(unittest.TestCase):
    def test_o_revisor_le_na_regra_quando_a_prova_adiada_pede_o_dono(self):
        pasta = Path(__file__).parents[2] / ".sandcastle/agent-workflows/review"
        for nome in ("prompt.md", "review-schema.ts"):
            with self.subTest(nome):
                texto = " ".join((pasta / nome).read_text(encoding="utf-8").split())
                self.assertRegex(texto, r"after the merge; docs/agents/revisao|merge; `docs/agents/revisao")


class NoLaco(unittest.TestCase):
    def setUp(self):
        self.gh = self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))

    def mescla(self, api):
        passo.continuar(api, RAMO, "agent-review.yml")
        return ARMA in [chamada.args for chamada in self.gh.call_args_list]

    def test_instrucao_do_pedido_autorizado_mescla_sem_o_sim(self):
        api = Pedida(TRAVA_QUE_SAI)
        self.assertTrue(self.mescla(api))
        self.assertEqual([], api.comentarios)

    def test_cada_arquivo_da_lista_curta_mescla_sem_o_sim(self):
        for nome in DECIDEM_A_MESCLA:
            with self.subTest(nome):
                self.gh.reset_mock()
                api = Pedida(nome)
                self.assertTrue(self.mescla(api))
                self.assertEqual([], api.comentarios)

    def test_porta_sem_volta_grande_vai_ao_dono_na_tela_de_decisoes(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.sem_volta()
        self.assertFalse(self.mescla(api))
        self.assertIn("sem volta e de grande alcance", api.comentarios[0]["body"])
        self.assertIn("Quem resolve: dono", api.comentarios[0]["body"])

    def test_pergunta_do_revisor_nao_esconde_o_que_o_script_achou(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.arquivos[0].update(filename="scripts/x.py", patch="+    shutil.rmtree(pasta_do_dono)")
        api.revisoes[0]["body"] += "\n\n## Para o dono decidir\n\n**produto:** Fica azul?\n\nRecomendo: sim.\n"
        self.assertFalse(self.mescla(api))
        aviso = api.comentarios[0]["body"]
        no_diagnostico = paradas.diagnostico(None, api.pr, destravar.ler_julgada(api, 12))
        for linha in (aviso.split("Decisão nova: ")[1].split("\n")[0], no_diagnostico.decisao):
            self.assertIn("Fica azul?", linha)
            self.assertIn("apaga dado, ou o GitHub não mostrou o diff: scripts/x.py", linha)

    def test_porta_sem_volta_pequena_mescla(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.pr["body"] = api.pr["body"].replace("two-way", "one-way")
        api.parecer("one-way", "pequeno")
        self.assertTrue(self.mescla(api))

    def test_so_a_volta_que_falta_fica_com_o_chief(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.pr["body"] = re.sub(r"- \*\*Desfazer:.*\n", "", api.pr["body"]).replace("pequeno,", "grande,")
        self.assertFalse(self.mescla(api))
        self.assertFalse(self.na_vps(api))
        [aviso] = [um["body"] for um in api.comentarios]
        self.assertIn("Quem resolve: chief", aviso)
        self.assertIn("Escreva a linha Desfazer", aviso)
        self.assertNotIn("Decisão nova", aviso)
        self.assertNotIn("needs-a-human", str(self.gh.call_args_list))
        dados = destravar.ler_julgada(api, 12)
        self.assertIsNone(diagnostico.falta_o_sim(dados))
        self.assertIsNone(diagnostico.espera_pessoa(dados, api, api.pr))

    def na_vps(self, api):
        decisao = mescla_vps.avaliar(api, 12, HEAD)
        return bool(decisao) and decisao.pedido == "mesclar"

    def test_a_vps_decide_a_mescla_com_a_mesma_regra_do_laco(self):
        def sem_volta_pequena(api):
            api.pr["body"] = api.pr["body"].replace("two-way", "one-way")
            api.parecer("one-way", "pequeno")

        def apaga_dado(api):
            api.arquivos[0].update(filename="scripts/x.py", patch="+    shutil.rmtree(pasta_do_dono)")

        casos = {
            "com volta": (lambda api: None, True),
            "sem volta pequena": (sem_volta_pequena, True),
            "sem volta grande": (Pedida.sem_volta, False),
            "só o revisor diz grande": (lambda api: api.parecer("one-way", "grande"), False),
            "apaga dado": (apaga_dado, False),
        }
        for nome, (mudar, entra) in casos.items():
            with self.subTest(nome):
                self.gh.reset_mock()
                api = Pedida(TRAVA_QUE_SAI)
                mudar(api)
                self.assertEqual(entra, self.na_vps(api))
                self.assertEqual(entra, self.mescla(api))

    def test_exige_pessoa_do_revisor_nao_segura_o_que_o_pedido_cobre(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.revisoes[0]["body"] = api.revisoes[0]["body"].replace("Exige pessoa: não", "Exige pessoa: sim")
        self.assertTrue(self.mescla(api))
        self.assertEqual([], api.comentarios)

    def reprovada(self, porta, alcance, pessoa="não"):
        api = Pedida(DECIDE)
        api.pr["body"] = api.pr["body"].replace("two-way", porta).replace("pequeno,", f"{alcance},")
        ditas = f"Door: {porta}\nBlast Radius: {alcance}\nExige pessoa:"
        corpo = oficial(achado=ACHADO, pessoa=pessoa)["body"].replace("Exige pessoa:", ditas)
        api.revisoes = [dict(oficial(), body=corpo)]
        return api

    def test_achado_se_conserta_antes_de_perguntar_ao_dono(self):
        for pessoa in ("não", "sim", "dúvida"):
            with self.subTest(pessoa):
                self.gh.reset_mock()
                api = self.reprovada("one-way", "grande", pessoa)
                self.assertFalse(self.mescla(api))
                self.assertEqual([], api.comentarios)
                self.assertIn("agent:implement", [chamada.args[-1] for chamada in self.gh.call_args_list])

    def na_porta_do_conserto(self, api):
        lido = {
            "repos/o/r/pulls/12/files?per_page=100": api.arquivos,
            "repos/o/r/issues/12/comments?per_page=100": [],
            "repos/o/r/pulls/12/reviews?per_page=100": api.revisoes,
        }
        with (
            mock.patch.object(entrada, "gh", return_value=api.pr),
            mock.patch.object(entrada, "paginas", side_effect=lido.__getitem__),
            mock.patch.object(entrada, "Cliente", return_value=api),
        ):
            return entrada.conferir_lista("o/r", "repos/o/r/pulls/12", api.pr, "agent:implement")

    def test_a_porta_do_conserto_usa_a_mesma_regra_do_laco(self):
        for alcance in ("pequeno", "grande"):
            with self.subTest(alcance):
                api = self.reprovada("one-way", alcance)
                self.assertIsNone(self.na_porta_do_conserto(api))
                api.pr["user"] = {"login": "x", "id": 9}
                self.assertEqual("a PR espera uma resposta do dono", self.na_porta_do_conserto(api))

    def no_destravar(self, api):
        execucao = {"id": 5, "path": ".github/workflows/agent-review.yml"}
        with mock.patch.object(destravar.entrada, "teto_da_pr", return_value=None):
            return destravar.da_pr(mock.Mock(cliente=api), mock.Mock(numero=12, head=HEAD), execucao)

    def test_o_destravar_nao_espera_pessoa_no_que_o_pedido_cobre(self):
        api = Pedida(DECIDE)
        api.pr["body"] = api.pr["body"].replace("two-way", "one-way")
        api.parecer("one-way", "pequeno")
        api.revisoes[0]["body"] = api.revisoes[0]["body"].replace("Exige pessoa: não", "Exige pessoa: sim")
        self.assertIsNone(self.no_destravar(api))
        api.sem_volta()
        self.assertIn("espera uma pessoa", self.no_destravar(api))
        api.parecer("one-way", "pequeno")
        api.pr["user"] = {"login": "x", "id": 9}
        self.assertIn("espera uma pessoa", self.no_destravar(api))

    def test_link_simbolico_continua_com_o_chief(self):
        api = Pedida(TRAVA_QUE_SAI)
        api.arvore = [{"mode": "120000", "path": TRAVA_QUE_SAI}]
        self.assertFalse(self.mescla(api))
        self.assertIn("link simbólico", api.comentarios[0]["body"])

    def test_caso_grave_do_pedido_adia_a_prova_sem_o_sim(self):
        api = Pedida(GRAVE_QUE_SAI)
        api.pr["body"] = SEM_PROVA + PROVA_DEPOIS
        self.assertTrue(self.mescla(api))

    def test_caso_grave_de_fora_do_pedido_nao_adia_a_prova(self):
        api = Pedida(GRAVE_QUE_SAI)
        api.pr["body"] = SEM_PROVA + PROVA_DEPOIS
        api.todas = lambda caminho: [] if caminho == f"issues/{ISSUE}/events" else Pedida.todas(api, caminho)
        self.assertFalse(self.mescla(api))


if __name__ == "__main__":
    unittest.main()
