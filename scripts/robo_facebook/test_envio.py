import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts.robo_facebook import chrome, marcar, pedido, postar, tela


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


class Marcado(Base):
    def marcar(self, hora, selo=None):
        chamar = mock.Mock(return_value=mock.Mock(returncode=0, stderr=""))
        with mock.patch.object(marcar, "_chamar", chamar):
            return marcar.marcar(postar.Robo(self.casa), "a", selo or self.selo(), hora), chamar

    def test_marca_com_hora_selo_e_uma_unidade_por_post(self):
        hora = datetime.now().astimezone() + timedelta(hours=1)
        dito, chamar = self.marcar(hora.isoformat())
        pedido_feito = chamar.call_args[0][0]
        self.assertTrue(dito.startswith("MARCADO:"))
        self.assertIn(f"--on-calendar=@{int(hora.timestamp())}", pedido_feito)
        self.assertEqual(pedido_feito[-4:], ["agora", "a", self.selo(), "--esperar"])

    def test_recusa_hora_sem_fuso_passada_ou_selo_errado(self):
        futuro = (datetime.now().astimezone() + timedelta(hours=1)).isoformat()
        for hora, selo in (("2099-01-01T10:00", None), ("2020-01-01T10:00-03:00", None), (futuro, "errado")):
            with self.subTest(hora), self.assertRaises(pedido.Recusado):
                self.marcar(hora, selo)

    def desmarcar(self, *de_pe, teimosas=()):
        vivas, pedidos = set(de_pe), []

        def chamar(comando):
            pedidos.append(comando)
            unidade = comando[-1]
            if "stop" in comando and unidade not in teimosas:
                vivas.discard(unidade)
            return mock.Mock(returncode=0, stderr="", stdout="active\n" if unidade in vivas else "inactive\n")

        with mock.patch.object(marcar, "_chamar", chamar):
            return marcar.desmarcar(postar.Robo(self.casa), "a"), vivas

    def test_desmarcar_para_a_hora_e_o_robo_que_ja_comecou(self):
        timer, servico = "robo-facebook-post-a.timer", "robo-facebook-post-a.service"
        for de_pe in ((timer,), (servico,), (timer, servico)):
            with self.subTest(de_pe):
                self.assertEqual(self.desmarcar(*de_pe), ("DESMARCADO: a", set()))
        self.assertEqual(self.desmarcar()[0], "NADA MARCADO: a")

    def test_desmarcar_so_afirma_o_que_conferiu(self):
        servico = "robo-facebook-post-a.service"
        self.assertTrue(self.desmarcar(servico, teimosas=(servico,))[0].startswith("NÃO DESMARQUEI"))
        with mock.patch.object(marcar, "_chamar", return_value=mock.Mock(returncode=1, stdout="", stderr="")):
            self.assertTrue(marcar.desmarcar(postar.Robo(self.casa), "a").startswith("NÃO DESMARQUEI"))
        (self.casa / "tentativas").mkdir()
        (self.casa / "tentativas" / "a.json").write_text("{}")
        self.assertIn("PODE TER SAÍDO", self.desmarcar(servico)[0])


if __name__ == "__main__":
    unittest.main()
