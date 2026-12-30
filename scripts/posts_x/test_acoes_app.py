import json
import threading
import unittest

from scripts.posts_x import app, fila, marcar, revisar
from scripts.posts_x.test_app import Base


class Acoes(Base):
    def agir(self, acao, **pedido):
        return app.agir(self.pasta, acao, {"id": "a", "versao": 1} | pedido)

    def recusa(self, acao, **pedido):
        with self.assertRaises(revisar.Recusa):
            self.agir(acao, **pedido)

    def marcar_pelo_app(self, **pedido):
        return self.agir("agendar", dia=f"{self.hora:%Y-%m-%d}", hora=f"{self.hora:%H:%M}", **pedido)

    def post(self):
        return revisar.ler(self.pasta)["posts"][0]

    def textos(self):
        self.rodar()
        return [corpo["text"] for corpo in self.enviados()]

    def test_aprovar_so_aprova(self):
        self.agir("aprovar")
        self.assertEqual((self.post()["estado"], self.agenda()), ("aprovado", None))
        self.assertEqual(self.textos(), [])

    def test_aprovar_versao_velha_e_recusado(self):
        self.agir("editar", texto="new part")
        self.recusa("aprovar")
        self.assertEqual(self.post()["estado"], "para revisar")

    def test_recusar_tira_da_agenda_e_nada_sai(self):
        self.marcar_pelo_app()
        resposta, aviso = self.agir("recusar")
        self.assertTrue(resposta["tirado_da_agenda"])
        self.assertIn("RECUSOU", aviso)
        self.assertEqual((self.post()["estado"], self.textos()), ("recusado", []))

    def test_recuperar_volta_para_revisar_sem_agenda(self):
        self.marcar_pelo_app()
        self.agir("recusar")
        self.agir("recuperar")
        self.assertEqual((self.post()["estado"], self.agenda()), ("para revisar", None))
        self.recusa("aprovar")
        self.agir("aprovar", selo=marcar.selo_do_cartao(self.pasta, self.post()))
        self.assertEqual(self.textos(), [])

    def test_recuperar_so_o_que_foi_recusado(self):
        self.marcar_pelo_app()
        self.recusa("recuperar")
        self.assertEqual(self.post()["estado"], "aprovado")

    def test_comentar_guarda_uma_vez_e_tira_da_agenda(self):
        self.marcar_pelo_app()
        self.agir("comentar", comentario="muda", uid="u1")
        self.agir("comentar", comentario="muda", uid="u1")
        self.assertEqual([c["comentario"] for c in self.post()["comentarios"]], ["muda"])
        self.assertEqual((self.post()["estado"], self.agenda(), self.textos()), ("mudando", None, []))

    def test_varias_notas_entram_juntas_uma_vez_com_trecho_e_versao(self):
        self.marcar_pelo_app()
        um = {"uid": "u1", "versao": 1, "alvo": "texto", "trecho": "first part", "comentario": "fraco"}
        dois = {"uid": "u2", "versao": 1, "alvo": "imagem", "trecho": "x.png", "x": 25, "y": 30, "comentario": "tira"}
        tres = {"uid": "u3", "versao": 1, "alvo": "geral", "trecho": None, "comentario": "mais curto"}
        aviso = self.agir("comentar", notas=[um, dois, dois])[1]
        self.assertIn("«first part»: fraco", aviso)
        self.assertIsNone(self.agir("comentar", notas=[um, dois])[1])
        self.agir("comentar", notas=[dois, tres])
        guardadas = [
            {chave: nota[chave] for chave in pedida}
            for nota, pedida in zip(self.post()["comentarios"], (um, dois, tres), strict=True)
        ]
        self.assertEqual((guardadas, self.agenda()), ([um, dois, tres], None))

    def test_nota_vazia_no_meio_nao_guarda_nenhuma(self):
        for notas in ([{"uid": "u1", "comentario": "boa"}, {"uid": "u2", "comentario": " "}], [], ["x"], "x"):
            self.recusa("comentar", notas=notas)
        self.assertEqual(self.post()["comentarios"], [])

    def test_editar_pede_outro_sim_e_so_o_texto_novo_sai(self):
        self.marcar_pelo_app()
        self.agir("editar", texto="new part")
        self.assertEqual((self.post()["estado"], self.agenda()), ("para revisar", None))
        self.assertEqual(self.textos(), [])
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["versoes"][-1]["checado"] = True
        revisar.gravar(self.pasta, dados)
        self.marcar_pelo_app(versao=2)
        self.assertEqual(self.textos(), ["new part", "second part"])

    def test_editar_e_recusar_o_que_saiu_sao_recusados(self):
        self.marcar_pelo_app()
        self.rodar()
        self.recusa("editar", texto="new part")
        self.recusa("recusar")
        self.assertEqual(len(self.post()["versoes"]), 1)

    def test_agendar_de_novo_troca_a_hora_e_sai_uma_vez(self):
        self.marcar_pelo_app()
        velha = self.hora
        self.hora += marcar.timedelta(hours=1)
        self.marcar_pelo_app()
        self.assertEqual(len(fila.ler(self.pasta)["posts"]), 1)
        self.hora, nova = velha, self.hora
        self.assertEqual(self.textos(), [])
        self.hora = nova
        self.assertEqual(self.textos(), ["first part", "second part"])
        self.recusa("agendar", dia=f"{nova:%Y-%m-%d}", hora=f"{nova:%H:%M}")

    def test_agendar_versao_velha_ou_hora_passada_e_recusado(self):
        self.recusa("agendar", dia="2020-01-01", hora="12:00")
        self.recusa("agendar", dia="", hora="")
        self.agir("editar", texto="new part")
        with self.assertRaises(revisar.Recusa):
            self.marcar_pelo_app()
        self.assertIsNone(self.agenda())

    def test_tirar_nao_deixa_sair_e_nao_mexe_no_que_saiu(self):
        self.marcar_pelo_app()
        self.agir("tirar")
        self.assertEqual((self.agenda(), self.textos()), (None, []))
        self.marcar_pelo_app()
        self.assertEqual(len(self.textos()), 2)
        self.recusa("tirar")
        self.assertEqual(self.agenda()["estado"], "publicado")

    def test_parar_segura_tudo_e_soltar_devolve(self):
        self.marcar_pelo_app()
        self.agir("parar")
        self.recusa("agora")
        self.assertEqual(self.textos(), [])
        self.agir("soltar")
        self.assertEqual(len(self.textos()), 2)

    def test_acao_desconhecida_nao_faz_nada(self):
        self.recusa("publicar")
        self.assertEqual((self.post()["estado"], json.dumps(self.agenda())), ("para revisar", "null"))

    def test_dois_toques_em_agendar_ao_mesmo_tempo_marcam_um(self):
        linhas = [threading.Thread(target=self.marcar_pelo_app) for _ in range(4)]
        for linha in linhas:
            linha.start()
        for linha in linhas:
            linha.join()
        self.assertEqual(len(fila.ler(self.pasta)["posts"]), 1)
        self.assertEqual(len(self.textos()), 2)


if __name__ == "__main__":
    unittest.main()
