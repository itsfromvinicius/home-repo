import json
import unittest
from unittest import mock

from scripts import linkedin_direto
from scripts.apagar_teste import TEXTO, Ambiente
from scripts.test_apagar_teste import CHAVE, CONTAS, URN, Atendente, Base

GUARDADO = {"token": CHAVE, "pessoa": "abc-1"}


class AtendenteDireto(Atendente):
    def do_GET(self):
        if self.path != "/v2/userinfo":
            return super().do_GET()
        mundo = self.server.mundo
        self.server.mundo.pedidos.append(("GET", "userinfo"))
        return self.responder(mundo.codigo_da_pessoa, {"sub": mundo.pessoa, "name": "Pessoa Falsa"})

    def do_POST(self):
        mundo = self.server.mundo
        mundo.criados.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        if mundo.criar == "cai":
            return self.connection.close()
        self.send_response(mundo.criar)
        self.send_header("X-RestLi-Id", mundo.numero)
        self.send_header("Content-Length", "0")
        return self.end_headers()


class TestDireto(Base):
    def setUp(self):
        with mock.patch("scripts.test_apagar_teste.Atendente", AtendenteDireto):
            self.preparar("linkedin")
        self.mundo.criados, self.mundo.criar, self.mundo.numero = [], 201, URN
        self.mundo.codigo_da_pessoa, self.mundo.pessoa = 200, "abc-1"
        self.contas = self.pasta / "apagador/contas.json"
        self.contas.write_text(json.dumps({**CONTAS, "linkedin_pessoa": "abc-1"}))
        self.provas = self.pasta / "teste/provas"
        self.provas.mkdir(parents=True)
        self.sim = self.provas.parent / "sim-do-dono-ao-vivo.txt"
        self.sim.write_text("linkedin-direto")
        self.ambiente = Ambiente(self.provas, self.pasta, self.enderecos, lambda _: None, self.falas.append)
        self.acesso = self.pasta / "linkedin-apagar/acesso.json"
        self.acesso.write_text(json.dumps(GUARDADO))

    def provar(self):
        codigo = linkedin_direto.provar_direto(self.ambiente)
        self.assertNotIn(CHAVE, " ".join(self.falas))
        return codigo

    def test_publica_um_apaga_o_mesmo_e_nao_repete(self):
        self.assertEqual(self.provar(), 0)
        self.assertEqual(self.mundo.apagados(), [URN])
        self.assertIn("APAGADO", self.falas[-1])
        self.assertEqual([(c["author"], c["commentary"]) for c in self.mundo.criados], [("urn:li:person:abc-1", TEXTO)])
        self.assertEqual(self.provar(), 1)
        self.assertEqual(len(self.mundo.criados), 1)

    def test_sem_sim_ou_sem_dono_da_chave_nao_publica(self):
        self.acesso.write_text(json.dumps({"token": CHAVE}))
        self.assertEqual(self.provar(), 1)
        self.assertIn("não diz de quem é", self.falas[-1])
        self.sim.write_text("linkedin")
        self.assertEqual(self.provar(), 1)
        self.assertIn("sem o sim", self.falas[-1])
        self.sim.unlink()
        self.assertEqual(self.provar(), 1)
        self.assertEqual(self.mundo.criados, [])

    def test_sem_resposta_clara_nao_repete_nem_apaga(self):
        for criar, numero in (("cai", URN), (403, URN), (201, "outra coisa")):
            with self.subTest(criar=criar, numero=numero):
                (self.provas / "direto-linkedin.unico").unlink(missing_ok=True)
                self.mundo.criar, self.mundo.numero, self.mundo.criados = criar, numero, []
                self.assertEqual(self.provar(), 2)
                self.assertEqual(len(self.mundo.criados), 1)
                self.assertIn("NÃO SEI se publicou", self.falas[-1])
        self.assertEqual(self.mundo.apagados(), [])

    def test_post_que_nao_confere_fica_e_o_link_aparece(self):
        self.mundo.autor = "outra"
        self.assertEqual(self.provar(), 2)
        self.assertEqual(self.mundo.apagados(), [])
        self.assertIn(URN, self.falas[-1])
        self.assertIn("apague à mão", self.falas[-1])

    def test_nao_apagou_para_e_da_o_link(self):
        self.mundo.apagar = "ignora"
        self.assertEqual(self.provar(), 2)
        self.assertEqual(len(self.mundo.apagados()), 1)
        self.assertIn(URN, self.falas[-1])

    def test_guardar_confere_antes_e_nao_mostra_a_chave(self):
        self.acesso.unlink()
        self.assertEqual(linkedin_direto.guardar("", self.ambiente), 1)
        self.assertEqual(linkedin_direto.guardar("com espaço", self.ambiente), 1)
        self.mundo.codigo_da_pessoa = 401
        self.assertEqual(linkedin_direto.guardar(CHAVE, self.ambiente), 1)
        self.assertFalse(self.acesso.exists())
        self.mundo.codigo_da_pessoa = 200
        self.assertEqual(linkedin_direto.guardar(f" {CHAVE}\n", self.ambiente), 0)
        self.assertEqual(json.loads(self.acesso.read_text()), GUARDADO)
        self.assertEqual(self.acesso.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(CHAVE, " ".join(self.falas))
        self.assertIn("Pessoa Falsa", self.falas[-2])
        self.assertIn("Guardada", self.falas[-1])

    def test_chave_de_outra_conta_com_o_mesmo_nome_nao_e_guardada(self):
        self.acesso.unlink()
        self.mundo.pessoa = "outra-2"
        self.assertEqual(linkedin_direto.guardar(CHAVE, self.ambiente), 1)
        self.assertIn("outra conta", self.falas[-1])
        self.assertFalse(self.acesso.exists())

    def test_chave_guardada_de_outra_conta_nao_publica(self):
        self.acesso.write_text(json.dumps({**GUARDADO, "pessoa": "outra-2"}))
        self.assertEqual(self.provar(), 1)
        self.assertIn("outra conta", self.falas[-1])
        self.assertEqual(self.mundo.criados, [])
        self.assertFalse((self.provas / "direto-linkedin.unico").exists())

    def test_sem_a_conta_esperada_nao_guarda_nem_publica_e_diz_o_que_anotar(self):
        self.contas.write_text(json.dumps(CONTAS))
        self.assertEqual(self.provar(), 1)
        self.assertIn("falta linkedin_pessoa", self.falas[-1])
        self.assertIn("guarde a chave de novo", self.falas[-1])
        self.assertNotIn("abc-1", " ".join(self.falas))
        self.acesso.unlink()
        self.assertEqual(linkedin_direto.guardar(CHAVE, self.ambiente), 1)
        self.assertIn("Pessoa Falsa, número abc-1", self.falas[-2])
        self.assertIn("anote lá o número", self.falas[-1])
        self.assertFalse(self.acesso.exists())
        self.assertEqual(self.mundo.criados, [])


del Base

if __name__ == "__main__":
    unittest.main()
