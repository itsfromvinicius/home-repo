import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from scripts.fabrica import test_rigor as base
from scripts.fabrica import espera_sim, estado, passo, travas
from scripts.fabrica.test_passo import ACHADO, HEAD, VELHO
from scripts.fabrica.test_pergunta_ao_dono import parecer
from scripts.fabrica.test_rigor import ARMA, COMUM, Protegida, com_sim, oficial
from scripts.freios.github_api import corpos_em_ordem

TRAVA = "scripts/fabrica/travas.py"


class Espera(unittest.TestCase):
    rodar, parada = base.Caminho.rodar, base.Caminho.parada

    def setUp(self):
        base.Caminho.setUp(self)
        self.gh.side_effect = self.editar

    def editar(self, *args):
        if "--add-label" in args:
            self.api.pr["labels"] = [*self.api.pr["labels"], {"name": args[-1]}]
            self.posta(args[-1])
        if "--remove-label" in args:
            self.api.pr["labels"] = [um for um in self.api.pr["labels"] if um["name"] != args[-1]]

    def posta(self, nome, quando=None):
        quando = (quando or datetime.now(timezone.utc)).isoformat()
        self.api.eventos.append({"event": "labeled", "label": {"name": nome}, "created_at": quando})

    def nomes(self):
        return {um["name"] for um in self.api.pr["labels"]}

    def sem_sim(self, arquivo=TRAVA, **campos):
        self.api = Protegida(arquivo)
        self.api.revisoes = [oficial(**campos)]
        self.rodar(self.api)
        return self.api

    def agenda(self):
        self.gh.reset_mock()
        passo.automatico(self.api, 12, "agenda", self.api.pr["head"]["sha"])
        return [chamada.args for chamada in self.gh.call_args_list]

    def test_so_falta_o_sim_ganha_a_etiqueta_da_pessoa(self):
        for arquivo, campos in ((TRAVA, {}), (COMUM, {"pessoa": "sim"})):
            with self.subTest(arquivo):
                api = self.sem_sim(arquivo, **campos)
                self.assertEqual({estado.PESSOA}, self.nomes())
                self.assertIn(espera_sim.LIBERA, self.parada(api))

    def test_sim_registrado_tira_a_etiqueta_e_a_pr_mescla(self):
        self.sem_sim()
        self.assertNotIn(ARMA, self.agenda())
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.api.revisoes.append(com_sim())
        self.assertNotIn(ARMA, self.agenda())
        self.assertEqual(set(), self.nomes())
        self.assertIn(ARMA, self.agenda())

    def test_etiqueta_posta_por_pessoa_fica(self):
        self.sem_sim()
        self.posta(estado.PESSOA, datetime.now(timezone.utc) + timedelta(minutes=5))
        self.api.revisoes.append(com_sim())
        self.agenda()
        self.assertEqual({estado.PESSOA}, self.nomes())

    def test_commit_novo_reabre_o_caminho_da_trava(self):
        self.sem_sim()
        self.api.pr["head"]["sha"] = VELHO
        with mock.patch.object(espera_sim, "ler_pr", return_value={"head": VELHO}):
            self.assertTrue(espera_sim.soltar(self.api, self.api.pr, self.gh))
        self.assertEqual(set(), self.nomes())

    def test_conflito_troca_a_espera_por_trabalho(self):
        self.sem_sim()
        estado.reservar_conflito(self.gh, self.api.pr, True)
        self.assertEqual({estado.ATIVA}, self.nomes())
        self.sem_sim()
        estado.reservar_conflito(self.gh, self.api.pr)
        self.assertEqual({estado.PESSOA}, self.nomes())

    def test_commit_novo_mantem_a_pergunta_ao_dono(self):
        self.api = Protegida(COMUM)
        self.api.revisoes = [parecer(HEAD, "sim", 1)]
        self.rodar(self.api)
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.api.pr["head"]["sha"] = VELHO
        self.api.revisoes = [oficial(2, head=VELHO)]
        self.assertFalse(espera_sim.soltar(self.api, self.api.pr, self.gh))
        self.assertEqual({estado.PESSOA}, self.nomes())

    def test_bloqueio_junto_da_espera_nao_solta_nada(self):
        self.sem_sim()
        self.api.revisoes.append(com_sim())
        conversa = self.api.comentarios
        self.assertTrue(espera_sim.posta_pela_fabrica({estado.PESSOA}, conversa, self.api.eventos))
        juntas = {estado.PESSOA, estado.BLOQUEIO}
        self.assertIsNone(espera_sim.posta_pela_fabrica(juntas, conversa, self.api.eventos))

    def espera(self):
        return espera_sim.posta_pela_fabrica({estado.PESSOA}, self.api.comentarios, self.api.eventos)

    def test_marca_escrita_por_outra_conta_nao_solta_nada(self):
        self.sem_sim()
        self.api.comentarios.append({"body": None, "user": {"login": espera_sim.BOT}})
        self.assertTrue(self.espera())
        for conta in ("ana", "zeca"):
            with self.subTest(conta):
                for um in self.api.comentarios:
                    um["user"] = {"login": conta}
                self.assertIsNone(self.espera())

    def test_so_o_ultimo_evento_desta_etiqueta_diz_quem_a_pos(self):
        self.sem_sim()
        depois = datetime.now(timezone.utc) + timedelta(seconds=90)
        for nome in ("agent:review", "x:outra"):
            self.posta(nome, depois)
        solta = {"event": "unlabeled", "label": {"name": estado.PESSOA}, "created_at": depois.isoformat()}
        self.api.eventos += [solta, {"event": "assigned", "created_at": depois.isoformat()}]
        self.assertTrue(self.espera())
        self.posta(estado.PESSOA, depois)
        self.assertIsNone(self.espera())

    def test_outro_head_solta_a_espera_de_trava_em_qualquer_ordem(self):
        for antigo, novo in ((HEAD, VELHO), (VELHO, HEAD)):
            with self.subTest(novo):
                achada = espera_sim.MARCA.search(espera_sim.marca(antigo, espera_sim.SIM_OU_COMMIT))
                self.assertTrue(espera_sim.resolvida(achada, {"head": novo}))

    def test_sim_anterior_a_ultima_revisao_nao_responde_porta_sem_volta(self):
        corpo = Protegida(COMUM).pr["body"].replace("two-way", "one-way")
        registros = corpos_em_ordem([com_sim(), oficial(2)])
        dados = {"head": HEAD, "corpo": corpo, "registros": registros, "arquivos": [COMUM]}
        achada = espera_sim.MARCA.search(espera_sim.marca(HEAD, espera_sim.SO_O_SIM))
        self.assertFalse(espera_sim.resolvida(achada, dados))
        self.assertTrue(espera_sim.resolvida(achada, dict(dados, corpo=corpo.replace("one-way", "two-way"))))

    def test_pedido_de_sim_usa_a_frase_do_ultimo_conserto(self):
        marca = "<!-- fabrica:sim-do-conserto instrucao=nao -->\nO que muda: {}\n"
        registros = corpos_em_ordem(
            [
                {"id": n, "user": {"login": "d"}, "author_association": "OWNER", "body": marca.format(dito)}
                for n, dito in enumerate(("aperta: velha", "afrouxa: nova"))
            ]
        )
        self.assertEqual("afrouxa: nova", travas.o_que_muda({"registros": registros, "corpo": ""}))

    def test_achado_em_arquivo_comum_vai_ao_robo_antes_do_dono(self):
        self.api = Protegida("scripts/x.py")
        self.api.revisoes = [oficial(achado=ACHADO, pessoa="sim")]
        self.rodar(self.api)
        self.assertEqual({"agent:implement"}, self.nomes())
        self.assertEqual([], self.api.comentarios)

    def test_achado_em_arquivo_protegido_com_sim_fica_com_o_chefe(self):
        self.sem_sim(COMUM, achado=ACHADO, pessoa="sim")
        self.assertEqual({estado.BLOQUEIO}, self.nomes())
        self.assertNotIn(espera_sim.LIBERA, self.parada(self.api))

    def test_depois_do_conserto_o_sim_continua_exigido(self):
        self.api = Protegida("scripts/x.py")
        self.api.revisoes = [oficial(head=VELHO, achado=ACHADO, pessoa="sim"), oficial(2)]
        self.assertNotIn(ARMA, self.rodar(self.api))
        self.assertEqual({estado.PESSOA}, self.nomes())

    def test_seguranca_sem_conserto_nao_pede_outra_revisao(self):
        self.api = Protegida(COMUM)
        self.api.revisoes = []
        marca = {"body": travas.SEGURANCA_ABERTA.format(HEAD), "author_association": "OWNER"}
        self.api.comentarios.append(dict(marca, id=0, user={"login": "dono"}))
        self.rodar(self.api, "agent-implement-pr.yml")
        self.assertEqual({estado.BLOQUEIO}, self.nomes())
        self.assertIn("não fechou um achado de segurança", self.parada(self.api))
