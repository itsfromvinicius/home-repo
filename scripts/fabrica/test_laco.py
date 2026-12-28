import unittest

from scripts.fabrica import laco

VERDES = {"Freios": laco.VERDE, "Auditoria de dependências": laco.VERDE, "Registro da PR": laco.VERDE}


def estado(**muda):
    return laco.Estado(**{"etiquetas": frozenset(), "checks": VERDES, "veredito": "CLEAN", **muda})


def checks(**muda):
    nomes = {"freios": "Freios", "auditoria": "Auditoria de dependências", "registro": "Registro da PR"}
    return {**VERDES, **{nomes[nome]: como for nome, como in muda.items()}}


def check(nome, conclusao, quando="1", status="completed"):
    return {"name": nome, "status": status, "conclusion": conclusao, "started_at": quando}


class Decisao(unittest.TestCase):
    def acao(self, esperada, trecho="", **muda):
        passo = laco.decidir(estado(**muda))
        self.assertEqual(esperada, passo.acao, passo.motivo)
        self.assertIn(trecho, passo.motivo)

    def test_aprovada_e_verde_junta(self):
        self.acao(laco.JUNTAR)

    def test_mudancas_pedidas_voltam_a_quem_implementa(self):
        self.acao(laco.CORRIGIR, "pediu mudanças", veredito="FINDINGS", checks=checks(registro=laco.VERMELHO))

    def test_ci_vermelho_volta_mesmo_com_a_revisao_limpa(self):
        for nome in ("freios", "auditoria"):
            for veredito in ("CLEAN", "FINDINGS", None):
                self.acao(laco.CORRIGIR, "check vermelho", veredito=veredito, checks=checks(**{nome: laco.VERMELHO}))

    def test_espera_o_ci_acabar_antes_de_qualquer_volta(self):
        for veredito in ("CLEAN", "FINDINGS", None):
            for outro in (laco.VERDE, laco.VERMELHO):
                rodando = checks(freios=laco.RODANDO, auditoria=outro)
                self.acao(laco.ESPERAR, veredito=veredito, checks=rodando)
        self.acao(laco.ESPERAR, "Registro", checks=checks(registro=laco.RODANDO))

    def test_check_cancelado_vai_para_uma_pessoa(self):
        self.acao(laco.PESSOA, "Freios", checks=checks(freios=laco.PARADO))

    def test_commit_sem_revisao_pede_revisao(self):
        self.acao(laco.REVISAR, veredito=None, revisoes=0)
        self.acao(laco.REVISAR, veredito=None, checks=checks(registro=laco.VERMELHO))

    def test_o_teto_e_de_tres_voltas(self):
        self.acao(laco.REVISAR, veredito=None, revisoes=3, consertos=3)
        self.acao(laco.PESSOA, "teto de 3 voltas", veredito=None, revisoes=4)
        self.acao(laco.CORRIGIR, veredito="FINDINGS", revisoes=3, consertos=2)
        self.acao(laco.PESSOA, "teto de 3 voltas", veredito="FINDINGS", revisoes=4)
        self.acao(laco.PESSOA, "teto de 3 voltas", checks=checks(freios=laco.VERMELHO), consertos=3)
        self.acao(laco.JUNTAR, revisoes=4, consertos=3)

    def test_ocupada_ou_parada_nao_recebe_outro_passo(self):
        for etiqueta in laco.OCUPADA:
            self.acao(laco.ESPERAR, etiquetas=frozenset({etiqueta}))
        self.acao(laco.JUNTAR, etiquetas=frozenset({"bug"}))

    def test_o_que_e_de_uma_pessoa_nao_entra(self):
        self.acao(laco.PESSOA, "conflito", preso="conflito", veredito="FINDINGS")
        self.acao(laco.PESSOA, "ALTA", risco_ou_porta="ALTA")
        self.acao(laco.PESSOA, "categoria", falta_no_registro="categoria")
        self.acao(laco.CORRIGIR, veredito="FINDINGS", risco_ou_porta="ALTA")

    def test_registro_vermelho_antigo_roda_de_novo_antes_do_merge(self):
        self.acao(laco.REEXECUTAR, registros_velhos=({"name": "Registro da PR"},))


class Checks(unittest.TestCase):
    def test_vale_o_mais_novo_de_cada_nome(self):
        lidos = laco.situacoes([check("Freios", "success", "2"), check("Freios", "cancelled", "1")])
        self.assertEqual(laco.VERDE, lidos["Freios"])
        self.assertEqual(laco.RODANDO, lidos["Registro da PR"])

    def test_situacao(self):
        self.assertEqual(laco.RODANDO, laco.situacao(check("x", None, status="in_progress")))
        self.assertEqual(laco.VERMELHO, laco.situacao(check("x", "failure")))
        for conclusao in ("cancelled", "timed_out", "skipped"):
            self.assertEqual(laco.PARADO, laco.situacao(check("x", conclusao)))

    def test_velhos_sao_so_os_registros_que_reprovaram(self):
        velho = check("Registro da PR", "failure")
        outros = [
            check("Registro da PR", "success"),
            check("Freios", "failure"),
            check("Registro da PR", None, status="queued"),
        ]
        self.assertEqual((velho,), laco.registros_velhos([velho, *outros]))


if __name__ == "__main__":
    unittest.main()
