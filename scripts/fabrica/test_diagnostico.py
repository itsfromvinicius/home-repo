import io
import json
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts.fabrica import diagnostico as d


def runner(texto):
    return f"job\tpasso\t2026-12-31T10:00:00.0000000Z {texto}"


def execucao(*textos, passo="passo", evento="pull_request", ramo="pi/x", conclusao="failure"):
    return d.Execucao(evento, ramo, conclusao, frozenset({passo}), "\n".join(map(runner, textos)))


def diagnosticar(*textos, **campos):
    achado = d.diagnosticar(execucao(*textos, **campos))
    return achado.causa, achado.chave


class CadaCausaDaTabela(unittest.TestCase):
    def test_cada_causa_leva_ao_destino_da_tabela(self):
        esperados = {
            d.PASSAGEIRA: "repetir uma vez",
            d.RAMO_ATRASADO: "atualizar o ramo",
            d.CONFLITO: "agent:update-branch",
            d.REPROVADO: "agent:implement",
            d.DEFEITO: "issue",
            d.DECISAO: "perguntar",
            d.TETO: "revisão independente fora do robô",
            d.SEM_REGISTRO: "quem prova e registra",
            d.SEM_SIM: "pergunta curta ao dono",
            d.SEM_COMMIT: "avisar o chief",
            d.DESCONHECIDA: "avisar o chief",
        }
        self.assertEqual(set(esperados), set(d.DESTINOS))
        for causa, trecho in esperados.items():
            with self.subTest(causa=causa):
                self.assertIn(trecho, d.Diagnostico(causa, "", "").destino)

    def test_cota_maquina_e_rede_sao_passageiras(self):
        cota = ("│  You've hit your weekly limit · resets 6am (UTC)", "AgentError: claude-code exited with code 1:")
        self.assertEqual((d.PASSAGEIRA, "cota"), diagnosticar(*cota, passo="Build the ticket", evento="issues"))
        maquina = "##[error]The runner has received a shutdown signal."
        self.assertEqual((d.PASSAGEIRA, "maquina"), diagnosticar(maquina))
        rede = "fatal: unable to access 'x': Could not resolve host: github.com"
        self.assertEqual((d.PASSAGEIRA, "rede"), diagnosticar(rede))

    def test_frase_de_cota_sem_o_agente_cair_nao_repete(self):
        self.assertEqual(d.DESCONHECIDA, diagnosticar("│  You've hit your weekly limit")[0])

    def test_workflow_velho_com_codigo_novo_atualiza_o_ramo(self):
        achado = diagnosticar("Missing required env var: PROTEGIDA", passo=d.REVISAO)
        self.assertEqual((d.RAMO_ATRASADO, "workflow-velho"), achado)

    def test_variavel_ausente_fora_de_pr_nao_e_ramo_atrasado(self):
        achado = diagnosticar("Missing required env var: PROTEGIDA", passo=d.REVISAO, evento="workflow_dispatch")
        self.assertEqual(d.DESCONHECIDA, achado[0])

    def test_conflito_pede_atualizacao_do_ramo(self):
        achado = diagnosticar("CONFLICT (content): Merge conflict in docs/a.md")
        self.assertEqual((d.CONFLITO, "conflito"), achado)

    def test_teste_reprovado_na_pr_volta_para_a_implementacao(self):
        self.assertEqual((d.REPROVADO, "teste"), diagnosticar("FAILED (errors=1, skipped=89)"))

    def test_teste_que_cai_na_principal_e_defeito_e_nao_culpa_da_pr(self):
        achado = diagnosticar("FAILED (errors=1, skipped=89)", evento="push", ramo="main")
        self.assertEqual((d.DEFEITO, "teste-na-principal"), achado)

    def test_so_push_na_principal_faz_do_teste_um_defeito(self):
        for evento, ramo in (
            ("issues", "main"),
            ("workflow_dispatch", "main"),
            ("push", "etapa/1"),
            ("push", "pi/x"),
        ):
            with self.subTest(evento=evento, ramo=ramo):
                achado = diagnosticar("FAILED (errors=1)", evento=evento, ramo=ramo)
                self.assertEqual(d.DESCONHECIDA, achado[0])

    def test_conclusao_diferente_de_startup_failure_nao_e_workflow_invalido(self):
        self.assertEqual(d.DESCONHECIDA, diagnosticar(conclusao="timed_out")[0])

    def test_conflito_em_pasta_somente_leitura_e_defeito_e_nao_novo_pedido(self):
        erro = "│  OSError: [Errno 30] Read-only file system"
        achado = diagnosticar("CONFLICT (content): x", erro, passo=d.ATUALIZACAO, evento="workflow_dispatch")
        self.assertEqual((d.DEFEITO, "somente-leitura"), achado)

    def test_outros_defeitos_da_fabrica(self):
        ausente = "/usr/bin/python3: No module named scripts.fabrica.estado"
        self.assertEqual((d.DEFEITO, "modulo-ausente"), diagnosticar(ausente))
        registro = "##[error]o registrador não confirmou a publicação"
        self.assertEqual((d.DEFEITO, "registro-nao-publicado"), diagnosticar(registro))
        self.assertEqual((d.DEFEITO, "workflow-invalido"), diagnosticar(conclusao="startup_failure"))

    def test_regra_e_segredo_param_para_perguntar(self):
        regra = "##[error]The agent changed .github, which the factory does not push."
        self.assertEqual((d.DECISAO, "regra-ou-segredo"), diagnosticar(regra, "FAILED (errors=1)"))
        segredo = "Missing required env var: CLAUDE_CODE_OAUTH_TOKEN"
        self.assertEqual(d.DECISAO, diagnosticar(segredo, passo=d.REVISAO)[0])
        self.assertEqual(d.DECISAO, diagnosticar(regra, passo=d.ATUALIZACAO)[0])

    def test_causa_nao_reconhecida_nao_e_adivinhada(self):
        erro = "##[error]codigo 124"
        achado = d.diagnosticar(execucao(erro, passo="Build the ticket"))
        self.assertEqual(d.DESCONHECIDA, achado.causa)
        self.assertEqual("desconhecida: Build the ticket", achado.chave)
        self.assertEqual(erro, achado.evidencia)
        self.assertEqual("parar e avisar o chief com o log", achado.destino)


class LogEDado(unittest.TestCase):
    def test_eco_do_script_e_ambiente_nao_contam(self):
        eco = '\x1b[36;1mecho "##[error]The agent changed .github, which the factory does not push."\x1b[0m'
        ambiente = "  MOTIVO: Missing required env var: PROTEGIDA"
        self.assertEqual(d.DESCONHECIDA, diagnosticar(eco, ambiente, passo=d.REVISAO)[0])

    def test_prosa_do_agente_na_atualizacao_nao_escolhe_destino(self):
        prosa = ("Error: não fiz o merge.", "FAILED (errors=1)", "CONFLICT (content): x")
        self.assertEqual(d.DESCONHECIDA, diagnosticar(*prosa, passo=d.ATUALIZACAO)[0])

    def test_cor_e_marca_de_inicio_nao_escondem_o_erro(self):
        log = "job\tpasso\t﻿2026-12-31T10:00:00.1Z \x1b[31mFAILED (failures=2)\x1b[0m"
        achado = d.diagnosticar(d.Execucao("pull_request", "pi/x", "failure", frozenset(), log))
        self.assertEqual("FAILED (failures=2)", achado.evidencia)

    def test_evidencia_tem_no_maximo_200_letras(self):
        achado = d.diagnosticar(execucao("##[error]" + "a" * 300))
        self.assertEqual(200, len(achado.evidencia))

    def test_tabulacao_dentro_da_mensagem_nao_corta_o_erro(self):
        achado = d.diagnosticar(execucao("##[error]antes\tdepois"))
        self.assertEqual("##[error]antes\tdepois", achado.evidencia)


HEAD = "a" * 40
CORPO = "- **Door:** two-way\n- **Falta provar:** o envio de verdade\n"
VERDES = [
    {"name": n, "status": "completed", "conclusion": "success", "started_at": "", "id": 1} for n in d.laco.DO_CODIGO
]


class ClienteFalso:
    repositorio = "dono/repo"

    def __init__(self, pr=None, checks=()):
        self.pr = {"number": 7, "mergeable": True, **(pr or {})}
        self.checks = list(checks)

    def pedir(self, metodo, caminho):
        if caminho.startswith("commits/"):
            return {"check_runs": self.checks}
        return self.pr


class CadaParadaDaTabela(unittest.TestCase):
    def parada(self, cliente, **mudancas):
        caso = {"clean": True, "teto": None, "corpo": CORPO, "ok": True, "etiquetas": ("agent:blocked",), **mudancas}
        dados = {
            "etiquetas": set(caso["etiquetas"]),
            "corpo": caso["corpo"],
            "registros": [],
            "head": HEAD,
            "arquivos": ["docs/a.md"],
            "autor": "autor",
            "base": "main",
        }
        with (
            patch.object(d.paradas.entrada, "clean", return_value=caso["clean"]),
            patch.object(d, "ler_pr", return_value=dados),
            patch.object(d.entrada, "clean", return_value=caso["clean"]),
            patch.object(d.entrada, "teto_da_pr", return_value=caso["teto"]) as self.teto,
            patch.object(d, "pr_lida") as self.lida,
            patch.object(d, "decidir", return_value=(caso["ok"], "Registro incompleto\ndetalhe")),
        ):
            return d.diagnosticar_parada(cliente, 7)

    def test_teto_de_rodadas_vai_para_revisao_fora_do_robo(self):
        achado = self.parada(ClienteFalso(), clean=False, teto="teto de rodadas da PR atingido")
        self.assertEqual((d.TETO, "teto-de-rodadas"), (achado.causa, achado.chave))

    def test_clean_sem_registro_vai_para_quem_registra(self):
        achado = self.parada(ClienteFalso(checks=VERDES), ok=False)
        self.assertEqual((d.SEM_REGISTRO, "Registro incompleto"), (achado.causa, achado.evidencia))

    def test_so_o_sim_do_dono_vira_pergunta_com_o_que_falta_provar(self):
        corpo = CORPO + "Exige pessoa: sim\n"
        achado = self.parada(ClienteFalso(checks=VERDES), corpo=corpo)
        self.assertEqual((d.SEM_SIM, "o envio de verdade"), (achado.causa, achado.evidencia))

    def test_pr_que_nasce_em_conflito_vai_para_atualizar_o_ramo(self):
        achado = self.parada(ClienteFalso({"mergeable": False}), etiquetas=())
        self.assertEqual((d.CONFLITO, "nasceu-em-conflito"), (achado.causa, achado.chave))

    def test_achado_de_revisao_sem_teto_pede_conserto(self):
        with patch.object(d, "veredito_que_reprova", return_value="FINDINGS"):
            achado = self.parada(ClienteFalso(), clean=False)
            esgotado = self.parada(ClienteFalso(), clean=False, teto="teto")
        self.assertEqual((d.REPROVADO, "achado-de-revisao"), (achado.causa, achado.chave))
        self.assertEqual(d.TETO, esgotado.causa)

    def test_o_teto_conta_revisao_ou_conserto_conforme_o_parecer(self):
        for veredito, pedido in ((None, "agent:review"), ("FINDINGS", "agent:implement")):
            with self.subTest(veredito), patch.object(d, "veredito_que_reprova", return_value=veredito):
                self.parada(ClienteFalso(), clean=False, teto="teto")
                self.assertEqual(pedido, self.teto.call_args.args[2])

    def test_pr_com_clean_nao_esta_no_teto(self):
        self.assertEqual(d.DESCONHECIDA, self.parada(ClienteFalso(checks=VERDES), teto="teto").causa)

    def test_sem_clean_ou_com_achado_nao_falta_so_o_registro(self):
        cliente = ClienteFalso(checks=VERDES)
        self.assertEqual(d.DESCONHECIDA, self.parada(cliente, clean=False, ok=False).causa)
        with patch.object(d, "veredito_que_reprova", return_value="NEEDS_HUMAN"):
            self.assertEqual(d.DESCONHECIDA, self.parada(cliente, ok=False).causa)

    def test_check_do_codigo_que_nao_passou_nao_falta_so_o_registro(self):
        casos = ({"conclusion": "failure"}, {"conclusion": "cancelled"}, {"status": "in_progress"})
        for mudanca in casos:
            with self.subTest(mudanca):
                checks = [dict(check, **mudanca) for check in VERDES]
                self.assertEqual(d.DESCONHECIDA, self.parada(ClienteFalso(checks=checks), ok=False).causa)

    def test_o_registro_e_conferido_com_o_historico_obrigatorio(self):
        self.parada(ClienteFalso(checks=VERDES))
        self.assertTrue(self.lida.call_args.kwargs["exigir_historico"])

    def test_conflito_so_e_de_nascenca_sem_etiqueta_nem_check(self):
        casos = ((("agent:blocked",), ()), ((), VERDES))
        for etiquetas, checks in casos:
            with self.subTest(etiquetas):
                achado = self.parada(ClienteFalso({"mergeable": False}, checks), etiquetas=etiquetas)
                self.assertEqual("conflito", achado.chave)

    def test_estado_sujo_e_conflito_e_mescla_ainda_nao_calculada_nao(self):
        sujo = ClienteFalso({"mergeable": None, "mergeable_state": "dirty"})
        self.assertEqual(d.CONFLITO, self.parada(sujo).causa)
        self.assertEqual(d.DESCONHECIDA, self.parada(ClienteFalso({"mergeable": None}, VERDES)).causa)

    def test_a_linha_de_comando_le_uma_pr_parada(self):
        with (
            patch.object(d, "Cliente") as cliente,
            patch.object(d, "diagnosticar_parada", return_value=d.Diagnostico(d.TETO, "c", "e")) as lida,
            redirect_stdout(io.StringIO()) as saida,
        ):
            d.main(["parada:7"])
        self.assertEqual((cliente.return_value, 7), lida.call_args.args)
        self.assertTrue(saida.getvalue().startswith("parada:7 | teto de rodadas | "))

    def test_parada_fora_das_quatro_fica_desconhecida(self):
        casos = {
            "tudo em ordem, só a etiqueta": {"cliente": ClienteFalso(checks=VERDES)},
            "check do código sem passar": {"cliente": ClienteFalso(), "ok": False},
            "sem CLEAN e sem teto": {"cliente": ClienteFalso(), "clean": False},
            "trabalho em curso": {
                "cliente": ClienteFalso(),
                "clean": False,
                "teto": "teto",
                "etiquetas": ("agent:review",),
            },
        }
        for nome, caso in casos.items():
            with self.subTest(nome):
                self.assertEqual(d.DESCONHECIDA, self.parada(**caso).causa)


class PadroesEChaves(unittest.TestCase):
    def test_gasto_e_segredo_param_antes_de_qualquer_conserto(self):
        for linha in (
            "##[error]Missing FACTORY_PAT; no update will be sent.",
            "segredo.py: parece chave (o valor não é mostrado)",
            "remote: Permission denied",
            "fatal: unable to access 'u': The requested URL returned error: 403",
            "API Error: 400 Your credit balance is too low",
        ):
            with self.subTest(linha):
                self.assertEqual(d.DECISAO, diagnosticar(linha + "\nFAILED (errors=1)")[0])

    def test_conexao_caida_e_passageira(self):
        for linha in ("Error: read ECONNRESET", "npm error network ETIMEDOUT"):
            with self.subTest(linha):
                self.assertEqual((d.PASSAGEIRA, "conexao"), diagnosticar(linha))

    def test_agente_que_termina_sem_commit_tem_nome_proprio(self):
        erro = "##[error]The agent finished without committing anything."
        parado = execucao("##[error]codigo 1", passo="Stop when nothing was fixed")
        for achado in (d.diagnosticar(execucao(erro)), d.diagnosticar(parado)):
            with self.subTest(achado.evidencia):
                self.assertEqual((d.SEM_COMMIT, "sem-commit"), (achado.causa, achado.chave))

    def test_mutacao_reprovada_na_pr_pede_conserto(self):
        self.assertEqual(d.REPROVADO, diagnosticar("REPROVADO: 3 sobreviventes sem motivo")[0])

    def test_a_chave_do_teste_diz_qual_teste(self):
        log = "FAIL: test_x (scripts.a.T.test_x)\nFAILED (failures=1)"
        self.assertEqual("teste: scripts.a.T.test_x", diagnosticar(log)[1])
        principal = diagnosticar(log, evento="push", ramo="main")
        self.assertEqual("teste-na-principal: scripts.a.T.test_x", principal[1])

    def test_traceback_no_codigo_da_fabrica_e_defeito_dela(self):
        log = "Traceback (most recent call last):\n  File \"/r/scripts/fabrica/passo.py\", line 3\nKeyError: 'h'"
        achado = d.diagnosticar(execucao(log))
        self.assertEqual((d.DEFEITO, "traceback: scripts/fabrica/passo.py: KeyError"), (achado.causa, achado.chave))
        self.assertEqual("KeyError: 'h'", achado.evidencia)

    def test_a_evidencia_do_traceback_tambem_para_em_200_letras(self):
        log = '  File "/r/.sandcastle/a.py", line 3\nKeyError: ' + "a" * 300
        self.assertEqual(200, len(d.diagnosticar(execucao(log)).evidencia))

    def test_traceback_de_teste_ou_de_fora_da_fabrica_nao_conta(self):
        for arquivo in ("/r/scripts/fabrica/test_passo.py", "/r/scripts/outro.py"):
            with self.subTest(arquivo):
                log = f'  File "{arquivo}", line 3\nKeyError: 1'
                self.assertEqual(d.DESCONHECIDA, diagnosticar(log)[0])

    def test_variavel_faltando_em_ramo_em_dia_e_defeito_da_fabrica(self):
        base = execucao("Missing required env var: PROTEGIDA", passo=d.REVISAO)
        self.assertEqual(d.DEFEITO, d.diagnosticar(base._replace(em_dia=True)).causa)
        self.assertEqual(d.RAMO_ATRASADO, d.diagnosticar(base).causa)

    def test_so_ramo_sem_commit_atras_da_principal_esta_em_dia(self):
        dados = {"createdAt": "2026-12-31T00:00:00Z", "headSha": "abc"}
        for resposta, esperado in (("0\n", True), ("2\n", False), ("", False)):
            pedidos = []

            def gh(*args, resposta=resposta, pedidos=pedidos):
                pedidos.append(args[1])
                return "def\n" if "commits" in args[1] else resposta

            with self.subTest(resposta):
                self.assertEqual(esperado, d.ramo_em_dia(dados, gh))
                self.assertIn("until=2026-12-31T00:00:00Z", pedidos[0])
                self.assertIn("compare/abc...def", pedidos[1])

    def test_comparacao_ilegivel_nao_prova_que_o_ramo_esta_em_dia(self):
        def gh(*args):
            raise subprocess.CalledProcessError(1, "gh")

        self.assertFalse(d.ramo_em_dia({"createdAt": "c", "headSha": "h"}, gh))


class Leitura(unittest.TestCase):
    def test_le_so_o_passo_que_falhou_e_anota(self):
        passos = [{"name": "Checkout", "conclusion": "success"}, {"name": d.REVISAO, "conclusion": "failure"}]
        dados = {"event": "pull_request", "headBranch": "pi/x", "conclusion": "failure", "jobs": [{"steps": passos}]}
        dados.update(headSha="abc", createdAt="2026-12-31T00:00:00Z")
        pedidos = []

        def gh(*args):
            pedidos.append(args)
            if args[0] == "api":
                return "2\n"
            if "--log-failed" in args:
                return runner("Missing required env var: PROTEGIDA")
            return json.dumps(dados)

        with redirect_stdout(io.StringIO()) as saida:
            d.main(["7:2"], gh)
        self.assertIn("7 | ramo atrasado | atualizar o ramo", saida.getvalue())
        self.assertEqual(("run", "view", "7", "--attempt", "2"), pedidos[0][:5])
        self.assertEqual(4, len(pedidos))

    def test_passo_cancelado_ou_pulado_nao_conta_como_falho(self):
        conclusoes = ("cancelled", "skipped", "success", "failure")
        passos = [{"name": nome, "conclusion": nome} for nome in conclusoes]
        dados = {"event": "push", "headBranch": "main", "conclusion": "failure", "jobs": [{"steps": passos}]}
        lida = d.ler(7, gh=lambda *args: "" if "--log-failed" in args else json.dumps(dados))
        self.assertEqual(frozenset({"failure"}), lida.passos)

    def test_linha_de_comando_anota_cada_execucao_pedida(self):
        dados = {"event": "push", "headBranch": "main", "conclusion": "startup_failure", "jobs": []}
        with (
            patch("scripts.fabrica.estado.gh", lambda *args: json.dumps(dados)),
            patch.object(sys, "argv", ["diagnostico", "7"]),
            patch.dict(sys.modules),
            redirect_stdout(io.StringIO()) as saida,
        ):
            del sys.modules["scripts.fabrica.diagnostico"]
            runpy.run_module("scripts.fabrica.diagnostico", run_name="__main__")
        self.assertEqual(1, len(saida.getvalue().splitlines()))
        self.assertTrue(saida.getvalue().startswith("7 | defeito da Fábrica | "))

    def test_workflow_recusado_nao_tem_log_para_pedir(self):
        dados = {"event": "pull_request_target", "headBranch": "pi/x", "conclusion": "startup_failure", "jobs": []}
        lida = d.ler(7, gh=lambda *args: json.dumps(dados) if "--json" in args else self.fail("pediu log"))
        self.assertEqual(("", frozenset()), (lida.log, lida.passos))


if __name__ == "__main__":
    unittest.main()
