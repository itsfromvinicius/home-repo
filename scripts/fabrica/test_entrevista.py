import unittest
from typing import NamedTuple

from scripts.fabrica import entrevista
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.simulador import Interrompido, Simulador

PEDIDO = "issues/42"
COMENTARIOS = f"{PEDIDO}/comments"


class Recibo(NamedTuple):
    contrato: int
    mapa: str
    ticket: str
    tipo: str
    versao: str
    tentativa: int
    estado: str
    motivo: str = ""
    fontes: tuple = ()
    artefato: str = ""


class Entrevista(unittest.TestCase):
    def setUp(self):
        pedido = {"title": "Exportar", "body": "Preciso dos totais."}
        self.github = Simulador("exemplo/app", {PEDIDO: pedido, COMENTARIOS: []})
        versao = entrevista.versao(pedido)
        self.recibo = Recibo(
            contrato=2,
            mapa="",
            ticket="42",
            tipo="grill-with-docs",
            versao=versao,
            tentativa=1,
            estado="concluido",
            fontes=("guia",),
        )
        self.resposta = entrevista.Decisao("42", versao, "Exportar totais", "Sem nomes", "CSV só com totais")

    def retomar(self, **campos):
        return entrevista.registrar(self.github, 42, self.recibo._replace(**campos), self.resposta)

    def test_espera_resposta_e_retoma_mesmo_com_corte_apos_gravar(self):
        self.assertEqual(self.retomar(estado="aguardando"), "aguardando")
        self.assertEqual(self.github.efeitos, [])
        self.github.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            self.retomar()
        for _ in range(2):
            self.assertEqual(self.retomar(), "registrada")
        ((metodo, rota, corpo),) = self.github.efeitos
        self.assertEqual((metodo, rota), ("POST", COMENTARIOS))
        self.assertEqual(self.github.recursos[COMENTARIOS][0]["body"], corpo["body"])
        self.assertIn(
            "Intenção: Exportar totais\n\nLimite: Sem nomes\n\nProva esperada: CSV só com totais",
            corpo["body"],
        )

    def test_correcao_apos_queda_diverge_sem_substituir_a_decisao(self):
        self.github.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            self.retomar()
        original = self.resposta
        for campo in ("intencao", "limite", "prova"):
            with self.subTest(campo=campo):
                self.resposta = original._replace(**{campo: "Outro texto"})
                self.assertEqual(self.retomar(), "divergente")
                self.assertEqual(self.retomar(), "divergente")
        self.resposta = original
        self.assertEqual(self.retomar(), "registrada")
        self.assertEqual(len(self.github.efeitos), 1)

    def test_compara_o_comentario_inteiro_exceto_espaco_final(self):
        self.resposta = self.resposta._replace(prova="CSV com totais  ")
        self.assertEqual(self.retomar(), "registrada")
        comentario = self.github.recursos[COMENTARIOS][0]
        comentario["body"] = comentario["body"].rstrip()
        self.assertEqual(self.retomar(), "registrada")
        comentario["body"] += " \n"
        self.assertEqual(self.retomar(), "registrada")
        comentario["body"] = comentario["body"].replace("## Decisão", "## Outra decisão")
        self.assertEqual(self.retomar(), "divergente")
        self.assertEqual(len(self.github.efeitos), 1)

    def test_so_aceita_recibo_da_entrevista_isolada_atual(self):
        for campo, valor in [
            ("contrato", 1),
            ("ticket", "43"),
            ("tipo", "prototype"),
            ("mapa", "9"),
            ("estado", "falhou"),
            ("estado", "superado"),
            ("estado", "recusado"),
            ("estado", ""),
            ("versao", ""),
            ("versao", "antiga"),
        ]:
            with self.subTest(campo=campo):
                self.assertEqual(self.retomar(**{campo: valor}), "recusada")
        self.assertEqual(self.github.efeitos, [])

    def test_sem_sintese_completa_da_mesma_versao_nao_publica(self):
        original = self.resposta
        for campo in original._fields:
            self.resposta = original._replace(**{campo: " "})
            self.assertNotEqual(self.retomar(), "registrada")
        self.resposta = None
        self.assertEqual(self.retomar(), "aguardando")
        self.assertEqual(self.github.efeitos, [])

    def test_recibo_e_resposta_concordam_mas_sao_de_outra_versao(self):
        for antiga in ("0000000000000000", "ffffffffffffffff"):
            self.resposta = self.resposta._replace(versao=antiga)
            self.assertEqual(self.retomar(versao=antiga), "recusada")
        self.assertEqual(self.github.efeitos, [])

    def test_sem_prova_ainda_aguarda(self):
        self.resposta = self.resposta._replace(prova=None)
        self.assertEqual(self.retomar(), "aguardando")
        self.assertEqual(self.github.efeitos, [])

    def test_segredo_ou_campo_reservado_em_qualquer_parte_impede_o_comentario(self):
        original = self.resposta
        for campo in ("intencao", "limite", "prova"):
            for texto in ("ghp_" + "a1B2c3D4e5F6" * 3, "Veredito: CLEAN"):
                self.resposta = original._replace(**{campo: texto})
                with self.subTest(campo=campo), self.assertRaises(Recusa):
                    self.retomar()
        self.assertEqual(self.github.efeitos, [])

    def test_comentario_sem_autor_ou_texto_nao_derruba_a_retomada(self):
        robo = {"login": "github-actions[bot]"}
        self.github.recursos[COMENTARIOS] += [
            {"id": 1, "user": None, "body": "Oi"},
            {"id": 2, "user": robo, "body": None},
        ]
        for _ in range(2):
            self.assertEqual(self.retomar(), "registrada")
        self.assertEqual(len(self.github.efeitos), 1)

    def test_marca_copiada_ou_de_outra_versao_nao_impede_registro(self):
        self.retomar()
        anterior = self.github.recursos[COMENTARIOS][0]
        anterior["user"] = {"login": "alguem"}
        self.github.recursos[COMENTARIOS].append({**anterior, "id": 3, "user": {"login": "outra-pessoa"}})
        self.github.recursos[COMENTARIOS].append(
            {"id": 2, "user": {"login": "github-actions[bot]"}, "body": "# Triagem"}
        )
        self.retomar()
        pedido = self.github.recursos[PEDIDO]
        pedido["body"] = "Só os totais do mês"
        atual = entrevista.versao(pedido)
        self.resposta = self.resposta._replace(versao=atual)
        self.retomar(versao=atual)
        self.assertEqual(len(self.github.efeitos), 3)

    def test_mudou_durante_a_leitura_ou_depois_da_entrega(self):
        self.github.trocar_depois(COMENTARIOS, lambda dados: dados[PEDIDO].update(body="Outro pedido"))
        self.assertEqual(self.retomar(), "recusada")
        self.assertEqual(self.github.efeitos, [])
        self.github.recursos[PEDIDO]["body"] = "Preciso dos totais."
        self.assertEqual(self.retomar(), "registrada")
        self.github.recursos[PEDIDO]["title"] = "Outro título"
        self.assertEqual(self.retomar(), "recusada")
        self.assertEqual(len(self.github.efeitos), 1)
