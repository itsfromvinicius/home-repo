import itertools
import re
import unittest
from unittest import mock

from scripts.fabrica import destravar
from scripts.fabrica import diagnostico as d
from scripts.fabrica import test_rigor as base
from scripts.fabrica.test_passo import ACHADO, HEAD

PROTEGIDO, COMUM = base.COMUM, "scripts/x.py"


def revisao(pessoa, produto="não", achado=ACHADO):
    dados = base.oficial(achado=achado, pessoa=pessoa)
    return dict(dados, body=dados["body"].replace("Muda o produto: não", f"Muda o produto: {produto}"))


class MesmaRegraDoLaco(base.Caminho):
    def caso(self, arquivo, parecer):
        api = base.Protegida(arquivo)
        api.revisoes = [parecer]
        return api

    def test_achado_que_espera_pessoa_nao_vai_ao_conserto_em_nenhum_dos_dois(self):
        for arquivo, produto in ((COMUM, "sim"), (base.DA_FABRICA, "sim"), (PROTEGIDO, "não"), (PROTEGIDO, "sim")):
            with self.subTest(arquivo=arquivo, produto=produto):
                api = self.caso(arquivo, revisao("sim", produto))
                achado = d.diagnosticar_parada(api, 12)
                self.assertEqual((d.DECISAO, "pergunta-na-pr"), (achado.causa, achado.chave))
                self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def no_destravar(self, api):
        parada = mock.Mock(numero=12, head=HEAD)
        execucao = {"id": 5, "path": ".github/workflows/agent-implement-pr.yml"}
        with mock.patch.object(destravar.entrada, "teto_da_pr", return_value=None):
            return destravar.da_pr(mock.Mock(cliente=api), parada, execucao)

    def test_achado_que_so_pede_o_sim_e_consertado_antes_nos_tres(self):
        casos = {
            "comum": self.caso(COMUM, revisao("sim")),
            "fábrica": self.caso(base.DA_FABRICA, revisao("sim")),
            "só no corpo": self.caso(COMUM, revisao("não")),
            "protegido, só no corpo": self.caso(PROTEGIDO, revisao("não")),
        }
        for nome, api in casos.items():
            if "corpo" in nome:
                api.pr["body"] += "\nExige pessoa: sim"
            with self.subTest(nome):
                self.assertIsNone(self.no_destravar(api))
                self.assertEqual(d.REPROVADO, d.diagnosticar_parada(api, 12).causa)
                self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))

    def test_destravar_para_no_que_continua_sendo_de_pessoa(self):
        casos = {
            "dúvida": (COMUM, revisao("dúvida")),
            "produto": (COMUM, revisao("sim", "sim")),
            "protegido": (PROTEGIDO, revisao("sim")),
            "só falta o sim": (COMUM, revisao("sim", achado="")),
        }
        for nome, (arquivo, parecer) in casos.items():
            with self.subTest(nome):
                self.assertIn("espera uma pessoa", self.no_destravar(self.caso(arquivo, parecer)))

    def test_clean_a_que_so_falta_o_sim_e_decisao(self):
        api = self.caso(COMUM, revisao("sim", achado=""))
        self.assertEqual(d.SEM_SIM, d.diagnosticar_parada(api, 12).causa)
        self.assertEqual(["needs-a-human"], self.etiquetas(self.rodar(api)))

    def test_achado_que_nao_espera_pessoa_vai_ao_conserto_nos_dois(self):
        for arquivo, produto in itertools.product((COMUM, PROTEGIDO), ("não", "sim")):
            with self.subTest(arquivo=arquivo, produto=produto):
                api = self.caso(arquivo, revisao("não", produto))
                self.assertEqual(d.REPROVADO, d.diagnosticar_parada(api, 12).causa)
                self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))

    def test_pessoa_pedida_no_corpo_com_duvida_na_revisao_para(self):
        api = self.caso(COMUM, revisao("dúvida"))
        api.pr["body"] += "\nExige pessoa: sim"
        self.assertEqual(d.DECISAO, d.diagnosticar_parada(api, 12).causa)
        self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_pessoa_pedida_so_no_corpo_sem_achado_para(self):
        api = self.caso(COMUM, revisao("não", achado=""))
        api.pr["body"] += "\nExige pessoa: sim"
        self.assertEqual(d.SEM_SIM, d.diagnosticar_parada(api, 12).causa)
        self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_pessoa_pedida_no_corpo_para_mesmo_sem_door(self):
        api = self.caso(COMUM, revisao("não", achado=""))
        api.pr["body"] = re.sub(r"(?m)^.*Door.*\n?", "", api.pr["body"]) + "\nExige pessoa: sim"
        self.assertEqual(d.DECISAO, d.diagnosticar_parada(api, 12).causa)
        self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_sem_revisao_no_commit_ainda_nao_ha_pergunta(self):
        api = self.caso(COMUM, base.oficial(head=base.VELHO))
        api.pr["body"] += "\nExige pessoa: sim"
        self.assertNotEqual(d.DECISAO, d.diagnosticar_parada(api, 12).causa)
        self.assertEqual(["agent:review"], self.etiquetas(self.rodar(api)))

    def test_pedido_no_corpo_ja_respondido_nao_pergunta(self):
        dados = {"etiquetas": set(), "corpo": "Door: two-way\nExige pessoa: sim", "head": HEAD}
        for registros, espera in (([base.com_sim()], False), ([base.oficial()], True)):
            with self.subTest(espera=espera):
                registros = base.corpos_em_ordem(registros)
                self.assertIs(espera, d.espera_pessoa(dict(dados, registros=registros)) is not None)

    def test_duvida_para_o_diagnostico_em_qualquer_pr(self):
        for arquivo in (COMUM, PROTEGIDO):
            with self.subTest(arquivo):
                achado = d.diagnosticar_parada(self.caso(arquivo, revisao("dúvida")), 12)
                self.assertEqual(d.DECISAO, achado.causa)
                self.assertIn("Exige pessoa: dúvida", achado.evidencia)

    def test_pedido_de_commit_anterior_nao_vale(self):
        antigo = dict(base.oficial(head=base.VELHO, pessoa="sim"))
        api = self.caso(COMUM, antigo)
        api.revisoes.append(revisao("não"))
        self.assertEqual(d.REPROVADO, d.diagnosticar_parada(api, 12).causa)

    def test_sim_ja_dado_nao_pergunta_de_novo(self):
        dados = {"etiquetas": set(), "corpo": "Door: two-way\n", "head": HEAD}
        for registros, espera in (([base.com_sim()], False), ([base.oficial(pessoa="sim")], True)):
            with self.subTest(espera=espera):
                registros = base.corpos_em_ordem(registros)
                self.assertIs(espera, d.espera_pessoa(dict(dados, registros=registros)) is not None)


if __name__ == "__main__":
    unittest.main()
