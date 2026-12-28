import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.robo_facebook import chrome, pedido, postar, tela


class TelaDeMentira:
    def __init__(self):
        self.passos, self.quebra, self.erro = [], "", None

    def __getattr__(self, passo):
        def fazer(*_):
            self.passos.append(passo)
            if passo == self.quebra:
                raise self.erro
            return "https://www.facebook.com/x/posts/1" if passo == "confirmar" else None

        return fazer


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.casa, self.avisos = Path(pasta.name), []
        (self.casa / "conta.json").write_text(json.dumps({"nome": "Pessoa de Teste", "perfil": "100001"}))
        (self.casa / "posts").mkdir()
        self.escrever()

    def escrever(self, nome="a", **campos):
        dados = {"texto": "One\n\ntwo é 🧪", "publico": pedido.SO_EU} | campos
        (self.casa / "posts" / f"{nome}.json").write_text(json.dumps(dados), encoding="utf-8")

    def selo(self, nome="a"):
        return pedido.selo(pedido.ler(self.casa, nome))


class Envio(Base):
    def setUp(self):
        super().setUp()
        self.tela, self.aberturas = TelaDeMentira(), 0
        self.robo = postar.Robo(self.casa, self.navegador, "", self.avisos.append, self.tela)

    @contextlib.contextmanager
    def navegador(self, _):
        self.aberturas += 1
        yield mock.Mock()

    def enviar(self, nome="a"):
        return postar.enviar(self.robo, nome, self.selo(nome))

    def test_sai_uma_vez_so(self):
        self.assertTrue(self.enviar().startswith("SAIU:"))
        self.assertEqual(self.avisos, [])
        self.assertIn("não repetir", self.enviar())
        self.assertEqual(self.tela.passos.count("clicar"), 1)

    def test_mesmo_texto_com_outro_nome_nao_sai(self):
        self.enviar()
        self.escrever("b", publico=pedido.TODOS)
        self.assertIn("não repetir", self.enviar("b"))

    def test_nao_sei_nunca_repete(self):
        for passo in ("clicar", "confirmar", "abrir_o_post", "provar"):
            with self.subTest(passo):
                self.setUp()
                self.tela.quebra, self.tela.erro = passo, tela.TelaDiferente("sumiu")
                self.assertTrue(self.enviar().startswith("NÃO SEI:"))
                self.tela.quebra = ""
                self.assertIn("não repetir", self.enviar())
                self.assertEqual((self.tela.passos.count("clicar"), len(self.avisos)), (1, 2))

    def test_parar_ligado_no_meio_impede_o_clique(self):
        self.tela.montar = lambda *_: (self.casa / postar.PARAR).touch()
        self.assertTrue(self.enviar().startswith("NÃO SAIU:"))
        self.assertNotIn("clicar", self.tela.passos)

    def test_bloqueio_para_o_robo_ate_alguem_olhar(self):
        self.tela.quebra, self.tela.erro = "abrir", tela.Bloqueio("captcha")
        self.assertIn("captcha", self.enviar())
        self.tela.quebra = ""
        self.assertIn("parado", self.enviar())
        self.assertEqual((self.aberturas, len(self.avisos)), (1, 2))

    def test_queda_no_meio_da_tentativa_nao_repete(self):
        self.tela.quebra, self.tela.erro = "clicar", KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.enviar()
        self.tela.quebra = ""
        self.assertIn("não repetir", self.enviar())

    def test_mudou_depois_de_aprovado(self):
        aprovado = self.selo()
        for campos in ({"publico": pedido.TODOS}, {"texto": "outro"}):
            self.escrever(**campos)
            self.assertIn("mudaram", postar.enviar(self.robo, "a", aprovado))
        self.assertEqual(self.aberturas, 0)

    def test_sem_vez_espera_e_pode_tentar_de_novo(self):
        with mock.patch.object(self.robo, "navegador", side_effect=chrome.SemVez("SEM FOLGA")):
            self.assertTrue(self.enviar().startswith("ESPERA:"))
        self.assertTrue(self.enviar().startswith("SAIU:"))


class Aviso(unittest.TestCase):
    def avisar(self, **feito):
        dito = io.StringIO()
        with mock.patch.object(postar.subprocess, "run", **feito) as chamado, contextlib.redirect_stderr(dito):
            postar.avisar("recado")
        return chamado.call_args.args[0], dito.getvalue()

    def test_vai_ao_chief_como_urgente_para_o_filtro_nao_segurar(self):
        comando, dito = self.avisar(return_value=mock.Mock(returncode=0))
        self.assertEqual((comando[-4:], dito), (["tell", "chief", "recado", "--urgente"], ""))

    def test_aviso_que_nao_sai_nao_derruba_o_veredito(self):
        for feito in (
            {"return_value": mock.Mock(returncode=1)},
            {"side_effect": subprocess.TimeoutExpired("x", 1)},
            {"side_effect": OSError()},
        ):
            with self.subTest(feito):
                self.assertIn("não saiu", self.avisar(**feito)[1])


class Pedidos(Base):
    def test_recusa_o_que_nao_sabe_conferir(self):
        for nome in ("v.mp4", "i.png"):
            (self.casa / "posts" / nome).write_bytes(b"x")
        casos = (
            {"texto": " "},
            {"publico": "Friends"},
            {"anexos": ["falta.png"]},
            {"anexos": ["v.mp4", "i.png"]},
            {"anexos": ["i.png"] * 6},
        )
        for campos in casos:
            with self.subTest(campos), self.assertRaises(pedido.Recusado):
                self.escrever(**campos)
                pedido.ler(self.casa, "a")
        with self.assertRaises(pedido.Recusado):
            pedido.ler(self.casa, "../a")

    def test_publico_lido_do_rotulo(self):
        casos = {
            "Edit privacy. Sharing with Only me.": pedido.SO_EU,
            "Editar privacidade. Compartilhando com Somente eu.": pedido.SO_EU,
            "Shared with Your friends": pedido.AMIGOS,
            "Shared with Public": pedido.TODOS,
            "Edit privacy. Sharing with Close friends.": "",
            "Edit privacy. Sharing with Friends except Ana.": "",
        }
        for rotulo, publico in casos.items():
            self.assertEqual(tela._publico_do_rotulo(rotulo), publico, rotulo)


if __name__ == "__main__":
    unittest.main()
