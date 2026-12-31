import itertools
import re
import unittest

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
        for arquivo, produto in itertools.product((COMUM, PROTEGIDO), ("não", "sim")):
            with self.subTest(arquivo=arquivo, produto=produto):
                api = self.caso(arquivo, revisao("sim", produto))
                achado = d.diagnosticar_parada(api, 12)
                self.assertEqual((d.DECISAO, "pergunta-na-pr"), (achado.causa, achado.chave))
                self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_achado_que_nao_espera_pessoa_vai_ao_conserto_nos_dois(self):
        for arquivo, produto in itertools.product((COMUM, PROTEGIDO), ("não", "sim")):
            with self.subTest(arquivo=arquivo, produto=produto):
                api = self.caso(arquivo, revisao("não", produto))
                self.assertEqual(d.REPROVADO, d.diagnosticar_parada(api, 12).causa)
                self.assertEqual(["agent:implement"], self.etiquetas(self.rodar(api)))

    def test_pessoa_pedida_so_no_corpo_tambem_para(self):
        api = self.caso(COMUM, revisao("não"))
        api.pr["body"] += "\nExige pessoa: sim"
        self.assertEqual(d.DECISAO, d.diagnosticar_parada(api, 12).causa)
        self.assertNotIn("agent:implement", self.etiquetas(self.rodar(api)))

    def test_pessoa_pedida_no_corpo_para_mesmo_sem_door(self):
        api = self.caso(COMUM, revisao("não"))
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
