import os
import subprocess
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


def dirigir(pasta):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    os.environ.update(FOTOS_DA_TELA=str(pasta), CREW_STATE_DIR=str(pasta))
    with (pasta / "resultado.txt").open("w", encoding="utf-8") as registro:
        with redirect_stdout(registro), redirect_stderr(registro):
            resultado = unittest.TextTestRunner(verbosity=2).run(posts())
    return resultado.wasSuccessful() and not resultado.skipped and any(pasta.glob("*.png"))


def provar():
    pasta = Path(tempfile.mkdtemp(prefix="verify-home-"))
    print(f"Provas: {pasta}", flush=True)
    rede = pasta / "rede-negada.txt"
    with tempfile.TemporaryDirectory() as tmp:
        so = Path(tmp) / "loopback.so"
        fonte = Path(__file__).with_name("loopback.c")
        subprocess.run(["gcc", "-shared", "-fPIC", fonte, "-ldl", "-o", so], check=True)
        preload = f"{so}:{os.environ.get('LD_PRELOAD', '')}"
        env = dict(os.environ, LD_PRELOAD=preload, VERIFY_HOME_REDE=str(rede))
        filho = subprocess.run([sys.executable, "-I", __file__, str(pasta)], env=env)
    with (pasta / "resultado.txt").open("a", encoding="utf-8") as registro:
        if rede.exists():
            print("FALHOU: tentativa fora do loopback", rede.read_text(), file=registro)
        if filho.returncode:
            print("FALHOU: confira Playwright, WebKit e os prints.", file=registro)
    print((pasta / "resultado.txt").read_text(encoding="utf-8"))
    return not filho.returncode and not rede.exists()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.exit(0 if provar() else 1)
    if "loopback.so" not in Path("/proc/self/maps").read_text():
        sys.exit("FALHOU: proteção de rede não carregada")
    sys.exit(0 if dirigir(Path(sys.argv[1])) else 1)
