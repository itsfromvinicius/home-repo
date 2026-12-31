import unittest
from unittest.mock import MagicMock, patch

from scripts.fabrica import atualiza_aviso as aviso


def marcada(*nomes):
    return {"number": 7, "labels": [{"name": nome} for nome in nomes]}


def edicoes(gh):
    return [chamada.args[2:] for chamada in gh.call_args_list if chamada.args[:2] == ("pr", "edit")]


class Marca(unittest.TestCase):
    def test_rotular_cria_a_etiqueta_antes_de_por(self):
        gh = MagicMock()
        aviso.rotular(gh, 7)
        self.assertEqual(gh.call_args_list[0].args[:3], ("label", "create", "agent:conflito"))
        self.assertEqual(edicoes(gh), [("7", "--add-label", "agent:conflito")])

    def test_falha_marca_e_comenta_salvo_decisao_do_dono(self):
        for nomes, esperado in ((("agent:in-progress",), True), (("needs-a-human",), False)):
            with self.subTest(nomes=nomes), patch.object(aviso.paradas, "comentar") as comentar:
                alvo = aviso.paradas.Alvo(None, 7, "a" * 40, MagicMock())
                aviso.marcar_falha(alvo, marcada(*nomes), "recibo")
                adicionadas = [e for e in edicoes(alvo.exigir) if e[1] == "--add-label"]
                self.assertEqual(bool(adicionadas), esperado)
                self.assertEqual(comentar.called, esperado)

    def test_falha_ao_marcar_nao_solta_a_reserva(self):
        gh = MagicMock(side_effect=RuntimeError("o GitHub recusou"))
        alvo = aviso.paradas.Alvo(None, 7, "a" * 40, gh)
        with self.assertRaises(RuntimeError):
            aviso.marcar_falha(alvo, marcada("agent:in-progress"), "recibo")
        self.assertEqual(edicoes(gh), [])

    def test_etiqueta_vizinha_nao_vale_como_marca_nem_decisao(self):
        for nome in ("agent:blocked", "zelo"):
            with self.subTest(nome=nome), patch.object(aviso.paradas, "comentar") as comentar:
                self.assertIsNone(aviso.resolvido(marcada(nome), {"mergeStateStatus": "CLEAN"}))
                aviso.marcar_falha(aviso.paradas.Alvo(None, 7, "a" * 40, MagicMock()), marcada(nome), "recibo")
                comentar.assert_called_once()

    def test_so_solta_a_marca_sem_conflito_confirmado(self):
        casos = (
            (("agent:conflito",), "CLEAN", True),
            (("agent:conflito",), "DIRTY", False),
            (("agent:conflito",), "UNKNOWN", False),
            (("outra",), "CLEAN", False),
        )
        for nomes, estado, sai in casos:
            with self.subTest(nomes=nomes, estado=estado):
                gh, detalhe = MagicMock(), {"mergeStateStatus": estado}
                plano = dict(numero=7, novo=None, manual=aviso.RESOLVIDO) if sai else None
                self.assertEqual(aviso.resolvido(marcada(*nomes), detalhe), plano)
                aviso.desmarcar(gh, marcada(*nomes), detalhe)
                self.assertEqual(edicoes(gh), [("7", "--remove-label", "agent:conflito")] if sai else [])

    def test_so_o_conflito_que_pede_agente_vira_aviso_no_modo_limpas(self):
        for novo, manual, esperado in ((False, False, "limpas"), ("sha", False, False), (False, True, True)):
            with self.subTest(novo=novo, manual=manual):
                self.assertEqual(aviso.sem_agente(dict(novo=novo, manual=manual))["manual"], esperado)

    def test_cada_causa_tem_recibo_e_motivo_proprios(self):
        casos = ((True, "github", "`.github`"), ("limpas", "limpas", "modo `limpas`"))
        for causa, recibo, motivo in casos:
            with self.subTest(causa=causa):
                gh, api = MagicMock(), MagicMock(side_effect=lambda *a: {"login": "p"} if a == ("user",) else [[]])
                aviso.avisar(api, gh, "dono/projeto", dict(numero=7, head="abc", manual=causa))
                corpo = gh.call_args.args[-1]
                self.assertEqual(corpo.splitlines()[0], f"<!-- agent:update-branch {recibo} abc -->")
                self.assertIn(motivo, corpo)


if __name__ == "__main__":
    unittest.main()
