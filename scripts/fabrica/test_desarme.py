import contextlib
import io
import unittest
from datetime import UTC, datetime
from unittest import mock

from scripts.fabrica import entrada, passo
from scripts.fabrica.test_passo import HEAD, simulado
from scripts.freios.github_api import ErroDoGitHub


class DesarmeComLeituraQueFalha(unittest.TestCase):
    def test_pr_armada_e_parada_desarma_mesmo_se_a_releitura_falhar(self):
        api, leituras = simulado(), []
        api.recursos["pulls/12"].update(auto_merge={"merge_method": "merge"}, labels=[{"name": "needs-a-human"}])
        ler = api._ler

        def falha_na_segunda(rota):
            leituras.append(rota)
            if leituras.count("pulls/12") > 1:
                raise ErroDoGitHub("o GitHub respondeu 502")
            return ler(rota)

        with (
            mock.patch.object(api, "_ler", falha_na_segunda),
            mock.patch.object(entrada, "permissao_por_id", return_value="write"),
            mock.patch.object(passo, "exigir") as gh,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.suppress(ErroDoGitHub),
        ):
            passo.automatico(api, 12, "labeled", HEAD)
        self.assertIn(("pr", "merge", "12", "--disable-auto"), [um.args for um in gh.call_args_list])


class DesarmeComLeituraBoa(unittest.TestCase):
    def test_a_releitura_manda_sobre_a_pr_recebida(self):
        for recebida, atual, vezes in ((None, {"merge_method": "merge"}, 1), ({"merge_method": "merge"}, None, 0)):
            cliente = mock.Mock()
            cliente.pedir.return_value = {"auto_merge": atual}
            with (
                self.subTest(atual=atual),
                mock.patch.object(passo, "exigir") as gh,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                passo.desarmar(cliente, {"number": 12, "auto_merge": recebida}, "parada")
                self.assertEqual(vezes, gh.call_count)


class PrNaFila(unittest.TestCase):
    def test_falha_nao_mexe_na_pr_que_espera_a_vez(self):
        api = simulado()
        api.recursos["pulls/12"].update(labels=[{"name": "agent:queued"}])
        with (
            mock.patch.object(entrada, "permissao_por_id", return_value="write"),
            mock.patch.object(passo, "exigir") as gh,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            passo.automatico(api, 12, "falha", HEAD)
        self.assertEqual([], api.efeitos)
        gh.assert_not_called()

    def test_espera_longa_nao_avisa(self):
        cliente = mock.Mock()
        cliente.pedir.return_value = {"auto_merge": None}
        pr = {"number": 12, "labels": [{"name": "agent:queued"}], "head": {"sha": HEAD}}
        with mock.patch.object(passo.paradas, "comentar") as avisar, contextlib.redirect_stdout(io.StringIO()):
            passo.conferir_reserva(cliente, pr, datetime(2099, 1, 1, tzinfo=UTC))
        avisar.assert_not_called()
        cliente.todas.assert_not_called()


if __name__ == "__main__":
    unittest.main()
