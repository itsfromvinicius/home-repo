import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import atualiza_falha, investigacao, paradas, recibo, test_conserto_decisao, test_vermelho
from scripts.fabrica import espera_sim, laudo, tentativas
from scripts.fabrica.test_conserto import parecer
from scripts.fabrica.test_passo import HEAD, registro

DA_FABRICA = [{"filename": "scripts/fabrica/passo.py"}]
COMENTAR = paradas.comentar


def da_juncao():
    dados = registro(HEAD)
    corpo = dados["body"].replace("agent-review (execução 1)", "junção da Fábrica (execução 55)")
    return dict(dados, body=corpo, commit_id=HEAD)


class CheckVermelhoDepoisDaJuncao(unittest.TestCase):
    rodar = test_vermelho.CheckVermelho.rodar

    def setUp(self):
        test_vermelho.CheckVermelho.setUp(self)
        self.api.revisoes = [da_juncao()]

    def test_vai_ao_conserto_mesmo_sem_o_destravar_ligado(self):
        for modo in ("", "desligada", "comenta"):
            with self.subTest(modo):
                self.assertEqual("agent:implement", self.rodar(modo))

    def test_arquivo_da_fabrica_tambem_vai_ao_conserto_e_nao_ao_bloqueio(self):
        self.api.arquivos = DA_FABRICA
        self.assertEqual("agent:implement", self.rodar(""))
        self.assertNotIn("agent:blocked", str(self.gh.call_args_list))

    def com_pessoa(self, dito, base=da_juncao):
        dados = base()
        self.api.revisoes = [dict(dados, body=dados["body"].replace("Exige pessoa: não", f"Exige pessoa: {dito}"))]

    def test_o_sim_do_dono_fica_para_a_mescla_e_nao_segura_o_conserto(self):
        self.com_pessoa("sim")
        for arquivos in (DA_FABRICA, test_vermelho.COMUM):
            with self.subTest(arquivos):
                self.api.arquivos, self.api.comentarios = arquivos, []
                self.assertEqual("agent:implement", self.rodar(""))

    def test_em_duvida_a_pessoa_continua_vindo_antes(self):
        self.api.arquivos = DA_FABRICA
        self.com_pessoa("dúvida")
        self.assertNotEqual("agent:implement", self.rodar("ligada"))

    def test_sem_juncao_o_sim_continua_vindo_antes(self):
        self.api.arquivos = DA_FABRICA
        self.com_pessoa("sim", lambda: dict(registro(HEAD), commit_id=HEAD))
        self.assertNotEqual("agent:implement", self.rodar("ligada"))

    def test_com_checks_verdes_a_juncao_ainda_pede_o_sim(self):
        self.api.arquivos = DA_FABRICA
        self.api.checks[0] = test_vermelho.check("Freios")
        self.com_pessoa("sim")
        self.assertEqual("needs-a-human", self.rodar(""))

    def test_sem_juncao_e_desligado_nada_muda(self):
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        for modo in ("", "desligada"):
            self.assertIsNone(self.rodar(modo))

    def test_registro_que_nao_e_oficial_nao_vale_como_juncao(self):
        self.api.revisoes = [dict(da_juncao(), commit_id="d" * 40)]
        self.assertNotEqual("agent:implement", self.rodar(""))


class ConsertoDeCheck(unittest.TestCase):
    decidir = test_conserto_decisao.Decisao.decidir
    dados = test_conserto_decisao.Decisao.dados
    comentario = test_conserto_decisao.Decisao.comentario

    def setUp(self):
        test_conserto_decisao.Decisao.setUp(self)

    def test_parecer_limpo_nao_cobre_o_codigo_novo_do_conserto(self):
        self.assertEqual("", self.decidir(parecer()))
        self.assertIn("não tinha achado", self.comentario())


class Alvo:
    def __init__(self):
        self.postos = []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "GET":
            return {"labels": []}
        return self.postos.append(corpo["body"])


class FalhaDaJuncao(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ambiente = {"FABRICA_DESTRAVA": "ligada", "GITHUB_RUN_ID": "91", "GITHUB_RUN_ATTEMPT": "1"}
        self.enterContext(mock.patch.dict(os.environ, ambiente | {"OUTPUT_DIR": str(self.pasta)}))
        self.comentar = self.enterContext(mock.patch.object(paradas, "comentar"))
        self.cliente, self.gh = Alvo(), mock.MagicMock()

    def falhar(self, *etiquetas):
        pr = {"number": 7, "head": {"ref": "ramo"}, "labels": [{"name": nome} for nome in etiquetas]}
        self.gh.reset_mock()
        atualiza_falha.marcar(paradas.Alvo(self.cliente, 7, HEAD, self.gh), pr, "<!-- marca -->")
        return [c.args[-1] for c in self.gh.call_args_list if "--add-label" in c.args]

    def test_vai_ao_diagnostico_sem_bloquear(self):
        self.assertEqual([], self.falhar("agent:in-progress"))
        corpo = self.cliente.postos[0]
        self.assertIn("<!-- marca -->", corpo.splitlines())
        achada = tentativas.recibos(7, [{"body": corpo, "user": {"login": recibo.BOT}}])[0]
        self.assertEqual((HEAD, "91:1", True), (achada.head, achada.execucao, achada.achado.travada))
        self.assertTrue(investigacao.pede(achada.achado._replace(travada=False)))
        self.comentar.assert_not_called()

    def test_o_diagnostico_acha_a_parada(self):
        self.falhar("agent:in-progress")
        comentario = {"body": self.cliente.postos[0], "user": {"login": recibo.BOT}, "id": 1}
        comentario["created_at"] = "2027-01-01T00:00:00Z"
        cliente = mock.Mock(repositorio="dono/projeto")
        cliente.todas.side_effect = lambda rota: [comentario] if rota.endswith("comments") else []
        parada = laudo.destravar.Parada(7, frozenset({"agent:in-progress"}), "agent:in-progress", HEAD, "ramo")
        with mock.patch.object(laudo.destravar, "ler_parada", return_value=parada):
            self.assertIsNotNone(laudo.parada_a_diagnosticar(cliente, 7))

    def test_sem_diagnostico_ligado_ou_em_conserto_continua_bloqueando(self):
        casos = (("", ()), ("comenta", ()), ("ligada", ("fabrica:conserto",)))
        for modo, etiquetas in casos:
            with self.subTest(modo=modo), mock.patch.dict(os.environ, FABRICA_DESTRAVA=modo):
                self.assertEqual(["agent:blocked"], self.falhar("agent:in-progress", *etiquetas))
        self.assertEqual([], self.cliente.postos)

    def test_regra_oposta_de_produto_pergunta_ao_dono(self):
        texto = f"{atualiza_falha.PERGUNTA}\n\nAs duas mudanças dizem o contrário. Fica A? Recomendo A."
        (self.pasta / "comment.md").write_text(texto, encoding="utf-8")
        self.assertEqual(["needs-a-human"], self.falhar("agent:in-progress"))
        aviso = self.comentar.call_args.args[1]
        self.assertEqual(("dono", "needs-a-human"), (aviso.quem, aviso.etiqueta))
        self.assertEqual([], self.cliente.postos)

    def test_a_pergunta_de_produto_tem_volta_e_nao_e_trocada_pelo_aviso_de_conflito(self):
        (self.pasta / "comment.md").write_text(f"{atualiza_falha.PERGUNTA}\n\nFica A?", encoding="utf-8")
        self.falhar("agent:in-progress")
        argumentos = self.comentar.call_args
        self.assertIn("descrição da PR", argumentos.args[1].acao)
        cliente = mock.Mock()
        cliente.todas.return_value = []
        alvo = paradas.Alvo(cliente, 7, HEAD, self.gh)
        COMENTAR(alvo, *argumentos.args[1:], **argumentos.kwargs)
        corpo = cliente.pedir.call_args.args[2]["body"]
        self.assertNotIn("<!-- marca -->", corpo)
        cliente.todas.return_value = [{"body": corpo, "user": {"login": recibo.BOT}}]
        self.assertTrue(paradas.motivo_gravado(alvo, {"labels": [{"name": "needs-a-human"}]}))
        achada = espera_sim.MARCA.search(corpo)
        self.assertFalse(espera_sim.solta_no_conflito(achada))
        com_sim = dict(head=HEAD, registros=["sim"], corpo="", arquivos=[])
        with mock.patch.object(espera_sim, "sim_registrado", return_value=True):
            self.assertFalse(espera_sim.resolvida(achada, com_sim))
        self.assertTrue(espera_sim.resolvida(achada, dict(com_sim, head="d" * 40)))

    def test_o_atualizador_e_o_publicador_usam_a_mesma_marca_de_pergunta(self):
        fonte = Path(__file__).parents[2] / ".sandcastle/update-branch/update-branch.ts"
        self.assertIn(f'PRODUCT_QUESTION = "{atualiza_falha.PERGUNTA}"', fonte.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
