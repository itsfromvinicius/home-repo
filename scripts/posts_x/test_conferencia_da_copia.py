from copy import deepcopy
from unittest.mock import Mock

from scripts.posts_x import fila, marcar, na_mao, publicar, revisar, saida
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_conferencia_ideia import EXTREMOS
from scripts.posts_x.test_ultima_conferencia import ComBarra


class Copia(ComBarra, DoApp):
    def segunda(self):
        dados = revisar.ler(self.pasta)
        versoes = dados["posts"][0]["versoes"]
        versoes.append(versoes[0] | {"n": 2, "texto": "new version"})
        revisar.gravar(self.pasta, dados)
        return dados

    def test_o_selo_do_cartao_acompanha_so_a_ultima_versao(self):
        antigo = self.dados()["selo"]
        dados = self.segunda()
        novo = self.dados()["selo"]
        self.assertNotEqual(novo, antigo)
        dados["posts"][0]["versoes"][0]["texto"] = "earlier"
        revisar.gravar(self.pasta, dados)
        self.assertEqual(self.dados()["selo"], novo)

    def test_ultima_checagem_e_selo_exato_mesmo_com_outro_cartao_antes(self):
        self.segunda()
        self.outro_post("Other")
        self.marcar_para("a", 2)
        entrada = marcar.da_revisao(fila.ler(self.pasta), "a")
        dados = revisar.ler(self.pasta)
        dados["posts"].reverse()
        primeira, ultima = dados["posts"][1]["versoes"]
        primeira["checado"], ultima["checado"] = False, True
        revisar.gravar(self.pasta, dados)
        self.assertTrue(revisar.ainda_aprovado(self.pasta, entrada))
        for selo in EXTREMOS:
            self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada | {"selo_cartao": selo}))
        primeira["checado"], ultima["checado"] = True, False
        revisar.gravar(self.pasta, dados)
        self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada))

    def test_pedido_antigo_sem_selo_nao_cobre_nota_da_barra(self):
        cartao = revisar.ler(self.pasta)["posts"][0]
        revisar.conferir_sim(self.pasta, cartao, {})
        for alvo in ("A", "4"):
            self.nota(numero="a", alvo=alvo)
            with self.assertRaisesRegex(revisar.Recusa, "mudou"):
                revisar.conferir_sim(self.pasta, cartao, {})
            revisar.conferir_sim(self.pasta, cartao, {"selo": self.dados()["selo"]})

    def test_reserva_recusa_selo_da_copia_maior_ou_menor(self):
        self.marcar_para("a", 2)
        rodada = publicar.Rodada(fila.ler(self.pasta), self.pasta, self.hora, self.caminhos())
        entrada = marcar.da_revisao(rodada.estado, "a")
        saida.conferir(rodada, entrada)
        for selo in EXTREMOS:
            with self.assertRaisesRegex(saida.Mudou, "texto ou o anexo"):
                saida.conferir(rodada, entrada | {"selo": selo})

    def test_so_o_caminho_api_cobra_por_parte(self):
        self.marcar_para("a", 2)
        base = fila.ler(self.pasta)
        for nome in ("alternativo", "site", "api"):
            estado = deepcopy(base)
            post = marcar.da_revisao(estado, "a")
            post.update(caminho=nome, toque=nome)
            caminho = Mock(nome=nome)
            caminho.publicar.side_effect = ["1", "2"]
            rodada = publicar.Rodada(estado, self.pasta, self.hora, {nome: caminho})
            self.assertEqual(rodada.mandar(post, caminho, {}), "")
            self.assertEqual(caminho.publicar.call_count, 2)
            self.assertEqual(bool(estado["gasto"]), nome == "api", nome)

    def test_a_mao_abre_a_segunda_versao_e_so_limpa_a_conferencia_ao_abrir(self):
        self.segunda()
        estado = fila.ler(self.pasta)
        anterior = {"situacao": "falhou", "frase": "antes", "falhas": [], "links": [], "quando": self.hora.isoformat()}
        estado["conferencias"] = {"a": anterior}
        fila.gravar(estado, self.pasta)
        pedido = {"id": "a", "versao": 2, "selo": self.dados()["selo"], "aparelho": "teste", "ciente": True}
        resposta, _ = na_mao.abrir(self.pasta, pedido)
        self.assertEqual(resposta["abrir"], na_mao.endereco("new version"))
        estado = fila.ler(self.pasta)
        self.assertEqual(estado["a_mao"]["a"]["partes"][0]["texto"], "new version")
        self.assertNotIn("a", estado["conferencias"])
        depois = anterior | {"frase": "depois"}
        estado["conferencias"]["a"] = depois
        fila.gravar(estado, self.pasta)
        na_mao.nao_postei(self.pasta, "a")
        estado = fila.ler(self.pasta)
        self.assertNotIn("a", estado["a_mao"])
        self.assertEqual(estado["conferencias"]["a"], depois)
