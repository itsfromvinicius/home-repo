import base64
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import assinatura, divisao, rigor
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, PAI, PLANO, SPEC, GitHub
from scripts.freios.registro_da_pr import grave

ACTIONS = {"login": "github-actions[bot]", "id": 41898282}
ORIGEM = "https://decisoes.exemplo.test"
RP = "decisoes.exemplo.test"
SORTEIO = "a" * 64
LIVRES = [PLANO[0], dict(PLANO[1], depende=[])]


def b64(dados):
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def openssl(*args, entrada=None):
    return subprocess.run(["openssl", *args], input=entrada, capture_output=True, check=True).stdout


def novo_par(pasta, nome):
    privada = Path(pasta, nome)
    openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(privada))
    publica = openssl("ec", "-in", str(privada), "-pubout", "-outform", "DER")
    return privada, base64.b64encode(publica).decode()


def comentar(gh, corpo, autor=DONO, editado=False):
    data = "2026-01-02T00:00:00Z"
    gh.recursos[COMENTARIOS].append(
        {
            "id": 200 + len(gh.recursos[COMENTARIOS]),
            "body": corpo,
            "user": autor,
            "created_at": data,
            "updated_at": "2026-01-03T00:00:00Z" if editado else data,
        }
    )


class InicioAutomatico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = tempfile.TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        cls.privada, publica = novo_par(pasta.name, "dono.pem")
        cls.intrusa, cls.publica_intrusa = novo_par(pasta.name, "intrusa.pem")
        cls.passkey = {"rpId": RP, "origem": ORIGEM, "chaves": {"celular": publica}}

    def setUp(self):
        self.gh = GitHub()
        self.gh.confirmar()
        self.gh.dividir(LIVRES)
        comentar(self.gh, assinatura.comentario_do_pedido(SORTEIO), ACTIONS)

    def recibo(self, privada=None, bandeiras=0x05, trocar=None, **pedido):
        dados = {"repo": self.gh.repositorio, "numero": 2, "versao": divisao.versao(self.gh.recursos[PAI])}
        dados.update(pedido)
        sorteio = dados.pop("sorteio", SORTEIO)
        cliente = {
            "type": "webauthn.get",
            "challenge": assinatura.desafio(sorteio=sorteio, **dados),
            "origin": ORIGEM,
        }
        cliente.update(trocar or {})
        texto = json.dumps(cliente).encode()
        autenticador = hashlib.sha256(RP.encode()).digest() + bytes([bandeiras]) + bytes(4)
        assinado = openssl(
            "dgst",
            "-sha256",
            "-sign",
            str(privada or self.privada),
            entrada=autenticador + hashlib.sha256(texto).digest(),
        )
        return {
            "id": "celular",
            "clientDataJSON": b64(texto),
            "authenticatorData": b64(autenticador),
            "signature": b64(assinado),
        }

    def entregar(self, recibo, autor=DONO):
        comentar(self.gh, assinatura.SIM + json.dumps(recibo), autor)

    def iniciaveis(self, passkey=None):
        return assinatura.iniciaveis(self.gh, 2, passkey or self.passkey)

    def test_frase_correta_sem_assinatura_nao_inicia_nada(self):
        for numero in (3, 4):
            self.assertTrue(divisao.livre(self.gh, self.gh.recursos[f"issues/{numero}"]["body"], numero))
        self.gh.efeitos.clear()
        self.assertEqual(self.iniciaveis(), [])
        self.assertFalse(self.gh.efeitos)

    def test_sem_chave_cadastrada_na_main_nada_inicia(self):
        self.entregar(self.recibo())
        self.assertEqual(assinatura.iniciaveis(self.gh, 2), [])

    def test_assinatura_valida_inicia_cada_tarefa_livre_uma_vez(self):
        recibo = self.recibo()
        self.entregar(recibo, ACTIONS)
        self.entregar(recibo)
        self.assertEqual(self.iniciaveis(), [3, 4])

    def test_tarefa_ja_pedida_ou_fechada_nao_volta(self):
        self.entregar(self.recibo())
        self.gh.recursos["issues/3"]["labels"] = [{"name": "agent:implement"}]
        self.assertEqual(self.iniciaveis(), [4])
        self.gh.recursos["issues/4"]["state"] = "closed"
        self.assertEqual(self.iniciaveis(), [])

    def test_tarefa_bloqueada_espera(self):
        self.gh = GitHub()
        self.gh.confirmar()
        self.gh.dividir()
        comentar(self.gh, assinatura.comentario_do_pedido(SORTEIO), ACTIONS)
        self.entregar(self.recibo())
        self.assertEqual(self.iniciaveis(), [3])

    def test_assinatura_sem_a_confirmacao_nao_basta(self):
        self.entregar(self.recibo())
        self.gh.recursos[COMENTARIOS].pop(0)
        self.assertEqual(self.iniciaveis(), [])

    def test_assinatura_sem_pedido_nao_basta(self):
        self.gh.recursos[COMENTARIOS].pop()
        self.entregar(self.recibo(sorteio=None))
        self.assertEqual(self.iniciaveis(), [])

    def test_spec_que_mudou_depois_do_sim(self):
        self.entregar(self.recibo())
        self.gh.recursos[PAI]["body"] = SPEC.replace("celular", "tablet")
        self.assertFalse(assinatura.assinada(self.gh, 2, self.passkey))
        self.assertEqual(self.iniciaveis(), [])

    def test_so_inicia_tarefas_da_versao_assinada(self):
        atual = self.gh.recursos[PAI]
        outra = dict(atual, body=SPEC.replace("celular", "tablet"))
        self.entregar(self.recibo(versao=divisao.versao(outra)))
        self.gh.recursos[PAI] = outra
        self.gh.trocar_depois(PAI, lambda recursos: recursos.update({PAI: atual}))
        self.assertEqual(self.iniciaveis(), [])
        self.assertIs(self.gh.recursos[PAI], atual)

    def test_recibos_recusados(self):
        casos = {
            "outra spec": dict(numero=9),
            "outro repositório": dict(repo="dono/outro"),
            "outra versão": dict(versao="0" * 64),
            "pedido diferente": dict(sorteio="b" * 64),
            "chave não cadastrada": dict(privada=self.intrusa),
            "sem verificação do usuário": dict(bandeiras=0x01),
            "sem presença": dict(bandeiras=0x04),
            "outra origem": dict(trocar={"origin": "https://outra.exemplo.test"}),
            "cadastro no lugar do sim": dict(trocar={"type": "webauthn.create"}),
            "dentro de outra página": dict(trocar={"crossOrigin": True}),
        }
        valido = len(self.gh.recursos[COMENTARIOS])
        for nome, mudanca in casos.items():
            with self.subTest(nome):
                del self.gh.recursos[COMENTARIOS][valido:]
                self.entregar(self.recibo(**mudanca))
                self.assertEqual(self.iniciaveis(), [])

    def test_conteudo_assinado_alterado_em_um_caractere(self):
        for campo in ("clientDataJSON", "authenticatorData", "signature"):
            with self.subTest(campo):
                recibo = self.recibo()
                dados = bytearray(base64.urlsafe_b64decode(recibo[campo] + "=="))
                dados[-2] ^= 1
                recibo[campo] = b64(bytes(dados))
                self.assertFalse(assinatura.conferida(recibo, self.recibo_desafio(), self.passkey))

    def recibo_desafio(self):
        return assinatura.desafio(self.gh.repositorio, 2, divisao.versao(self.gh.recursos[PAI]), SORTEIO)

    def test_recibo_intacto_confere(self):
        self.assertTrue(assinatura.conferida(self.recibo(), self.recibo_desafio(), self.passkey))

    def test_rp_id_de_outro_site(self):
        passkey = dict(self.passkey, rpId="outro.exemplo.test")
        self.assertFalse(assinatura.conferida(self.recibo(), self.recibo_desafio(), passkey))

    def test_chave_trocada_no_cadastro(self):
        passkey = dict(self.passkey, chaves={"celular": self.publica_intrusa})
        self.assertFalse(assinatura.conferida(self.recibo(), self.recibo_desafio(), passkey))

    def test_dados_do_autenticador(self):
        base = hashlib.sha256(RP.encode()).digest() + bytes([0x05]) + bytes(4)
        self.assertTrue(assinatura.toque_no_site(base, RP))
        self.assertTrue(assinatura.toque_no_site(base + b"extensao", RP))
        self.assertFalse(assinatura.toque_no_site(base[:-1], RP))
        for primeiro in (0x00, 0xFF):
            self.assertFalse(assinatura.toque_no_site(bytes([primeiro]) + base[1:], RP))

    def test_origem_e_tipo_exatos(self):
        for campo, valor in (("origin", "a"), ("origin", "z"), ("type", "webauthn.zzz"), ("type", "a")):
            with self.subTest(campo=campo, valor=valor):
                recibo = self.recibo(trocar={campo: valor})
                self.assertFalse(assinatura.conferida(recibo, self.recibo_desafio(), self.passkey))

    def test_so_as_tarefas_marcadas_desta_spec(self):
        filha = self.gh.recursos["issues/3"]
        self.assertTrue(assinatura.por_comecar(filha, 2))
        for numero in (1, 9):
            self.assertFalse(assinatura.por_comecar(filha, numero))
        self.assertFalse(assinatura.por_comecar(dict(filha, body="Manual"), 2))
        espera = [{"name": "fabrica:espera-conserto"}]
        self.assertFalse(assinatura.por_comecar(dict(filha, labels=espera), 2))

    def test_recibo_malformado_nao_derruba_nem_esconde_o_valido(self):
        for corpo in ("nada", "[]", "{}", '{"id": []}', json.dumps(dict(self.recibo(), signature="á"))):
            comentar(self.gh, assinatura.SIM + corpo)
        self.assertEqual(self.iniciaveis(), [])
        self.entregar(self.recibo())
        self.assertEqual(self.iniciaveis(), [3, 4])

    def test_recibo_colado_pelo_site_do_github_vale(self):
        comentar(self.gh, assinatura.SIM.replace("\n", "\r\n") + json.dumps(self.recibo()))
        self.assertEqual(self.iniciaveis(), [3, 4])

    def iniciaveis_ou_erro(self):
        try:
            return self.iniciaveis()
        except RecursionError:
            return "derrubou a conferência"

    def test_recibo_ilegivel_de_outra_conta_nao_impede_o_valido(self):
        fundo = "[" * 50_000
        outra = {"login": "visita", "id": 99}
        valido = len(self.gh.recursos[COMENTARIOS])
        for corpo in (fundo, json.dumps(dict(self.recibo(), clientDataJSON=b64(fundo.encode())))):
            with self.subTest(corpo[:20]):
                del self.gh.recursos[COMENTARIOS][valido:]
                comentar(self.gh, assinatura.SIM + corpo, outra)
                self.assertEqual(self.iniciaveis_ou_erro(), [])
                self.entregar(self.recibo())
                self.assertEqual(self.iniciaveis_ou_erro(), [3, 4])

    def test_pedido_novo_substitui_o_anterior(self):
        self.entregar(self.recibo())
        comentar(self.gh, assinatura.comentario_do_pedido("b" * 64), ACTIONS)
        self.assertEqual(self.iniciaveis(), [])

    def test_pedido_so_vale_se_for_do_actions_e_sem_edicao(self):
        pedido = self.gh.recursos[COMENTARIOS].pop()
        self.entregar(self.recibo())
        for autor, editado in ((DONO, False), (ACTIONS, True)):
            comentar(self.gh, pedido["body"], autor, editado)
            self.assertEqual(self.iniciaveis(), [])
        comentar(self.gh, pedido["body"], ACTIONS)
        self.assertEqual(self.iniciaveis(), [3, 4])

    def test_pedido_novo_sorteia_um_valor_diferente(self):
        primeiro, segundo = assinatura.comentario_do_pedido(), assinatura.comentario_do_pedido()
        self.assertNotEqual(primeiro, segundo)
        self.assertRegex(primeiro, assinatura.PEDIDO)


class Trava(unittest.TestCase):
    def test_conferidor_e_cadastro_so_mudam_com_sim_do_dono(self):
        for nome in ("scripts/fabrica/assinatura.py", "scripts/fabrica/passkey_do_dono.json"):
            self.assertIn(nome, rigor.TRAVAS)
            self.assertTrue(grave([nome]))


if __name__ == "__main__":
    unittest.main()
