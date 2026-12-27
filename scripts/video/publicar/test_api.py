import json
import unittest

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


if __name__ == "__main__":
    unittest.main()
