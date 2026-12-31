import unittest
from unittest.mock import Mock, patch

from scripts.fabrica import cartografia as mapa
from scripts.fabrica.test_rodada import Git, plano


def tarefa(*deps):
    return dict(tipo="task", titulo="Enviar", pergunta="Quando?", depende=list(deps))


class Cartografia(unittest.TestCase):
    def test_plano_visivel_antes_da_confirmacao_e_retomada_legivel(self):
        dados = plano()
        dados["filhos"].append(tarefa(2))
        visivel, bruto = mapa.mostrar(dados).split("<details>")
        for valor in ("Escolher prazo", "Loja", "Frete", "Estoque", "espera Prazo", "espera Limite"):
            self.assertIn(valor, visivel)
        self.assertIn("Quantos dias?", bruto)
        self.assertIn("não", mapa.mostrar(dict(dados, notas="não")).split("<details>")[1])

    def test_limites_dos_filhos(self):
        self.assertIn("100. Enviar", mapa.mostrar(dict(plano(), filhos=[tarefa()] * 100)))
        for filhos in ({}, [tarefa()] * 101, [tarefa(0)], [tarefa(1)], [tarefa(2), tarefa()], [tarefa(), tarefa(True)]):
            with self.subTest(n=len(filhos)), self.assertRaises(mapa.Recusa):
                mapa.mostrar(dict(plano(), filhos=filhos))

    def test_pesquisa_precisa_de_entrevista_dependente(self):
        for tipo in ("benchmark", "task"):
            dados = plano()
            dados["filhos"][1]["tipo"] = tipo
            with self.subTest(tipo=tipo), self.assertRaises(mapa.Recusa):
                mapa.mostrar(dados)

    def test_retomada_busca_apenas_tickets_do_robo_em_todas_as_paginas(self):
        git = Mock()
        item = dict(user={"id": 5}, number=3)
        paginas = {
            "issues?state=all&per_page=100&page=1": [dict(user={"id": 4})] * 98
            + [dict(item, pull_request={}), dict(item, number=1)],
            "issues?state=all&per_page=100&page=2": [dict(user={"id": 6})] * 98 + [item],
        }
        git.pedir.side_effect = lambda metodo, rota: paginas.pop(rota)
        self.assertEqual(list(mapa.existentes(git, 5)), [dict(item, number=1), item])

    @patch("scripts.fabrica.etapa.privacidade")
    def test_retoma_mapa_e_filha_faltante_sem_perder_segundo_bloqueador(self, _):
        git = Git()
        for indice in (0, 2):
            git.issues.append(
                dict(number=10 + indice, id=200 + indice, body=f"<!-- chart 42 {indice} -->\nTexto", user={"id": 1})
            )
        git.relacoes["issues/10/sub_issues"] = [{"id": 202}]
        dados = plano()
        dados["filhos"].append(tarefa(2))
        self.assertEqual(mapa.criar(git, 42, 1, dados)["number"], 10)
        self.assertEqual(len(git.issues), 4)
        self.assertEqual(git.relacoes["issues/10/sub_issues"], [{"id": 202}, {"id": 103}, {"id": 104}])
        self.assertEqual(git.relacoes["issues/4/dependencies/blocked_by"], [{"id": 202}])
        self.assertNotIn("issues/10/labels", git.relacoes)
        with patch.dict("os.environ", FABRICA_MAPA="ligada"):
            mapa.criar(git, 42, 1, dados)
        self.assertEqual(git.relacoes["issues/10/labels"], [{"id": ["agent:map"]}])
