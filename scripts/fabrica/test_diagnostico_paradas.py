import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts.fabrica import diagnostico as d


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
            "arquivos": caso.get("arquivos", ["docs/a.md"]),
            "autor": "autor",
            "base": "main",
            "herdado": caso.get("herdado"),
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

    def test_prova_do_commit_assinado_vale_depois_da_juncao(self):
        assinado = "b" * 40
        prova = f"\n## Prova real\n\nHead: {assinado}\n\nRodei o comando numa cópia e a saída foi a esperada.\n"
        for herdado, chave in ((None, "falta-prova"), ("c" * 40, "falta-prova"), (assinado, "registro-pendente")):
            with self.subTest(chave):
                caso = {"corpo": CORPO + prova, "arquivos": ["scripts/freios/x.py"], "herdado": herdado, "ok": False}
                self.assertEqual(chave, self.parada(ClienteFalso(checks=VERDES), **caso).chave)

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

    def test_pr_que_espera_pessoa_nao_ganha_destino_automatico(self):
        casos = (
            {"corpo": CORPO.replace("two-way", "one-way")},
            {"etiquetas": ("agent:blocked", "needs-a-human")},
        )
        for caso in casos:
            with self.subTest(caso), patch.object(d, "veredito_que_reprova", return_value="FINDINGS"):
                for cliente in (ClienteFalso({"mergeable": False}), ClienteFalso()):
                    self.assertEqual(d.DECISAO, self.parada(cliente, clean=False, **caso).causa)

    def test_so_o_sim_do_dono_continua_pergunta_curta_na_pr_que_espera_pessoa(self):
        corpo = CORPO.replace("two-way", "one-way")
        achado = self.parada(ClienteFalso(checks=VERDES), corpo=corpo)
        self.assertEqual(d.SEM_SIM, achado.causa)

    def test_falta_de_registro_na_pr_com_needs_a_human_vira_decisao(self):
        achado = self.parada(ClienteFalso(checks=VERDES), ok=False, etiquetas=("needs-a-human",))
        self.assertEqual(d.DECISAO, achado.causa)

    def test_comando_de_terminal_prepara_a_saida_em_utf8(self):
        with patch("scripts.freios.saida_utf8.configurar") as configurar, patch.object(sys, "argv", ["x"]):
            runpy.run_module("scripts.fabrica.diagnostico", run_name="__main__")
        configurar.assert_called_once_with()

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
