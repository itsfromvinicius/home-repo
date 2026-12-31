import json
from unittest.mock import patch

from scripts.posts_x import api, fila, mao, marcar, marcas_do_robo, publicar, revisar
from scripts.posts_x.caminho import NaoPublicou
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_conferencia_ideia import EXTREMOS
from scripts.posts_x.test_envio_ideia import ComIdeia
from scripts.posts_x.test_ultima_conferencia import ComBarra


class Abertura(ComBarra, DoApp):
    def aprovar(self):
        revisar.agir(self.pasta, "aprovar", {"id": "a", "versao": 1, "selo": self.dados()["selo"]})
        return json.loads((self.pasta / mao.ARQUIVO).read_text())

    def motivo(self, numero=None):
        vista = mao.carregar(self.pasta, numero)[0]["versao"]
        return mao.porque_nao_abrir(self.pasta, numero, vista)

    def test_o_sim_precisa_coincidir_com_o_cartao_e_com_a_copia_da_mao(self):
        copia = self.aprovar()
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        certo = copia["selo_aprovado"]
        arquivo = self.pasta / mao.ARQUIVO
        for outro in EXTREMOS:
            with self.subTest(outro=outro):
                post["selo_aprovado"] = outro
                revisar.gravar(self.pasta, dados)
                self.assertIn("mudou", self.motivo())
                post["selo_aprovado"] = certo
                revisar.gravar(self.pasta, dados)
                arquivo.write_text(json.dumps(copia | {"selo_aprovado": outro}))
                self.assertIn("mudou", self.motivo())
                arquivo.write_text(json.dumps(copia))
                self.assertEqual(self.motivo(), "")
        self.versao(texto="Edited after approval")
        self.assertIn("mudou", self.motivo())

    def test_a_pagina_aberta_exige_o_mesmo_post_aprovado_e_a_ultima_checagem(self):
        self.aprovar()
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        for numero in ("0", "z"):
            dados["posts"] = [post | {"id": numero, "estado": "postado"}, post]
            revisar.gravar(self.pasta, dados)
            self.assertEqual(self.motivo(), "")
        for estado in ("aguardando", "postado", "para revisar"):
            dados["posts"] = [post | {"estado": estado}]
            revisar.gravar(self.pasta, dados)
            self.assertIn("mudou", self.motivo())
        primeira = post["versoes"][0]
        dados["posts"] = [post]
        post["versoes"].append(primeira | {"n": 2, "checado": False})
        revisar.gravar(self.pasta, dados)
        self.assertIn("mudou", self.motivo())
        dados["posts"] = []
        revisar.gravar(self.pasta, dados)
        self.assertIn("mudou", self.motivo())

    def test_cartao_antigo_sem_prova_so_abre_sem_pendencia_da_versao_atual(self):
        dados = revisar.ler(self.pasta)
        post = dados["posts"][0]
        primeira = post["versoes"][0]
        ultima = primeira | {"n": 2, "checado": False}
        post["versoes"].append(ultima)
        revisar.gravar(self.pasta, dados)
        self.assertIn("mudou", self.motivo("a"))
        primeira["checado"], ultima["checado"] = False, True
        revisar.gravar(self.pasta, dados)
        self.assertEqual(self.motivo("a"), "")
        for alvo, versao, abre in (("texto", 1, True), ("barra", 2, True), ("texto", 2, False)):
            post["comentarios"] = [{"versao": versao, "alvo": alvo, "comentario": "Change"}]
            revisar.gravar(self.pasta, dados)
            self.assertEqual(self.motivo("a") == "", abre, (alvo, versao))
        post["comentarios"] = []
        for campo in ({"revogacao": 1}, {"ideia_id": "origem"}):
            dados["posts"] = [post | campo]
            revisar.gravar(self.pasta, dados)
            self.assertIn("mudou", self.motivo("a"))
        dados["posts"] = [post]
        revisar.gravar(self.pasta, dados)
        self.assertEqual(self.motivo("a"), "")
        for alvo in ("4", "D"):
            self.nota(numero="a", alvo=alvo)
            self.assertNotEqual(revisar.selo_da_barra(self.pasta, "a"), revisar.SEM_NOTAS)
            self.assertIn("mudou", self.motivo("a"))


class Confirmacao(ComBarra, ComIdeia):
    def test_cartao_comum_confere_a_imagem_ate_entrar_na_agenda(self):
        pedido = {"id": "a", "versao": 1, "selo": self.dados()["selo"]} | self.horario
        post = next(p for p in revisar.ler(self.pasta)["posts"] if p["id"] == "a")
        foto = post["versoes"][0]["imagem"]
        conferir = revisar.conferir_sim

        def trocar(*args):
            conferir(*args)
            (self.pasta / "revisar/img" / foto).write_bytes(b"new image")

        with patch.object(revisar, "conferir_sim", trocar), self.assertRaises(revisar.Recusa):
            marcar.agendar(self.pasta, pedido)
        with self.assertRaises(revisar.Recusa):
            marcar.agendar(self.pasta, pedido)
        self.assertIsNone(marcar.da_revisao(fila.ler(self.pasta), "a"))
        marcar.agendar(self.pasta, pedido | {"selo": self.dados()["selo"]})
        self.assertEqual(marcar.da_revisao(fila.ler(self.pasta), "a")["estado"], "aprovado")

    def test_recuperar_e_comentar_nao_reciclam_selos_da_mesma_versao(self):
        self.revisar_texto()
        for numero in ("a", self.ident):
            vistos = {self.dados(numero)["selo"]}
            pedido = {"id": numero, "versao": 1}
            for _ in range(2):
                self.tocar_app("recusar", pedido)
                self.tocar_app("recuperar", pedido)
                vistos.add(self.dados(numero)["selo"])
            self.assertEqual(len(vistos), 3)
            for n in (1, 2):
                self.tocar_app("comentar", pedido | {"comentario": f"Change {n}"})
                vistos.add(self.dados(numero)["selo"])
            self.assertEqual(len(vistos), 5)

    def test_cada_comentario_revoga_um_sim(self):
        for n in (1, 2):
            self.pedir("aprovar")
            self.pedir("comentar", comentario=f"Change {n}")
            post = next(p for p in revisar.ler(self.pasta)["posts"] if p["id"] == "a")
            self.assertEqual(post["revogacao"], n)
            self.assertNotIn("selo_aprovado", post)

    def test_aprovacao_de_antes_da_revogacao_nao_libera_o_mesmo_texto(self):
        self.pedir("agendar", caminho="api", **self.horario)
        estado = fila.ler(self.pasta)
        post = marcar.da_revisao(estado, "a")
        self.assertTrue(revisar.ainda_aprovado(self.pasta, post))
        self.tocar_app("recusar", {"id": "a", "versao": 1})
        self.tocar_app("recuperar", {"id": "a", "versao": 1})
        self.pedir("aprovar")
        self.assertFalse(revisar.ainda_aprovado(self.pasta, post))

    def test_na_fila_so_duvida_e_chamada_de_outro_executor_bloqueiam(self):
        estado = fila.ler(self.pasta)
        casos = {
            "chamando": (True, False),
            "duvida": (True, True),
            "esperando": (False, False),
            "marcado": (False, False),
            "nao_saiu": (False, False),
            "saiu": (False, False),
        }
        for fase, esperado in casos.items():
            (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps({"a": {"fase": fase}}))
            self.assertEqual(tuple(fila.em_duvida(self.pasta, estado, executor=n) for n in ("b", "a")), esperado, fase)

    def test_nota_nova_bloqueia_mesmo_com_selo_antigo_maior_ou_menor(self):
        self.nota(numero="a")
        self.pedir("agendar", caminho="api", **self.horario)
        estado = fila.ler(self.pasta)
        post = marcar.da_revisao(estado, "a")
        for antigo in EXTREMOS:
            post["barra"] = antigo
            fila.gravar(estado, self.pasta)
            avisos = self.relogio(self.hora)
            self.assertEqual(self.x.pedidos, [])
            self.assertIn("depois do seu sim", " ".join(avisos))

    def test_nota_na_barra_muda_o_selo_do_cartao_comum_nos_dois_sentidos(self):
        original = self.dados()["selo"]
        for alvo in ("A", "4", "D"):
            self.nota(numero="a", alvo=alvo)
            self.assertNotEqual(self.dados()["selo"], original)

    def test_resposta_alheia_nao_conta_como_primeira_parte_do_fio(self):
        self.pedir("agendar", caminho="api", **self.horario)
        self.x.agora = self.hora
        self.x.publicar({"text": "first part", "reply": {"in_reply_to_tweet_id": "999"}})
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["first part", "first part", "second part"])
        _, primeira, segunda = self.x.no_ar
        self.assertEqual(segunda["referenced_tweets"], [{"type": "replied_to", "id": primeira["id"]}])
        rodada = publicar.Rodada(fila.ler(self.pasta), self.pasta, self.hora, self.caminhos())
        post = marcar.da_revisao(rodada.estado, "a")
        self.assertEqual(rodada.ler_a_conta(post, 1, self.hora), segunda["id"])

    def test_perder_aprovacao_durante_a_subida_preserva_a_decisao_mesmo_na_falha(self):
        self.pedir("agendar", caminho="api", **self.horario)
        estado = fila.ler(self.pasta)

        def interromper(*_):
            atual = fila.ler(self.pasta)
            marcar.da_revisao(atual, "a")["estado"] = destino
            fila.gravar(atual, self.pasta)
            raise NaoPublicou("offline")

        for destino in ("recusado", "rascunho", ""):
            fila.gravar(estado, self.pasta)
            with patch.object(api.Api, "subir", interromper):
                self.relogio(self.hora)
            salvo = marcar.da_revisao(fila.ler(self.pasta), "a")
            self.assertEqual(salvo["estado"], destino)
            self.assertEqual(self.no_ar(), [])
