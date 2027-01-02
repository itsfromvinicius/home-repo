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


if __name__ == "__main__":
    main()
