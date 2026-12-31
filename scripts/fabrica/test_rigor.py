import itertools
import unittest
from unittest import mock

from scripts.fabrica import entrada, passo, rigor, travas
from scripts.fabrica.test_passo import ACHADO, HEAD, RAMO, VELHO, GitHub, registro
from scripts.freios.github_api import corpos_em_ordem

COMUM = "docs/agents/fluxo-de-teste.md"
DA_FABRICA = "scripts/fabrica/x.py"
FLUXO = ".github/workflows/x.yml"
ARMA = ("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)


def oficial(revisor=1, head=HEAD, achado="", pessoa="não"):
    dados = registro(head, achado=achado)
    corpo = dados["body"].replace("(execução 1)", f"(execução {revisor})")
    return dict(dados, body=corpo.replace("Exige pessoa: não", f"Exige pessoa: {pessoa}"), commit_id=head)


def com_sim(head=HEAD):
    dados = oficial(3, head=head)
    corpo = dados["body"].replace("Exige pessoa: não", "Exige pessoa: sim\nSim do dono: autorizo")
    return dict(dados, body=f"Registro de revisão independente\n\n{corpo}")


class Protegida(GitHub):
    def __init__(self, arquivo):
        super().__init__()
        self.arquivos = [{"filename": arquivo}]
        self.revisoes = [oficial()]
        self.comentarios = []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST" and caminho == "issues/12/comments":
            autor = {"login": "github-actions[bot]"}
            return self.comentarios.append(dict(corpo, id=len(self.comentarios), user=autor))
        if metodo == "PATCH":
            return self.comentarios[int(caminho.rsplit("/", 1)[1])].update(corpo)
        return super().pedir(metodo, caminho, corpo)

    def todas(self, caminho):
        if caminho == "issues/12/comments":
            return self.comentarios
        return super().todas(caminho)


class Caminho(unittest.TestCase):
    def setUp(self):
        self.gh = self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))

    def rodar(self, api, fluxo="agent-review.yml"):
        self.gh.reset_mock()
        passo.continuar(api, RAMO, fluxo)
        return [chamada.args for chamada in self.gh.call_args_list]

    def etiquetas(self, chamadas):
        return [args[-1] for args in chamadas if "--add-label" in args]

    def parada(self, api):
        self.assertNotIn(ARMA, self.gh.call_args_list)
        return "\n".join(item["body"] for item in api.comentarios)

    def test_limpa_mescla_sozinha(self):
        api = Protegida(COMUM)
        self.assertEqual([ARMA], self.rodar(api))
        self.assertEqual([], api.comentarios)

    def test_achado_fora_da_fabrica_passa_por_implement_e_nova_revisao(self):
        api = Protegida(COMUM)
        api.revisoes = [oficial(achado=ACHADO)]
        self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))
        api.execucoes["agent-implement-pr.yml"] = ["success"]
        api.revisoes = [oficial(head=VELHO, achado=ACHADO)]
        self.assertEqual(["agent:review"], self.etiquetas(self.rodar(api, "agent-implement-pr.yml")))
        api.revisoes.append(oficial(2))
        self.assertEqual([ARMA], [tuple(a) for a in self.rodar(api)])

    def test_achado_da_fabrica_avisa_o_chief_sem_robo(self):
        api = Protegida(DA_FABRICA)
        api.revisoes = [oficial(achado=ACHADO)]
        self.assertEqual([], self.etiquetas(self.rodar(api)))
        aviso = self.parada(api)
        self.assertIn("o robô não conserta", aviso)
        self.assertIn(DA_FABRICA, aviso)
        self.assertIn("Quem resolve: chief", aviso)

    def test_fabrica_limpa_pede_a_segunda_revisao_no_mesmo_head(self):
        api = Protegida(DA_FABRICA)
        api.revisado = HEAD
        chamadas = self.rodar(api)
        self.assertEqual(["agent:review"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)
        api.revisoes.append(oficial(1))
        self.assertEqual(["agent:review"], self.etiquetas(self.rodar(api)))
        api.revisoes.append(oficial(2))
        self.assertIn(ARMA, self.rodar(api))

    def test_segunda_revisao_respeita_o_teto(self):
        api = Protegida(DA_FABRICA)
        api.execucoes["agent-review.yml"] = ["success"] * 4
        self.assertEqual(["agent:blocked"], self.etiquetas(self.rodar(api)))
        self.assertIn("teto de rodadas", self.parada(api))

    def test_fluxo_da_proposta_nao_mescla(self):
        api = Protegida(FLUXO)
        api.revisoes = [oficial(1), oficial(2)]
        self.rodar(api)
        self.assertIn("fluxo da própria proposta", self.parada(api))

    def test_prova_grave_continua_exigida(self):
        api = Protegida("scripts/fabrica/passo.py")
        api.revisoes = [oficial(1), oficial(2)]
        api.pr["body"] = api.pr["body"].partition("## Prova real")[0]
        self.assertEqual(["agent:blocked"], self.etiquetas(self.rodar(api)))
        aviso = self.parada(api)
        self.assertIn('seção "Prova real"', aviso)
        self.assertIn("Quem resolve: chief", aviso)

    def test_veto_em_pr_protegida_so_comenta(self):
        api = Protegida(COMUM)
        api.revisoes.append(dict(oficial(), body=f"Correção do registro {HEAD}"))
        self.assertEqual([], self.etiquetas(self.rodar(api)))
        self.assertIn("Confira o veto", self.parada(api))

    def test_crew_do_ramo_do_repo_nao_conta_como_protegido(self):
        api = Protegida("scripts/crew_x.py")
        api.revisoes = [oficial(pessoa="sim")]
        self.assertEqual([], self.etiquetas(self.rodar(api)))

    def test_bloqueio_etiqueta_no_push_e_so_avisa_na_retomada(self):
        for acao, etiquetas in (("synchronize", ["agent:blocked"]), ("retomar", [])):
            with self.subTest(acao=acao), mock.patch.object(passo, "autorizada", return_value=True):
                api = Protegida(COMUM)
                api.revisoes = [oficial(pessoa="sim")]
                self.assertEqual(etiquetas, self.etiquetas(self.rodar(api, acao)))

    def test_segunda_conta_so_revisao_deste_commit_no_github(self):
        for commit in ("0" * 40, "f" * 40):
            with self.subTest(commit=commit[0]):
                registros = corpos_em_ordem([oficial(1), dict(oficial(2), commit_id=commit)])
                self.assertTrue(rigor.falta_da_segunda(registros, [DA_FABRICA], HEAD))
        tres = corpos_em_ordem([oficial(1), oficial(2), oficial(3)])
        self.assertFalse(rigor.falta_da_segunda(tres, [DA_FABRICA], HEAD))

    def test_pede_pessoa_diz_o_ultimo_valor(self):
        registros = corpos_em_ordem([oficial(1, pessoa="sim"), oficial(2, pessoa="dúvida")])
        self.assertTrue(rigor.pede_pessoa(registros, HEAD).endswith("dúvida"))

    def test_mudanca_de_trava_pede_o_sim_do_dono(self):
        arquivos = (
            "scripts/fabrica/porteiro.py",
            "scripts/fabrica/travas.py",
            "scripts/fabrica/rigor.py",
            "scripts/fabrica/passo.py",
            "scripts/fabrica/entrada.py",
            "scripts/freios/x.py",
            "scripts/mutar/ordem.py",
            "scripts/Freios/x.py",
        )
        casos = (("sem sim", [], False), ("outro head", [com_sim(VELHO)], False), ("com sim", [com_sim()], True))
        for arquivo, (nome, extra, mescla) in itertools.product(arquivos, casos):
            with self.subTest(arquivo=arquivo, caso=nome):
                api = Protegida(arquivo)
                api.revisoes = [*extra, oficial(1), oficial(2)]
                chamadas = self.rodar(api)
                self.assertEqual(mescla, ARMA in chamadas)
                self.assertEqual([], self.etiquetas(chamadas))
                texto = "".join(item["body"] for item in api.comentarios)
                self.assertEqual(not mescla, "muda uma trava da Fábrica: falta o sim do dono" in texto)
                self.assertEqual(not mescla, "Quem resolve: chief" in texto)

    def test_trava_renomeada_conta_pelo_nome_antigo(self):
        api = Protegida("scripts/outra.py")
        api.arquivos[0]["previous_filename"] = "scripts/fabrica/porteiro.py"
        api.revisoes = [oficial(1), oficial(2)]
        self.rodar(api)
        self.assertIn("falta o sim do dono", self.parada(api))

    def test_crew_de_ramo_do_repo_nao_e_protegido_nem_fora_da_implementacao(self):
        api = Protegida("scripts/crew_x.py")
        pr = dict(api.pr, head=dict(api.pr["head"], ref="pi/x"))
        self.assertFalse(travas.protegida(api, pr, {"arquivos": ["scripts/crew_x.py"]}))

    def test_so_os_equivalentes_da_mutacao_nao_pedem_o_sim(self):
        api = Protegida("scripts/mutar/equivalentes.json")
        api.revisoes = [oficial(1), oficial(2)]
        self.assertIn(ARMA, self.rodar(api))

    def test_check_vermelho_nao_mescla(self):
        api = Protegida(COMUM)
        api.checks[0]["conclusion"] = "failure"
        self.assertNotIn(ARMA, self.rodar(api))

    def test_decisao_de_pessoa_bloqueia_com_motivo(self):
        for valor in ("sim", "dúvida"):
            for achado in ("", ACHADO):
                with self.subTest(valor=valor, achado=bool(achado)):
                    api = Protegida(COMUM)
                    api.revisoes = [oficial(achado=achado, pessoa=valor)]
                    etiquetas = self.etiquetas(self.rodar(api))
                    self.assertNotIn("agent:implement", etiquetas)
                    self.assertTrue(set(etiquetas) <= {"agent:blocked", "needs-a-human"} and etiquetas, etiquetas)
                    self.parada(api)

    def test_limpo_do_workflow_espera_a_segunda(self):
        for arquivo, revisoes, esperado in (
            (COMUM, [oficial()], True),
            (DA_FABRICA, [oficial()], False),
            (DA_FABRICA, [oficial(1), oficial(2)], True),
        ):
            with self.subTest(arquivo=arquivo, revisoes=len(revisoes)):
                registros = corpos_em_ordem(revisoes)
                falta = rigor.falta_da_segunda(registros, [arquivo], HEAD)
                self.assertEqual(esperado, not falta)


if __name__ == "__main__":
    unittest.main()
