import datetime
import unittest

from scripts import decisoes_ensaio as historico

HOJE = datetime.date(2026, 12, 29)


def mapa(**mais):
    return dict(dict(ref="#1", titulo="Qual cor?", spec="#2", quando="2026-01-01T10:00:00-03:00"), **mais)


def pergunta(**mais):
    return dict(dict(id="D1", titulo="Quantas por dia?", status="open"), **mais)


class Situacao(unittest.TestCase):
    def nome(self, **mais):
        return historico.situacao(mapa(**mais), HOJE)[0]

    def test_distingue_os_quatro_estados(self):
        uso = dict(data="2026-12-29", ref="#4")
        fechada, aberta = dict(ref="#3", aberta=False), dict(ref="#3", aberta=True)
        self.assertEqual(self.nome(), "Mapa resolvido")
        self.assertEqual(self.nome(pr=aberta, uso=uso), "PR aberta")
        self.assertEqual(self.nome(pr=fechada), "Falta prova")
        self.assertEqual(self.nome(pr=fechada, uso=uso), "Entrega em uso")
        self.assertEqual(self.nome(uso=dict(data="2026-12-01", ref="https://exemplo.test/prova")), "Entrega em uso")

    def test_em_uso_so_com_data_que_ja_chegou_e_referencia_valida(self):
        ruins = [
            dict(ref="#4"),
            dict(data="ontem", ref="#4"),
            dict(data=20261201, ref="#4"),
            dict(data="2026-12-30", ref="#4"),
            dict(data="2026-12-01"),
            dict(data="2026-12-01", ref="funciona"),
            dict(data="2026-12-01", ref="#0"),
        ]
        for uso in ruins:
            with self.subTest(uso=uso):
                self.assertEqual(self.nome(uso=uso), "Falta prova")

    def test_mapa_indica_a_spec_e_o_trabalho_ainda_aberto(self):
        [item] = historico.itens([], [mapa(trabalho_aberto=["#973", "#974"])], HOJE)
        self.assertEqual(item["detalhes"][:2], ["Mapa #1 · spec #2", "Trabalho aberto: #973, #974"])
        [sem_resto] = historico.itens([], [mapa()], HOJE)
        self.assertEqual(sem_resto["detalhes"][1], "Trabalho aberto: nenhum")


class Lista(unittest.TestCase):
    def test_traz_o_antigo_o_respondido_e_o_nao_sei_sem_as_abertas_e_sem_repetir(self):
        decisoes = [
            pergunta(status="answered", answer="Todas", answered_at="2026-03-01T10:00:00-03:00"),
            pergunta(id="D2", nao_sei_at="2026-04-01T10:00:00-03:00"),
            pergunta(id="D3", depois=2),
        ]
        achados = historico.itens(decisoes, [mapa(), mapa()], HOJE)
        self.assertEqual([i["chave"] for i in achados], ["D2", "D1", "#1"])
        self.assertEqual([i["situacao"] for i in achados], ["Sem resposta", "Respondida", "Mapa resolvido"])
        self.assertIn("Sua resposta: Todas", achados[1]["detalhes"])

    def test_busca_sem_acento_por_todas_as_palavras(self):
        mapas = [mapa(titulo="Decisão sobre a fila", trabalho_aberto=["#973"]), mapa(ref="#5", titulo="Letra")]

        def achar(termo):
            return [i["chave"] for i in historico.itens([], mapas, HOJE, termo)]

        self.assertEqual(achar("DECISAO fila"), ["#1"])
        self.assertEqual(achar("#973"), ["#1"])
        self.assertEqual(achar("fila letra"), [])
        self.assertCountEqual(achar(""), ["#1", "#5"])


if __name__ == "__main__":
    unittest.main()
