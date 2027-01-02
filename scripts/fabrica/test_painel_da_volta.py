import unittest

from scripts.fabrica import painel_da_volta

FOTO = "https://github.com/user-attachments/assets/a1"


def pr(corpo):
    return dict(number=5, body=corpo)


class Destino(unittest.TestCase):
    def test_so_https_ou_caminho_do_proprio_servidor(self):
        for destino in ("/", "/volta", "https://a.test", "https://a.test:8457/x?y=1#z"):
            with self.subTest(destino):
                self.assertEqual(
                    painel_da_volta.teste_da_pr(pr("## Summary\n- **Testar:** `%s`" % destino)), (destino, False)
                )
        for destino in ("//a.test", "http://a.test", "https://u@a.test", "https://a.test:0/", "https://:1/", "/á", "x"):
            with self.subTest(destino):
                self.assertEqual(painel_da_volta.teste_da_pr(pr("## Summary\nTestar: " + destino)), (None, True))

    def test_so_a_linha_do_summary_que_vale(self):
        for corpo in ("", "Testar: /x", "## Evidence\nTestar: /x", "## Summary\n> Testar: /x"):
            with self.subTest(corpo):
                self.assertEqual(painel_da_volta.teste_da_pr(pr(corpo)), (None, False))
        self.assertEqual(painel_da_volta.teste_da_pr(pr("## Summary\nTestar: /x\nTestar: /x")), ("/x", False))
        self.assertEqual(painel_da_volta.teste_da_pr(pr("## Summary\nTestar: /x\nTestar: /y")), (None, True))


class Entrega(unittest.TestCase):
    def test_o_painel_diz_que_entrou_sem_volta_ou_mexeu_na_mescla_e_como_desfazer(self):
        tarefa = dict(number=3, title="x")
        desfazer = "- **Desfazer:** reverter esta PR.\n"
        sem_volta = painel_da_volta.entrega_de(tarefa, pr(desfazer + "- **Door:** one-way\n"))
        self.assertEqual(sem_volta["aviso"], "Entrou sem volta. Como desfazer: reverter esta PR.")
        trava = [dict(filename="scripts/fabrica/travas.py")]
        mudou = painel_da_volta.entrega_de(tarefa, pr(desfazer), trava)
        self.assertEqual(mudou["aviso"], "Mudou o que decide a entrada na main. Como desfazer: reverter esta PR.")
        self.assertNotIn("aviso", painel_da_volta.entrega_de(tarefa, pr(desfazer), [dict(filename="docs/a.md")]))

    def test_o_aviso_le_a_porta_do_revisor_o_nome_antigo_e_as_duas_formas_de_escrever_a_volta(self):
        com_volta = dict(pr("Como desfazer: reverter a mudança.\nDoor: two-way\n"), head=dict(sha="a" * 40))
        revisor = f"Veredito: CLEAN\nHead: {'a' * 40}\nDoor: one-way\n"
        aviso = painel_da_volta.aviso_da_entrada
        saiu = [dict(filename="scripts/novo.py", previous_filename="scripts/fabrica/travas.py")]
        mudou = "Mudou o que decide a entrada na main. Como desfazer: reverter a mudança."
        self.assertEqual(mudou, aviso(com_volta, saiu))
        self.assertEqual("Entrou sem volta. Como desfazer: reverter a mudança.", aviso(com_volta, (), [revisor]))
        self.assertIsNone(aviso(com_volta, (), [revisor.replace("a" * 40, "b" * 40)]))
        self.assertIn("Como desfazer: a PR não diz.", aviso(pr("Door: one-way\n")))

    def test_imagens_so_entram_sem_destino_e_do_github(self):
        corpo = "## Evidence\n![antes](%s) ![mau](https://github.com.mau.test/x) ![local](/tmp/a.png)\n" % FOTO
        tarefa = dict(number=3, title="#1 · 2: Nome da tarefa")
        feita = painel_da_volta.entrega_de(tarefa, pr(corpo))
        self.assertEqual(
            feita,
            dict(
                pr=5,
                tarefa=3,
                nome="Nome da tarefa",
                testar=None,
                recusado=False,
                imagens=[dict(nome="antes", endereco=FOTO)],
            ),
        )
        com_destino = painel_da_volta.entrega_de(tarefa, pr("## Summary\nTestar: /x\n" + corpo))
        self.assertEqual((com_destino["testar"], com_destino["imagens"]), ("/x", []))


if __name__ == "__main__":
    unittest.main()
