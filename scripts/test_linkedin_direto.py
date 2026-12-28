import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts import linkedin_direto
from scripts.apagar_teste import Ambiente, NaoApago

CHAVE = "somente-para-teste"
PESSOA = "pessoa-falsa"
ANTIGA = {"token": CHAVE, "pessoa": PESSOA}
EMITIDA = datetime.now(UTC).isoformat()
NOVA = {**ANTIGA, "emitida": EMITIDA, "expires_in": 86400}
EMISSAO = json.dumps({"access_token": CHAVE, "expires_in": 86400})


class TestBloqueio(unittest.TestCase):
    def setUp(self):
        self.proibidos = []
        for nome in (
            "builtins.input",
            "getpass.getpass",
            "socket.getaddrinfo",
            "socket.socket.connect",
            "subprocess.Popen",
        ):
            remendo = mock.patch(nome, side_effect=AssertionError(nome))
            self.addCleanup(remendo.stop)
            self.proibidos.append(remendo.start())

    def tearDown(self):
        for chamada in self.proibidos:
            chamada.assert_not_called()

    def test_comandos_recusam_sem_perguntar(self):
        for acao in ("guardar", "provar"):
            with (
                self.subTest(acao),
                redirect_stdout(io.StringIO()) as saida,
                mock.patch.object(Path, "open") as abrir,
                mock.patch.object(Path, "touch") as reservar,
            ):
                self.assertEqual(linkedin_direto.main([acao]), 1)
                abrir.assert_not_called()
                reservar.assert_not_called()
                self.assertEqual(saida.getvalue().strip(), linkedin_direto.BLOQUEIO)

    def test_sem_arquivo_nao_cria_nada(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            ambiente = Ambiente(raiz / "provas", raiz, dizer=mock.Mock())
            self.assertEqual(linkedin_direto.guardar(EMISSAO, ambiente, emitida=EMITIDA), 1)
            self.assertEqual(linkedin_direto.provar_direto(ambiente), 1)
            self.assertFalse(list(raiz.iterdir()))

    def test_sem_flag_de_escape(self):
        with mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as erro:
            linkedin_direto.main(["provar", "--publicar"])
        self.assertEqual(erro.exception.code, 2)

    def test_arquivos_antigos_e_novos_intactos_mesmo_com_sim(self):
        for dados in (ANTIGA, NOVA):
            with self.subTest(formato=list(dados)), tempfile.TemporaryDirectory() as pasta:
                raiz = Path(pasta)
                provas = raiz / "provas"
                provas.mkdir()
                (raiz / "sim-do-dono-ao-vivo.txt").write_text("linkedin-direto")
                for caminho, conteudo in (
                    ("linkedin-apagar/acesso.json", dados),
                    ("apagador/contas.json", {"linkedin_pessoa": PESSOA, "linkedin": "perfil-falso"}),
                ):
                    arquivo = raiz / caminho
                    arquivo.parent.mkdir()
                    arquivo.write_text(json.dumps(conteudo))
                    arquivo.chmod(0o600)
                falas = []
                ambiente = Ambiente(provas, raiz, dizer=falas.append)
                antes = {p: p.read_bytes() for p in raiz.rglob("*") if p.is_file()}
                with mock.patch.object(Path, "open") as abrir, mock.patch.object(Path, "touch") as reservar:
                    self.assertEqual(linkedin_direto.guardar(CHAVE, ambiente), 1)
                    self.assertEqual(linkedin_direto.guardar(EMISSAO, ambiente, emitida=EMITIDA), 1)
                    self.assertEqual(linkedin_direto.provar_direto(ambiente), 1)
                    abrir.assert_not_called()
                    reservar.assert_not_called()
                self.assertEqual(falas, [linkedin_direto.BLOQUEIO] * 3)
                self.assertNotIn(CHAVE, " ".join(falas))
                self.assertEqual(antes, {p: p.read_bytes() for p in raiz.rglob("*") if p.is_file()})
                self.assertEqual(list(provas.iterdir()), [])


class TestValidacoes(unittest.TestCase):
    def test_validade_incerta_vencida_ou_curta(self):
        agora = datetime.now(UTC)
        casos = [
            ANTIGA,
            {**NOVA, "emitida": agora.replace(tzinfo=None).isoformat()},
            {**NOVA, "emitida": (agora + timedelta(hours=1)).isoformat()},
            {**NOVA, "emitida": (agora - timedelta(days=2)).isoformat()},
            *({**NOVA, "expires_in": valor} for valor in (None, "86400", True, 0, 3600, 60 * 86400 + 1)),
        ]
        for indice, dados in enumerate(casos):
            with self.subTest(indice), self.assertRaisesRegex(NaoApago, "validade"):
                linkedin_direto.validar_emissao(dados)
        linkedin_direto.validar_emissao(NOVA)

    def test_conta_esperada_guardada_e_retornada_devem_coincidir(self):
        for esperada, guardada, recebida in (
            (None, PESSOA, PESSOA),
            (PESSOA, None, PESSOA),
            (PESSOA, PESSOA, None),
            ("outra", PESSOA, PESSOA),
            (PESSOA, "outra", PESSOA),
            (PESSOA, PESSOA, "outra"),
        ):
            with self.subTest(esperada, guardada=guardada, recebida=recebida), self.assertRaises(NaoApago):
                linkedin_direto.validar_identidade(esperada, guardada, 200, {"sub": recebida, "name": "Pessoa"})

    def test_consulta_falhou_ou_resposta_incompleta(self):
        dados = {"sub": PESSOA, "name": "Pessoa"}
        for codigo, resposta in ((401, dados), (503, dados), (200, {}), (200, {"sub": PESSOA})):
            with self.subTest(codigo), self.assertRaises(NaoApago):
                linkedin_direto.validar_identidade(PESSOA, PESSOA, codigo, resposta)
        linkedin_direto.validar_identidade(PESSOA, PESSOA, 200, dados)
