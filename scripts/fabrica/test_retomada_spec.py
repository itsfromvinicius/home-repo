import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.fabrica import divisao, entrada, fila, test_divisao, tickets
from scripts.fabrica.test_divisao import BLOQUEIOS, COMENTARIOS, FILHAS, LISTA, PAI, PLANO, GitHub, Interrompido, Recusa


def criar(cortes):
    gh = GitHub()
    gh.confirmar()
    for _ in range(cortes):
        gh.interromper_apos_gravar()
        with unittest.TestCase().assertRaises(Interrompido):
            gh.dividir()
    return gh


class FilhaManual(unittest.TestCase):
    def direta(self, gh, item):
        with (
            TemporaryDirectory() as pasta,
            patch.object(entrada, "ler_issue", return_value=item),
            patch.object(entrada, "Cliente", return_value=gh),
            patch.object(Path, "write_text") as escrever,
        ):
            saida = Path(pasta) / "saida"
            entrada.ticket({"GITHUB_OUTPUT": str(saida), "GITHUB_REPOSITORY": gh.repositorio, "ISSUE_NUMBER": "4"})
            liberada = saida.read_text() == "liberado=sim\n"
            self.assertEqual(escrever.called, liberada)
            return liberada

    def test_spec_sem_plano_respeita_o_bloqueio_nativo(self):
        gh = GitHub()
        pai = f"https://api.github.com/repos/{gh.repositorio}/{PAI}"
        item = dict(number=4, title="Entrega manual", body="Uma entrega", comments=[], parent_issue_url=pai)
        gh.recursos["issues/4"] = item
        pedido = fila.Pedido(4, "", frozenset(), item["body"])
        for estado in (None, "open", "closed"):
            with self.subTest(estado=estado):
                gh.recursos[BLOQUEIOS] = [{"state": estado}] if estado else []
                self.assertEqual(self.direta(gh, item), estado != "open")
                self.assertEqual(fila.livres(gh, [pedido], 1), set() if estado == "open" else {4})

    def test_sem_pai_so_o_titulo_padrao_impede_a_admissao(self):
        gh = GitHub()
        gh.recursos["issues/4"] = {"title": "Entrega"}
        self.assertTrue(divisao.livre(gh, "Entrega", 4))
        gh.recursos["issues/4"]["title"] = "#2 · 2: Entrega"
        self.assertFalse(divisao.livre(gh, "Entrega", 4))

    def test_pai_externo_nao_e_avulsa(self):
        gh = GitHub()
        gh.recursos["issues/4"] = {"parent_issue_url": "https://api.github.com/repos/outro/repo/issues/2"}
        self.assertFalse(divisao.livre(gh, "Entrega", 4, []))


class Retomada(unittest.TestCase):
    def test_quantidade_de_filhas_e_numeros_do_recibo(self):
        gh = criar(7)
        spec, _, fonte = divisao.ler(gh, 2, divisao.versao(gh.recursos[PAI]), test_divisao.DONO)
        a, b = gh.recursos[FILHAS]
        for filhas, ids in (([a], [3]), ([a, b, a], [3, 4]), ([a, b, dict(a, number=5)], [3, 4]), ([a, b], [3, 4, 4])):
            with self.subTest(ids=ids, quantidade=len(filhas)), self.assertRaises(Recusa):
                gh.recursos[FILHAS] = filhas
                divisao.validar_filhas(gh, (spec, fonte), PLANO, ids)

    def test_editado(self):
        gh = criar(0)
        gh.recursos[COMENTARIOS][0].update(updated_at="2026-01-02T00:00:00Z")
        self.assertFalse(test_divisao.Divisao().fluxo(gh))
        self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_edicao_no_mesmo_segundo_nao_passa_pelo_relogio_do_rest(self):
        gh = criar(0)
        gh.recursos["c0"] = gh.recursos[COMENTARIOS][0]["created_at"]
        with self.assertRaises(Recusa):
            gh.dividir()
        self.assertFalse(gh.efeitos)

    def test_voltar_ao_corpo_ou_titulo_antigo_exige_novo_aceite(self):
        data = "2026-01-02T00:00:00Z"
        for mudanca in ({"lastEditedAt": data}, {"timelineItems": {"nodes": [{"createdAt": data}]}}):
            gh = criar(0)
            gh.recursos["edicao"].update(mudanca)
            with self.assertRaises(Recusa):
                gh.dividir()
            self.assertFalse(gh.efeitos)
            gh.confirmar()
            agora = "2026-01-03T00:00:00Z"
            gh.recursos[COMENTARIOS][-1].update(id=101, created_at=agora, updated_at=agora)
            gh.dividir()
            self.assertIn("issuecomment-101", gh.recursos["issues/3"]["body"])
            gh.recursos["edicao"]["lastEditedAt"] = agora
            self.assertFalse(divisao.livre(gh, gh.recursos["issues/3"]["body"], 3))

    def test_marca(self):
        for cortes in (5, 7):
            gh = criar(cortes)
            item = gh.recursos["issues/4"]
            item.update(body="sem marca", title="Outro")
            self.assertFalse(divisao.livre(gh, item["body"], 4))
            self.assertFalse(fila.livres(gh, [fila.Pedido(4, "", frozenset(), item["body"])], 1))

    def test_orfa(self):
        gh = criar(2)
        item = gh.recursos["issues/3"]
        item["body"] = item["body"].split("<!-- tarefa-da-spec:")[0]
        with self.assertRaises(Recusa):
            gh.dividir()
        self.assertEqual(len(gh.efeitos), 2)

    def test_pagina_desatualizada(self):
        gh = criar(2)
        gh.recursos[LISTA] = [gh.recursos[PAI]]
        with self.assertRaises(Recusa):
            gh.dividir()
        self.assertEqual(len(gh.efeitos), 2)

    def test_criacao_incerta_no_fluxo_nao_repete_post_mesmo_com_duas_listas_vazias(self):
        gh = criar(0)
        real = gh.pedir

        def perder_resposta(metodo, rota, *args):
            resultado = real(metodo, rota, *args)
            if metodo == "POST" and rota == "issues":
                raise Interrompido
            return resultado

        fluxo = test_divisao.Divisao().fluxo
        with patch.object(gh, "pedir", perder_resposta), self.assertRaises(Interrompido):
            fluxo(gh)
        gh.recursos[LISTA].pop(0)
        fluxo(gh)
        self.assertIn("incerta", gh.recursos[COMENTARIOS][-1]["body"])
        self.assertEqual(sum(r == "issues" for _, r, _ in gh.efeitos), 1)

    def test_antes_do_fim(self):
        gh = criar(5)
        real = gh.pedir

        def post(metodo, rota, *args):
            resultado = real(metodo, rota, *args)
            if metodo == "POST" and rota == BLOQUEIOS:
                gh.recursos[FILHAS].pop()
                gh.recursos[BLOQUEIOS].clear()
            return resultado

        with patch.object(gh, "pedir", post), self.assertRaises(Recusa):
            gh.dividir()
        self.assertFalse(divisao.registro(gh.recursos[COMENTARIOS], divisao.FIM))

    def test_fim(self):
        for rota in (FILHAS, BLOQUEIOS, COMENTARIOS):
            gh = criar(7)
            if rota == COMENTARIOS:
                fim = gh.recursos[rota][-1]
                fim["body"] = fim["body"].replace("#4", "#3")
            else:
                gh.recursos[rota].pop()
            with self.assertRaises(Recusa):
                gh.dividir()
            self.assertFalse(divisao.livre(gh, gh.recursos["issues/3"]["body"], 3))
            self.assertEqual(len(gh.efeitos), 7)

    def test_prevalece(self):
        gh = criar(1)
        gh.dividir([PLANO[0], dict(PLANO[1], depende=[])])
        gh.conferir(self)

    def test_reconfere(self):
        gh = criar(1)
        item = gh.recursos[COMENTARIOS][-1]
        item["body"] = item["body"].split("\n")[0] + "\n[]"
        with self.assertRaises(Recusa):
            gh.dividir()
        self.assertEqual(len(gh.efeitos), 1)

    def test_divisao_desligada_por_padrao(self):
        with self.assertRaisesRegex(Recusa, "desligada"):
            tickets.processar({"FABRICA_AGENTES": "ligada"}, criar(0), {}, "preparar")
