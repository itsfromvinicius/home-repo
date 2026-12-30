from unittest.mock import patch

from scripts.posts_x import fila, marcas_do_robo, revisar, robo_pc, vps_video
from scripts.posts_x.test_envio_ideia import ComIdeia
from scripts.posts_x.test_vps import mp4

EXTREMOS = ("0" * 64, "f" * 64)
SEM_SIM = ("", "aguardando", "mudando", "para revisar", "postado", "recusado")


class Conferencia(ComIdeia):
    def test_tela_velha_para_antes_de_tentar_marcar(self):
        pedido = self.revisar_texto()
        for selo in EXTREMOS:
            aviso = self.tocar_app("agora", pedido | {"selo": selo}, 409)
            self.assertIn("depois que a tela abriu", aviso["erro"])
            self.assertIsNone(self.entrada())
            self.assertEqual(self.x.pedidos, [])

    def test_copia_na_fila_precisa_bater_nos_dois_sentidos(self):
        pedido = self.revisar_texto()
        for selo in EXTREMOS:
            with patch.object(fila, "selo_do_post", return_value=selo):
                aviso = self.tocar_app("agora", pedido, 409)
            self.assertIn("entrar na fila", aviso["erro"])
            self.assertIsNone(self.entrada())
            self.assertEqual(self.x.pedidos, [])

    def test_selo_da_revisao_nao_pode_ser_maior_nem_menor_que_o_agendado(self):
        self.marcar()
        entrada = self.entrada()
        for selo in EXTREMOS:
            self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada | {"selo": selo}))
        self.assertEqual(self.x.pedidos, [])

    def test_cartao_sem_ideia_tambem_para_se_a_barra_mudar(self):
        self.pedir("agendar", caminho="api", **self.horario)
        estado = fila.ler(self.pasta)
        for selo in EXTREMOS:
            fila.gravar(estado, self.pasta)
            with patch.object(revisar, "selo_da_barra", return_value=selo):
                self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
            self.assertEqual(self.x.pedidos, [])

    def test_aprovacao_do_cartao_seguinte_nao_libera_o_anterior(self):
        self.pedir("agendar", caminho="api", **self.horario)
        self.outro_post("Another approved card")
        dados = revisar.ler(self.pasta)
        certo = revisar._achar(dados, "a")
        outro = revisar._achar(dados, "b")
        certo["estado"] = "para revisar"
        dados["posts"] = [outro, certo]
        revisar.gravar(self.pasta, dados)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def duas_versoes(self):
        self.tocar_app("editar", self.visto() | {"texto": "Second draft"})
        return self.revisar_texto() | self.horario

    def conferir_estados(self, permite):
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        primeira, ultima = post["versoes"]
        for estado in SEM_SIM:
            post["estado"] = estado
            revisar.gravar(self.pasta, dados)
            self.assertFalse(permite(), estado)
        post["estado"] = "aprovado"
        for checada in (False, True):
            primeira["checado"], ultima["checado"] = not checada, checada
            revisar.gravar(self.pasta, dados)
            self.assertEqual(permite(), checada)
        self.assertEqual(self.x.pedidos, [])

    def test_fila_confere_so_o_aviso_da_ultima_versao(self):
        pedido = self.duas_versoes()
        self.tocar_app("agendar", pedido)
        entrada = self.entrada()
        self.assertEqual((entrada["ideia_id"], entrada["versao"]), (self.ident, 2))
        self.conferir_estados(lambda: revisar.ainda_aprovado(self.pasta, entrada))
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["Second draft"])

    def pelo_robo(self, pedido):
        with patch.object(robo_pc, "_selo_do_robo", return_value="simulado"):
            self.tocar_app("agendar", pedido | {"caminho": "site"})
        return marcas_do_robo.ler(self.pasta)[self.ident]

    def test_robo_grava_e_confere_a_ultima_versao(self):
        pedido = self.duas_versoes()
        ficha = self.pelo_robo(pedido)
        self.assertEqual((ficha["ideia_id"], ficha["versao"], ficha["selo"]), (self.ident, 2, pedido["selo"]))
        self.conferir_estados(lambda: not robo_pc._impedido(self.pasta, self.ident, ficha))

    def test_video_liberado_para_robo_nao_abre_a_mao_nem_vai_pela_api(self):
        casa = self.pasta / "casa-vps"
        casa.mkdir()
        (casa / vps_video.ACEITA).write_text("video", encoding="utf-8")
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        post["versoes"][-1]["imagem"] = revisar.guardar_video(self.pasta, mp4())
        revisar.gravar(self.pasta, dados)
        pedido = self.revisar_texto() | self.horario
        for acao in ("agendar", "mao"):
            aviso = self.tocar_app(acao, pedido | {"aparelho": "celular"}, 409)
            self.assertEqual(aviso["erro"], revisar.SO_PELO_ROBO)
        self.assertFalse(fila.ler(self.pasta).get("a_mao"))
        self.assertIsNone(self.entrada())
        self.assertEqual(self.pelo_robo(pedido)["selo"], pedido["selo"])
        self.assertEqual(self.x.pedidos, [])
