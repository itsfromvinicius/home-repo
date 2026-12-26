import socket
import threading
import time
import unittest
from unittest import mock

from scripts import agy_intermediario


class TetoDeConexoes(unittest.TestCase):
    def abrir(self, porta):
        cliente = socket.create_connection(("127.0.0.1", porta), 5)
        self.addCleanup(cliente.close)
        return cliente

    def recusado(self, porta):
        cliente = self.abrir(porta)
        cliente.sendall(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        try:
            return b"403" in cliente.recv(200)
        except ConnectionError:
            return False

    def esperar_que_atenda(self, porta):
        for _ in range(50):
            if self.recusado(porta):
                return True
            time.sleep(0.1)
        return False

    def test_conexao_a_mais_e_fechada_e_a_vaga_volta(self):
        with agy_intermediario.saida_so_para_o_google() as (porta, _):
            antes = threading.active_count()
            presas = [self.abrir(porta) for _ in range(agy_intermediario.TETO_DE_CONEXOES)]
            for _ in range(200):
                self.assertFalse(self.recusado(porta))
            self.assertLessEqual(threading.active_count() - antes, agy_intermediario.TETO_DE_CONEXOES)
            for presa in presas:
                presa.close()
            self.assertTrue(self.esperar_que_atenda(porta))

    def test_sem_thread_livre_o_intermediario_segue_de_pe(self):
        with agy_intermediario.saida_so_para_o_google() as (porta, _):
            with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
                for _ in range(agy_intermediario.TETO_DE_CONEXOES + 1):
                    self.assertFalse(self.recusado(porta))
            self.assertTrue(self.esperar_que_atenda(porta))


if __name__ == "__main__":
    unittest.main()
