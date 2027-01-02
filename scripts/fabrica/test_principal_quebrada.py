import json
from functools import partial
from unittest import main, mock
from urllib.parse import quote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import estado, investigacao, laudo, liberacao, principal_quebrada, tentativas
from scripts.fabrica.test_espera_conserto import Consertos
from scripts.fabrica.test_investigacao import DESCONHECIDA, Caso, Repo
from scripts.freios.github_api import ErroDoGitHub

NA_MAIN = d.Diagnostico(d.DEFEITO, "teste-na-principal: scripts.test_x.T", "FAILED (failures=1)")


class Principal(Caso):
    def vigiar(self, achado=NA_MAIN, conclusao="failure", execucao=90):
        self.api.runs = [dict(id=execucao, run_attempt=1, conclusion=conclusao)]
        with mock.patch.object(d, "ler", lambda *a: "lida"), mock.patch.object(d, "diagnosticar", lambda _: achado):
            return principal_quebrada.vigiar(self.contexto())

    def test_teste_quebrado_na_main_vira_parada_a_investigar_uma_vez(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        self.assertEqual([principal_quebrada.ETIQUETA, estado.ATIVA], self.nomes())
        recibos = tentativas.recibos(100, self.api.todas("issues/100/comments"))
        self.assertEqual(("90:1", True), (recibos[0].execucao, recibos[0].achado.travada))
        self.assertIsNone(self.vigiar())
        self.api.issues[0]["state"] = "closed"
        self.assertIsNone(self.vigiar())

    def test_main_verde_outra_falha_ou_conserto_aberto_nao_registram(self):
        self.api = Repo()
        self.assertIsNone(self.vigiar(conclusao="success"))
        self.assertIsNone(self.vigiar(DESCONHECIDA))
        self.api.nova(f"<!-- fabrica:conserto chave={quote(NA_MAIN.chave)} causa=x -->", [investigacao.ETIQUETA])
        self.assertIsNone(self.vigiar())
        self.assertEqual(1, len(self.api.issues))

    def test_rodada_diaria_quebrada_abre_conserto_mesmo_com_o_push_verde(self):
        self.api = Repo()
        self.api.diarias = [dict(id=95, run_attempt=1, conclusion="failure")]
        self.assertEqual(100, self.vigiar(conclusao="success"))
        self.assertIn("actions/runs/95", self.api.issues[0]["body"])
        self.assertIsNone(self.vigiar(conclusao="success"))

    def test_diaria_de_antes_do_conserto_nao_reabre_o_que_o_push_ja_registrou(self):
        fechada = "2026-07-10T12:00:00Z"
        outra = NA_MAIN._replace(chave="teste-na-principal: scripts.test_z.T")
        for criada, achado, numero in (
            ("2026-07-10T11:59:59Z", NA_MAIN, None),
            (fechada, NA_MAIN, 101),
            ("2026-07-11T09:23:00Z", NA_MAIN, 101),
            ("2026-07-10T11:59:59Z", outra, 101),
        ):
            with self.subTest(criada=criada, chave=achado.chave):
                self.api = Repo()
                self.assertEqual(100, self.vigiar())
                self.api.issues[0].update(state="closed", closed_at=fechada)
                self.api.diarias = [dict(id=95, run_attempt=1, conclusion="failure", created_at=criada)]
                self.assertEqual(numero, self.vigiar(achado, conclusao="success"))

    def test_parada_aberta_cobre_a_mesma_chave_e_so_ela(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        for execucao in (89, 91):
            self.assertIsNone(self.vigiar(execucao=execucao))
        for teste in ("scripts.test_a.T", "scripts.test_z.T"):
            outra = NA_MAIN._replace(chave=f"teste-na-principal: {teste}")
            self.assertIsNotNone(self.vigiar(outra, execucao=92 + len(self.api.issues)))

    def test_parada_fechada_nao_cala_a_mesma_chave_em_outra_execucao(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        self.api.issues[0]["state"] = "closed"
        self.assertEqual(101, self.vigiar(execucao=91))

    def test_parada_liberada_mas_aberta_nao_cala_uma_quebra_nova(self):
        for etiqueta, numero in ((estado.BLOQUEIO, None), (estado.PESSOA, None), ("", 101)):
            with self.subTest(etiqueta):
                self.api = Repo()
                self.assertEqual(100, self.vigiar())
                self.api.issues[0]["labels"] = [{"name": nome} for nome in (principal_quebrada.ETIQUETA, etiqueta)]
                self.assertIsNone(self.vigiar())
                self.assertEqual(numero, self.vigiar(execucao=91))

    def test_a_varredura_confere_a_main_antes_de_escolher(self):
        self.api = Repo()
        passos = mock.Mock()
        passos.main.side_effect = [None, ValueError("fora do ar")]
        passos.escolha.return_value = None
        self.enterContext(mock.patch.object(laudo, "do_ambiente", lambda _: self.contexto()))
        self.enterContext(mock.patch.object(principal_quebrada, "vigiar", passos.main))
        self.enterContext(mock.patch.object(laudo, "escolher", passos.escolha))
        for _ in range(2):
            laudo.main("escolher", {"FABRICA_DESTRAVA": "ligada"})
        self.assertEqual(["main", "escolha"] * 2, [chamada[0] for chamada in passos.mock_calls])

    def test_parada_que_ficou_sem_recibo_recebe_um_na_proxima_varredura(self):
        self.api = Repo()
        self.api.recusar = "100/comments"
        with self.assertRaises(ErroDoGitHub):
            self.vigiar()
        self.api.recusar = ""
        for _ in range(2):
            self.assertIsNone(self.vigiar())
            self.assertEqual(1, len(tentativas.recibos(100, self.api.todas("issues/100/comments"))))
        self.assertEqual(1, len(self.api.issues))
        self.api.issues[0].update(state="closed", comments=0)
        self.assertIsNone(self.vigiar())
        self.assertEqual(1, len(self.api.comentarios))

    def test_teste_que_quebra_de_novo_depois_do_conserto_chega_ao_chief(self):
        self.api = Repo()
        marca = f"<!-- fabrica:conserto chave={quote(NA_MAIN.chave)} causa=x -->"
        self.api.nova(marca, [investigacao.ETIQUETA], "closed")
        self.assertEqual(101, self.vigiar())
        self.assertEqual([100], list(investigacao.iguais(self.api, NA_MAIN.chave)))

    def test_conserto_na_main_a_espera_da_prova_nao_cala_uma_quebra_nova(self):
        marca = f"<!-- fabrica:conserto chave={quote(NA_MAIN.chave)} causa=x -->"
        for declarado, numero in (("Entrega: parcial", None), (liberacao.CAMPO, 101)):
            with self.subTest(declarado):
                self.api = Consertos()
                self.api.nova(marca, [investigacao.ETIQUETA])
                self.api.refs_mesclada, self.api.declarado = "2026-12-31T03:00:00Z", declarado
                self.assertEqual(numero, self.vigiar())


PRAZO = "The job has exceeded the maximum execution time of 15m0s"
TROCADA = "Canceling since a higher priority waiting request for freios-diaria exists"
LER, DIAGNOSTICAR = d.ler, d.diagnosticar


class DiariaSemPrazo(Caso):
    def setUp(self):
        super().setUp()
        self.api = Repo()

    def diaria(self, jobs, conclusao="cancelled", execucao=95, log=""):
        self.api.diarias = [dict(id=execucao, run_attempt=1, conclusion=conclusao)]
        self.api.jobs = [
            dict(id=n, databaseId=n, name=nome, conclusion=fim, steps=[]) for n, (nome, fim, _) in enumerate(jobs, 1)
        ]
        self.api.avisos = {n: [{"message": aviso}] for n, (_, _, aviso) in enumerate(jobs, 1)}

        def gh(*args):
            if args[0] == "api":
                return json.dumps(self.api.avisos[int(args[1].split("/")[-2])])
            if "--log-failed" in args:
                return log
            base = {"event": "schedule", "headBranch": "main", "headSha": "a", "createdAt": "x"}
            return json.dumps(dict(base, conclusion=conclusao, jobs=self.api.jobs))

        with mock.patch.object(d, "ler", partial(LER, gh=gh)), mock.patch.object(d, "diagnosticar", DIAGNOSTICAR):
            return principal_quebrada.vigiar(self.contexto())

    def test_job_que_estoura_o_prazo_abre_parada_com_nome_e_link_uma_vez(self):
        for conclusao in ("cancelled", "failure", "timed_out"):
            with self.subTest(conclusao):
                self.api = Repo()
                jobs = [("Testes (2 de 5)", "cancelled", PRAZO), ("Regras dos freios", "success", "")]
                self.assertEqual(100, self.diaria(jobs, conclusao))
                parada = self.api.issues[0]
                self.assertEqual("Teste quebrado na main", parada["title"])
                self.assertIn("Testes (2 de 5)", parada["body"])
                self.assertIn("actions/runs/95", parada["body"])
                self.assertIsNone(self.diaria(jobs, conclusao))
                self.assertIsNone(self.diaria(jobs, conclusao, execucao=96))
                self.assertIsNone(self.diaria([("Testes (4 de 5)", "cancelled", PRAZO)], conclusao, execucao=97))
                self.assertEqual(1, len(self.api.issues))

    def test_cancelamento_comum_nao_abre_parada(self):
        for aviso in (TROCADA, "The run was canceled by @alguem.", "The operation was canceled."):
            with self.subTest(aviso):
                self.assertIsNone(self.diaria([("Testes (2 de 5)", "cancelled", aviso)]))
                self.assertEqual([], self.api.issues)

    def test_parada_de_prazo_fechada_nao_reabre_na_mesma_execucao(self):
        jobs = [("Testes (2 de 5)", "cancelled", PRAZO)]
        self.assertEqual(100, self.diaria(jobs))
        self.api.issues[0]["state"] = "closed"
        self.assertIsNone(self.diaria(jobs))

    def test_estouro_na_rodada_de_push_nao_abre_parada(self):
        self.api.runs = [dict(id=90, run_attempt=1, conclusion="cancelled")]
        self.assertIsNone(self.diaria([("Testes (2 de 5)", "cancelled", PRAZO)], "success"))
        self.assertEqual([], self.api.issues)

    def test_prazo_e_teste_quebrado_na_mesma_rodada_viram_duas_paradas(self):
        jobs = [("Testes (1 de 5)", "failure", ""), ("Testes (2 de 5)", "cancelled", PRAZO)]
        falha = "FAIL: test_a (scripts.test_x.T)\nFAILED (failures=1)"
        self.assertEqual(100, self.diaria(jobs, "failure", log=falha))
        self.assertEqual(101, self.diaria(jobs, "failure", log=falha))
        self.assertIsNone(self.diaria(jobs, "failure", log=falha))
        self.assertIn("scripts.test_x.T", self.api.issues[0]["body"])
        self.assertIn("Testes (2 de 5)", self.api.issues[1]["body"])

    def test_teste_quebrado_na_repeticao_de_uma_rodada_que_estourou_abre_a_sua_parada(self):
        self.assertEqual(100, self.diaria([("Testes (2 de 5)", "cancelled", PRAZO)]))
        falha = "FAIL: test_a (scripts.test_x.T)\nFAILED (failures=1)"
        self.assertEqual(101, self.diaria([("Testes (2 de 5)", "failure", "")], "failure", log=falha))

    def test_parada_de_rodada_mais_nova_nao_cala_outro_teste(self):
        falha = "FAIL: test_a (scripts.test_{}.T)\nFAILED (failures=1)"
        jobs = [("Testes (1 de 5)", "failure", "")]
        self.assertEqual(100, self.diaria(jobs, "failure", execucao=96, log=falha.format("x")))
        self.assertEqual(101, self.diaria(jobs, "failure", execucao=95, log=falha.format("z")))

    def test_rodada_cancelada_nao_procura_teste_quebrado_no_log(self):
        falha = "FAIL: test_a (scripts.test_x.T)\nFAILED (failures=1)"
        self.assertIsNone(self.diaria([("Testes (2 de 5)", "cancelled", "The operation was canceled.")], log=falha))
        self.assertEqual([], self.api.issues)


if __name__ == "__main__":
    main()
