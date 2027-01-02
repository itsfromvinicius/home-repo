import itertools
import re
import unittest
from unittest import mock

from scripts.fabrica import entrada, passo, rigor, travas
from scripts.fabrica.test_passo import ACHADO, HEAD, RAMO, VELHO, GitHub, registro
from scripts.freios.github_api import corpos_em_ordem

COMUM = "docs/agents/fluxo-de-teste.md"
DA_FABRICA = "scripts/fabrica/x.py"
FLUXO = ".github/workflows/x.yml"
MARCA = "<!-- fabrica:sim-do-conserto -->"
MARCADO = f"{MARCA}\nO que muda: x"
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

    def reprovada(self, achado=ACHADO, pessoa="não", arquivo=DA_FABRICA):
        api = Protegida(arquivo)
        api.revisoes = [oficial(achado=achado, pessoa=pessoa)]
        return api

    def test_achado_da_fabrica_vai_ao_robo_mesmo_com_exige_pessoa(self):
        for pessoa in ("não", "sim", "dúvida"):
            with self.subTest(pessoa=pessoa):
                api = self.reprovada(pessoa=pessoa)
                self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))

    def test_depois_do_conserto_pede_duas_revisoes_e_depois_o_dono(self):
        api = self.reprovada(pessoa="sim")
        api.execucoes["agent-implement-pr.yml"] = ["success"]
        api.revisoes = [oficial(head=VELHO, achado=ACHADO, pessoa="sim")]
        self.assertEqual(["agent:review"], self.etiquetas(self.rodar(api, "agent-implement-pr.yml")))
        api.revisoes.append(oficial(2))
        self.assertNotIn(ARMA, self.rodar(api))
        api.revisoes.append(oficial(4))
        chamadas = self.rodar(api)
        self.assertNotIn(ARMA, chamadas)
        self.assertEqual(["needs-a-human"], self.etiquetas(chamadas))
        self.assertIn("Exige pessoa: sim", self.parada(api))

    def test_sim_do_dono_no_head_libera_depois_do_conserto(self):
        api = self.reprovada()
        api.revisoes = [oficial(head=VELHO, achado=ACHADO, pessoa="sim"), com_sim(), oficial(1), oficial(2)]
        self.assertIn(ARMA, self.rodar(api))

    def test_duvida_antiga_nao_trava_pr_comum(self):
        api = self.reprovada(arquivo=COMUM)
        api.revisoes = [oficial(head=VELHO, achado=ACHADO, pessoa="dúvida"), oficial(1)]
        self.assertIn(ARMA, self.rodar(api))

    def test_achado_que_o_robo_nao_alcanca_fica_com_o_chief(self):
        arquivos = (".github/workflows/x.yml", ".github/actions/x/action.yml", "./.github/x/../Workflows/x.yml")
        for arquivo in arquivos:
            with self.subTest(arquivo=arquivo):
                mistos = ACHADO + "\n" + ACHADO.replace("Achado 1: scripts/x.py", f"Achado 2: {arquivo}")
                api = self.reprovada(achado=mistos)
                api.revisoes[0]["body"] = api.revisoes[0]["body"].replace("Achados: 1", "Achados: 2")
                self.assertEqual(["agent:blocked"], self.etiquetas(self.rodar(api)))
                aviso = self.parada(api)
                self.assertIn("arquivo que o robô não altera", aviso)
                self.assertIn("Quem resolve: chief", aviso)

    def test_historico_grava_o_motivo_real(self):
        api = self.reprovada(achado=ACHADO.replace("scripts/x.py", ".github/workflows/x.yml"))
        corpos = [args[-1] for args in self.rodar(api) if args[:2] == ("pr", "comment")]
        self.assertEqual(1, len(corpos))
        self.assertNotIn("a execução falhou", corpos[0])
        self.assertIn("achado em arquivo que o robô não altera", corpos[0])

    def test_achado_em_trava_instrucao_ou_de_seguranca_vai_ao_robo(self):
        reservado = "- Achado 1: segurança | Repetição: 5 | Perigo: 3 | Nota: 15"
        arquivos = ("scripts/freios/x.py", "scripts/fabrica/passo.py", ".githooks/x", ".claude/x", ".pi/x", "AGENTS.md")
        for achado in (reservado, *(ACHADO.replace("scripts/x.py", nome) for nome in arquivos)):
            with self.subTest(achado):
                self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(self.reprovada(achado=achado))))

    def test_conserto_de_seguranca_sem_liberacao_pede_revisao_e_nao_mescla(self):
        api = Protegida(DA_FABRICA)
        reservado = "- Achado 1: segurança | Repetição: 5 | Perigo: 3 | Nota: 15"
        api.revisoes = [oficial(1, head=VELHO, achado=reservado)]
        chamadas = self.rodar(api)
        self.assertEqual(["agent:review"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)

    def test_registro_de_achados_ilegivel_fica_com_o_chief(self):
        for achado in ("- Achado 1: solto", ACHADO.replace("Nota: 15", "Nota: 1")):
            with self.subTest(achado=achado):
                api = self.reprovada(achado=achado)
                self.assertEqual(["agent:blocked"], self.etiquetas(self.rodar(api)))

    def test_pergunta_de_produto_e_porta_sem_volta_vao_antes_ao_dono(self):
        produto = self.reprovada(pessoa="sim")
        corpo = produto.revisoes[0]["body"].replace("Muda o produto: não", "Muda o produto: sim")
        produto.revisoes[0]["body"] = corpo
        porta = self.reprovada()
        porta.pr["body"] = porta.pr["body"].replace("two-way", "one-way")
        for nome, api in (("produto", produto), ("porta", porta)):
            with self.subTest(nome=nome):
                self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))
                self.parada(api)

    def test_teto_de_voltas_continua(self):
        api = self.reprovada(pessoa="sim")
        api.execucoes["agent-implement-pr.yml"] = ["success", "success"]
        self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_porta_de_entrada_aceita_so_o_conserto_permitido(self):
        casos = (
            ("fábrica", DA_FABRICA, ACHADO, True),
            ("achado em trava", DA_FABRICA, ACHADO.replace("scripts/x.py", "scripts/freios/x.py"), True),
            ("achado em fluxo", DA_FABRICA, ACHADO.replace("scripts/x.py", FLUXO), False),
            ("sem achado", DA_FABRICA, "", True),
        )
        for nome, arquivo, achado, aceita in casos:
            with self.subTest(nome=nome):
                api = self.reprovada(achado=achado, pessoa="sim", arquivo=arquivo)
                lido = {
                    "repos/o/r/pulls/12": api.pr,
                    "repos/o/r/pulls/12/files?per_page=100": api.arquivos,
                    "repos/o/r/issues/12/comments?per_page=100": [],
                    "repos/o/r/pulls/12/reviews?per_page=100": api.revisoes,
                }
                with (
                    mock.patch.object(entrada, "gh", return_value=api.pr),
                    mock.patch.object(entrada, "paginas", side_effect=lido.__getitem__),
                    mock.patch.object(entrada.porteiro, "parada", return_value=False),
                ):
                    motivo = entrada.conferir_lista("o/r", "repos/o/r/pulls/12", api.pr, "agent:implement")
                self.assertEqual(aceita, motivo is None, motivo)

    def test_fabrica_limpa_mescla_com_uma_revisao(self):
        chamadas = self.rodar(Protegida(DA_FABRICA))
        self.assertIn(ARMA, chamadas)
        self.assertEqual([], self.etiquetas(chamadas))

    def test_quem_achou_nao_aprova_o_conserto(self):
        api = Protegida(DA_FABRICA)
        api.revisado = HEAD
        api.revisoes = [oficial(1, head=VELHO, achado=ACHADO), oficial(1)]
        chamadas = self.rodar(api)
        self.assertEqual(["agent:review"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)
        api.revisoes.append(oficial(2))
        self.assertIn(ARMA, self.rodar(api))

    def test_nova_revisao_respeita_o_teto(self):
        api = Protegida(DA_FABRICA)
        api.revisoes = [oficial(1, head=VELHO, achado=ACHADO), oficial(1)]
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
        self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))
        self.assertFalse(api.comentarios)

    def test_veto_em_pr_protegida_so_comenta(self):
        api = Protegida(COMUM)
        api.revisoes.append(dict(oficial(), body=f"Correção do registro {HEAD}"))
        self.assertEqual([], self.etiquetas(self.rodar(api)))
        self.assertIn("Confira o veto", self.parada(api))

    def test_crew_do_ramo_do_repo_nao_conta_como_protegido(self):
        api = Protegida("scripts/crew_x.py")
        api.revisoes = [oficial(pessoa="sim")]
        self.assertEqual(["needs-a-human"], self.etiquetas(self.rodar(api)))

    def test_bloqueio_etiqueta_no_push_e_so_avisa_na_retomada(self):
        for acao, etiquetas in (("synchronize", ["agent:blocked"]), ("retomar", [])):
            with self.subTest(acao=acao), mock.patch.object(passo, "autorizada", return_value=True):
                api = Protegida(COMUM)
                api.revisoes = [oficial(pessoa="dúvida")]
                self.assertEqual(etiquetas, self.etiquetas(self.rodar(api, acao)))

    def test_pede_pessoa_diz_o_ultimo_valor(self):
        registros = corpos_em_ordem([oficial(1, pessoa="sim"), oficial(2, pessoa="dúvida")])
        self.assertTrue(rigor.pede_pessoa(registros, HEAD).endswith("dúvida"))

    def test_mudanca_de_trava_pede_o_sim_do_dono(self):
        arquivos = (
            "scripts/fabrica/porteiro.py",
            "scripts/fabrica/travas.py",
            "scripts/fabrica/rigor.py",
            "scripts/fabrica/passo.py",
            "scripts/fabrica/escolha_do_passo.py",
            "scripts/fabrica/entrada.py",
            "scripts/fabrica/laco.py",
            "scripts/fabrica/puro.py",
            "scripts/fabrica/recibo.py",
            "scripts/fabrica/tentativas.py",
            "scripts/fabrica/destravar.py",
            "scripts/fabrica/vermelho.py",
            "scripts/freios/x.py",
            "scripts/mutar/ordem.py",
            "scripts/Freios/x.py",
            "scripts/fabrica/entrega.py",
            ".github/dependabot.yml",
            ".githooks/pre-commit",
            ".claude/settings.json",
        )
        casos = (("sem sim", [], False), ("outro head", [com_sim(VELHO)], False), ("com sim", [com_sim()], True))
        for arquivo, (nome, extra, mescla) in itertools.product(arquivos, casos):
            with self.subTest(arquivo=arquivo, caso=nome):
                api = Protegida(arquivo)
                api.revisoes = [*extra, oficial(1), oficial(2)]
                chamadas = self.rodar(api)
                self.assertEqual(mescla, ARMA in chamadas)
                self.assertEqual([] if mescla else ["needs-a-human"], self.etiquetas(chamadas))
                texto = "".join(item["body"] for item in api.comentarios)
                self.assertEqual(not mescla, "muda uma trava da Fábrica: falta o sim do dono" in texto)
                self.assertEqual(not mescla, "Quem resolve: chief" in texto)

    def conserto(self, arquivo, frase="afrouxa: aceita texto maior", marca=MARCA):
        api = Protegida(arquivo)
        corpo = f"{marca}\nO que muda: {frase}\n\nresto"
        api.comentarios = [dict(oficial(), body=corpo, id=0, user={"login": "dono"})]
        return api

    def test_config_e_instrucao_dos_agentes_esperam_o_sim_venham_de_onde_vierem(self):
        for arquivo in (
            ".pi/extensions/x.ts",
            ".mcp.json",
            ".sandcastle/x",
            "AGENTS.md",
            "CLAUDE.md",
            "docs/CLAUDE.md",
            "CODING_STANDARDS.md",
            ".agents/skills/x/SKILL.md",
        ):
            for origem, api in (("implement", Protegida(arquivo)), ("conserto", self.conserto(arquivo))):
                with self.subTest(arquivo=arquivo, origem=origem):
                    self.assertNotIn(ARMA, self.rodar(api))
                    self.assertIn("falta o sim do dono", self.parada(api))
                    api.revisoes = [com_sim(), oficial(2)]
                    self.assertIn(ARMA, self.rodar(api))
        self.assertIn(ARMA, self.rodar(self.conserto(DA_FABRICA)))

    def test_marca_de_conserto_antiga_ainda_diz_o_que_muda(self):
        antiga = MARCA.replace(" -->", " instrucao=sim -->")
        for marca in (MARCA, antiga):
            api = self.conserto("AGENTS.md", marca=marca)
            self.rodar(api)
            self.assertIn("O que muda: afrouxa: aceita texto maior.", self.parada(api))

    def test_pedido_de_sim_diz_o_que_muda(self):
        api = self.conserto("scripts/freios/x.py", "aperta: recusa link solto")
        self.rodar(api)
        self.assertIn("O que muda: aperta: recusa link solto.", self.parada(api))
        for corpo, dito in (("- **Muda:** barra arquivo grande", "barra arquivo grande"), ("", "a PR não diz")):
            with self.subTest(dito):
                api = Protegida("scripts/freios/x.py")
                api.pr["body"] = re.sub(r"(?m)^.*\bMuda:.*$", corpo, api.pr["body"])
                self.rodar(api)
                self.assertIn(f"O que muda: {dito}", self.parada(api))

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
        for nome in ("scripts/mutar/equivalentes.json", "scripts/mutar/equivalentes/scripts__a.py.json"):
            with self.subTest(nome=nome):
                api = Protegida(nome)
                api.revisoes = [oficial(1), oficial(2)]
                self.assertIn(ARMA, self.rodar(api))

    def test_quem_dispara_confere_e_conta_as_rodadas_pede_o_sim(self):
        for nome in ("rodadas.py", "pedido_da_pr.py", "disparo.py", "sino.py", "cercar.py", "leitor_de_fluxo.sh"):
            for origem, registros in (("implement", []), ("conserto", [MARCADO])):
                with self.subTest(nome=nome, origem=origem):
                    dados = {"arquivos": [f"scripts/fabrica/{nome}"], "registros": registros}
                    self.assertTrue(travas.pede_sim(dados))
                    dados["arquivos"] = ["scripts/fabrica/medicao.py"]
                    self.assertFalse(travas.pede_sim(dados))

    def test_o_resto_da_mutacao_continua_na_trava(self):
        for nome in (
            "scripts/mutar/relatorio.py",
            "scripts/mutar/outra.json",
            "scripts/mutar/equivalentes/sub/a.py.json",
            "scripts/mutar/equivalentes/a.py",
            "scripts/mutar/equivalentes/a.json.py",
        ):
            with self.subTest(nome=nome):
                self.assertTrue(travas.muda_trava([nome]))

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


if __name__ == "__main__":
    unittest.main()
