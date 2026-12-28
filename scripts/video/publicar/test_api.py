import json
import unittest
from unittest import mock

from scripts.video.publicar import api
from scripts.video.publicar.api import Resposta


def motivo(erro):
    return Resposta(403, {}, json.dumps({"error": erro}).encode()).motivo()


class MotivoSemALista(unittest.TestCase):
    def test_mostra_o_status_e_a_mensagem(self):
        erro = {"code": 403, "message": "Permission denied", "status": "PERMISSION_DENIED"}
        self.assertEqual(motivo(erro), "403 PERMISSION_DENIED: Permission denied")

    def test_so_com_a_mensagem_mostra_o_codigo_e_a_mensagem(self):
        self.assertEqual(motivo({"message": "Permission denied"}), "403: Permission denied")

    def test_corta_em_300_letras(self):
        self.assertEqual(motivo({"message": "a" * 400}), "403: " + "a" * 295)

    def test_sem_mensagem_sai_so_o_codigo(self):
        for erro in ({}, {"status": "PERMISSION_DENIED"}, {"message": ""}, {"message": None}, "negado", None):
            with self.subTest(erro=erro):
                self.assertEqual(motivo(erro), "403")

    def test_corpo_que_nao_traz_um_erro_sai_so_o_codigo(self):
        for corpo in (b"", b"<html>Forbidden</html>", b"\xff", b"{}", b"[]", b"null"):
            with self.subTest(corpo=corpo):
                self.assertEqual(Resposta(403, {}, corpo).motivo(), "403")


class MotivoComALista(unittest.TestCase):
    def test_mostra_a_razao_do_primeiro_erro(self):
        erro = {
            "errors": [{"reason": "quotaExceeded"}, {"reason": "outra"}],
            "message": "Sem cota",
            "status": "PERMISSION_DENIED",
        }
        self.assertEqual(motivo(erro), "403 quotaExceeded: Sem cota")

    def test_sem_mensagem_mostra_a_razao(self):
        self.assertEqual(motivo({"errors": [{"reason": "forbidden"}]}), "403 forbidden: ")

    def test_lista_sem_razao_sai_so_o_codigo(self):
        for lista in ([], [{}], None):
            with self.subTest(lista=lista):
                self.assertEqual(motivo({"errors": lista, "message": "Permission denied"}), "403")

    def test_corta_em_300_letras(self):
        erro = {"errors": [{"reason": "forbidden"}], "message": "a" * 400}
        self.assertEqual(motivo(erro), "403 forbidden: " + "a" * 285)


class Insistir(unittest.TestCase):
    def test_dobra_a_espera_a_cada_falha_e_desiste_na_quinta(self):
        esperas = []
        acao = mock.Mock(side_effect=api.FalhaPassageira("caiu"))
        with self.assertRaises(api.FalhaPassageira):
            api.Api(None, dormir=esperas.append).insistir(acao)
        self.assertEqual(esperas, [1, 2, 4, 8])
        self.assertEqual(acao.call_count, 5)


class Trocar(unittest.TestCase):
    def corpo_enviado(self, metodo):
        with mock.patch.object(api, "conectar") as conectar:
            conectar.return_value.getresponse.return_value.getheaders.return_value = []
            api.trocar(api.Pedido(metodo, "https://youtube.googleapis.com/x", b"dados"))
        return conectar.return_value.request.call_args.kwargs["body"]

    def test_get_vai_sem_corpo(self):
        self.assertIsNone(self.corpo_enviado("GET"))

    def test_os_outros_metodos_levam_o_corpo(self):
        for metodo in ("DELETE", "POST", "PUT"):
            with self.subTest(metodo=metodo):
                self.assertEqual(self.corpo_enviado(metodo), b"dados")


if __name__ == "__main__":
    unittest.main()
