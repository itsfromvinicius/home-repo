import unittest
from unittest import mock

from scripts import crew
from scripts.fabrica import espera_sim, estado, travas
from scripts.fabrica import test_espera_sim as espera
from scripts.fabrica import test_rigor as base
from scripts.fabrica.test_passo import ACHADO, HEAD, PROVA_DEPOIS, SEM_PROVA, VELHO, check
from scripts.fabrica.test_rigor import ARMA, Protegida, oficial
from scripts.freios.github_api import ler_pr

GRAVE = "scripts/fabrica/passo_do_mapa.py"
GRAVE_FORA_DA_FABRICA = "scripts/logins.py"
TRAVA = "scripts/fabrica/travas.py"
crew_sim = crew.module("crew_sim")
FALTA = "- Só depois do merge: ver o mapa andar na próxima spec"
ADIA = (SEM_PROVA + PROVA_DEPOIS).replace("BAIXA", "ALTA")


class ComReview(Protegida):
    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST" and caminho == "pulls/12/reviews":
            autor = {"login": "dono"}
            novo = dict(corpo, author_association="OWNER", user=autor, submitted_at="2027-01-02T00:00:00Z")
            return self.revisoes.append(novo)
        return super().pedir(metodo, caminho, corpo)


def parecer(**campos):
    dados = oficial(**campos)
    return dict(dados, body=f"Registro de revisão independente\n\n{dados['body']}\n{FALTA}")


class Adiamento(unittest.TestCase):
    rodar, parada = base.Caminho.rodar, base.Caminho.parada
    setUp, editar, posta = espera.Espera.setUp, espera.Espera.editar, espera.Espera.posta
    nomes, agenda = espera.Espera.nomes, espera.Espera.agenda

    def parado(self, arquivo=GRAVE, corpo=ADIA, revisoes=None, **api):
        self.api = ComReview(arquivo)
        self.api.pr["body"] = corpo
        self.api.revisoes = revisoes or [parecer()]
        vars(self.api).update(api)
        self.rodar(self.api)
        return self.parada(self.api)

    def test_so_falta_o_sim_para_adiar_a_prova_vai_ao_dono(self):
        for arquivo in (GRAVE, GRAVE_FORA_DA_FABRICA):
            with self.subTest(arquivo):
                texto = self.parado(arquivo)
                self.assertEqual({estado.PESSOA}, self.nomes())
                self.assertIn("Quem resolve: dono", texto)
                self.assertIn("Autoriza entrar na main", texto)
                self.assertIn("ver o mapa andar na próxima spec", texto)
                self.assertIn("próxima PR ALTA", texto)
                self.assertIn(espera_sim.LIBERA, texto)
                self.assertEqual(espera_sim.SIM_OU_COMMIT, espera_sim.anotada(self.api.comentarios)[3])

    def test_o_sim_do_crew_solta_a_pr_e_ela_mescla(self):
        self.enterContext(mock.patch.dict("os.environ", GITHUB_ACTIONS=""))
        self.parado()
        self.assertNotIn(ARMA, self.agenda())
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.assertFalse(espera_sim.resolvida(espera_sim.anotada(self.api.comentarios), ler_pr(self.api, 12)))
        crew_sim.registrar_sim(self.api, 12, "autorizo adiar")
        self.assertNotIn(ARMA, self.agenda())
        self.assertEqual(set(), self.nomes())
        self.assertIn(ARMA, self.agenda())

    def test_trava_que_tambem_adia_a_prova_espera_o_mesmo_sim(self):
        for arquivo, dos_checks in ((TRAVA, False), (".github/workflows/x.yml", True)):
            with self.subTest(arquivo):
                texto = self.parado(arquivo, corpo=f"{ADIA}\nTrava: remove o teto de rodadas\n")
                self.assertEqual({estado.PESSOA}, self.nomes())
                self.assertIn("ver o mapa andar na próxima spec", texto)
                self.assertIn("autoriza mudar uma trava da Fábrica. O que muda: remove o teto de rodadas.", texto)
                self.assertEqual(dos_checks, travas.CHECKS_DA_PROPOSTA in texto)

    def test_check_ainda_rodando_ou_registro_vermelho_nao_tira_a_pergunta_do_dono(self):
        prontos = [check("Auditoria de dependências"), check("Registro da PR", "failure")]
        for freios in (check("Freios"), dict(check("Freios", None), status="in_progress")):
            with self.subTest(freios["status"]):
                self.parado(checks=[freios, *prontos])
                self.assertEqual({estado.PESSOA}, self.nomes())

    def test_sem_trava_a_pergunta_fala_so_da_prova(self):
        self.assertNotIn("O mesmo sim", self.parado())

    def test_pergunta_que_veio_de_antes_nao_solta_com_commit_novo(self):
        antes = oficial(head=VELHO, achado=ACHADO, pessoa="sim")
        texto = self.parado(GRAVE_FORA_DA_FABRICA, revisoes=[antes, parecer()])
        self.assertIn("responde ao parecer anterior: o registro de revisão diz Exige pessoa: sim.", texto)
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.assertEqual(espera_sim.SO_O_SIM, espera_sim.anotada(self.api.comentarios)[3])

    def test_faltando_mais_alguma_coisa_o_destino_nao_muda(self):
        vermelho = [check("Freios", "failure"), check("Auditoria de dependências"), check("Registro da PR")]
        casos = {
            "check vermelho": dict(checks=vermelho),
            "check cancelado": dict(checks=[check("Freios", "cancelled"), *vermelho[1:]]),
            "segundo check cancelado": dict(checks=[check("Freios"), check("Auditoria de dependências", "timed_out")]),
            "registro incompleto": dict(corpo=ADIA.replace("Closes", "Ver")),
            "dúvida do revisor": dict(revisoes=[parecer(pessoa="dúvida")]),
            "link simbólico": dict(arvore=[{"mode": "120000", "path": GRAVE}]),
            "prova ausente": dict(corpo=SEM_PROVA),
        }
        for nome, caso in casos.items():
            with self.subTest(nome):
                self.parado(**caso)
                self.assertNotIn(estado.PESSOA, self.nomes())
                self.assertIsNone(espera_sim.anotada(self.api.comentarios))

    def test_trava_sem_revisor_independente_continua_com_o_chief(self):
        dados = parecer()
        chief = dict(dados, body=dados["body"].replace("agent-review (execução 1)", "chief"))
        self.parado(TRAVA, revisoes=[chief])
        self.assertNotIn(estado.PESSOA, self.nomes())
        self.assertNotIn(HEAD, str(espera_sim.anotada(self.api.comentarios)))
