import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from pathlib import Path


def posts():
    from scripts.posts_x import marcar, test_tela_anotar, test_tela_pagina, test_tela_responder

    class Local(test_tela_pagina.Tela):
        def setUp(self):
            super().setUp()
            origem = f"http://127.0.0.1:{self.servidor.server_port}/"

            def limitar(rota):
                url = rota.request.url
                if url.startswith(origem):
                    rota.continue_()
                else:
                    self.erros.append(f"Fora da cópia: {url}")
                    rota.abort()

            self.contexto.route("**/*", limitar)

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
            self.tocar("escolherDia", f'[data-dia="{dia}"]')
            self.pagina.fill("#outra-hora", "17:43")
            self.foto("hora-escolhida")
            self.pagina.click('#folha [data-a="marcar"]')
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


def provar():
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    pasta = Path(tempfile.mkdtemp(prefix="verify-home-"))
    print(f"Provas: {pasta}", flush=True)
    os.environ.update(FOTOS_DA_TELA=str(pasta), CREW_STATE_DIR=str(pasta))
    with (pasta / "resultado.txt").open("w", encoding="utf-8") as registro:
        with redirect_stdout(registro), redirect_stderr(registro):
            resultado = unittest.TextTestRunner(verbosity=2).run(posts())
    print((pasta / "resultado.txt").read_text(encoding="utf-8"))
    if resultado.skipped or not any(pasta.glob("*.png")):
        print("FALHOU: confira Playwright, WebKit e FOTOS_DA_TELA.")
        return False
    return resultado.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if provar() else 1)
