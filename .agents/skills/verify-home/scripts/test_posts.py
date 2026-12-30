import sys
import unittest
from datetime import timedelta
from pathlib import Path


def posts():
    from scripts.posts_x import marcar, test_tela_anotar, test_tela_pagina, test_tela_responder

    class Local(test_tela_pagina.Tela):
        def setUp(self):
            super().setUp()
            limitar(self.contexto, f"http://127.0.0.1:{self.servidor.server_port}", self.erros)

        def abrir(self):
            super().abrir()
            print("WebKit abriu", self.pagina.url)

    class Notas(test_tela_anotar.NoCelular, Local):
        pass

    class Resposta(test_tela_responder.Responder, Local):
        pass

    class Agenda(Local):
        def aprovar(self):
            self.mexer("para revisar")
            self.lembrar("api")
            self.abrir()
            self.ve(".papel", "A thread about my home agents.")
            self.assertEqual(self.dados()["estado"], "para revisar")
            self.foto("antes-de-aprovar")
            self.tocar("quando")
            dia = (marcar.agora_no_fuso(self.pasta) + timedelta(days=2)).date().isoformat()
            self.tocar("outraHora", f'[data-dia="{dia}"]')
            self.pagina.fill("#outra-hora", "17:43")
            self.tocar("usarHora", '[data-hora="17:43"]')
            self.ve('.mando [data-a="marcar"]', "17:43")
            self.foto("hora-escolhida")
            self.tocar("marcar")
            self.aviso("17:43")
            self.foto("marcado")
            agenda = self.agenda()
            self.assertEqual(self.dados()["estado"], "aprovado")
            self.assertEqual((agenda["estado"], agenda["dia"], agenda["hora"]), ("marcado", dia, "17:43"))
            self.assertEqual(self.no_ar(), [])
            print("Aprovado, sem envio:", agenda)

    return unittest.TestSuite(
        [
            Notas("test_duas_frases_e_um_ponto_da_imagem_vao_juntos_numa_vez"),
            Agenda("aprovar"),
            Resposta("test_o_texto_editado_vai_no_endereco_e_fica_ate_o_postei"),
        ]
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_prova import limitar, main

    main(posts)
