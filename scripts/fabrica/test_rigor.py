import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import entrada, passo, rigor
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


def medida(aprovada=True, sem_medida=False, conclusao="success"):
    passos = [(rigor.APROVADA, aprovada), (rigor.SEM_MEDIDA, sem_medida)]
    return {
        "name": "mutacao / medir",
        "conclusion": conclusao,
        "html_url": "https://github.com/x/actions/runs/500/job/1",
        "steps": [{"name": nome, "conclusion": "success" if feito else "skipped"} for nome, feito in passos],
    }


class Protegida(GitHub):
    def __init__(self, arquivo):
        super().__init__()
        self.arquivos = [{"filename": arquivo}]
        self.revisoes = [oficial()]
        self.medida = medida()
        self.comentarios = []

    def pedir(self, metodo, caminho, corpo=None):
        if "runs?head_sha=" in caminho:
            return {"workflow_runs": [{"id": 500}] if self.medida else []}
        if caminho.startswith("actions/runs/500/jobs"):
            return {"jobs": [self.medida]}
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

    def test_sem_mutacao_aprovada_nao_mescla(self):
        for caso, feita, motivo in (
            ("não mediu", None, "não medida"),
            ("sobreviventes", medida(aprovada=False), "não aprovada"),
            ("job vermelho", medida(conclusao="failure"), "não aprovada"),
        ):
            with self.subTest(caso):
                api = Protegida(COMUM)
                api.medida = feita
                self.assertEqual([], self.etiquetas(self.rodar(api)))
                self.assertIn(motivo, self.parada(api))

    def test_linguagem_sem_medida_fica_registrada_uma_vez(self):
        api = Protegida(COMUM)
        api.medida = medida(sem_medida=True)
        self.assertIn(ARMA, self.rodar(api))
        self.rodar(api)
        self.assertEqual(1, len(api.comentarios))
        self.assertIn(f"mutacao-sem-medida {HEAD}", api.comentarios[0]["body"])

    def test_fluxo_da_proposta_nao_mescla(self):
        api = Protegida(FLUXO)
        api.revisoes = [oficial(1), oficial(2)]
        self.rodar(api)
        self.assertIn("fluxo da própria proposta", self.parada(api))

    def test_prova_grave_continua_exigida(self):
        api = Protegida("scripts/fabrica/passo.py")
        api.revisoes = [oficial(1), oficial(2)]
        api.pr["body"] = api.pr["body"].partition("## Prova real")[0]
        self.rodar(api)
        self.assertIn("Registre a prova", self.parada(api))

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


class Medida(unittest.TestCase):
    def ler(self, **dados):
        with tempfile.TemporaryDirectory() as pasta:
            entrada_, saida, resumo = (Path(pasta, nome) for nome in ("m.json", "saida", "resumo"))
            entrada_.write_text(json.dumps(dados), encoding="utf-8")
            with mock.patch.object(rigor.relatorio, "texto", return_value="relatório"):
                with mock.patch.object(rigor.relatorio, "codigo_de_saida", side_effect=lambda d: d["codigo"]):
                    rigor.main([str(entrada_), str(saida), str(resumo)])
            return saida.read_text(encoding="utf-8").split()

    def test_saidas_do_passo(self):
        self.assertEqual(["aprovada=sim", "sem_medida=nao"], self.ler(codigo=0, nao_conferidos=[]))
        self.assertEqual(["aprovada=nao", "sem_medida=sim"], self.ler(codigo=1, nao_conferidos=["a.sh"]))


if __name__ == "__main__":
    unittest.main()
