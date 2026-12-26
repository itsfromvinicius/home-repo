import json
import unittest

from scripts.posts_x import fila, marcar, revisar, saiu, vps_partes
from scripts.posts_x.test_toque import ComToque

FONTES = ["ia:0a1b2c", "https://x.com/i/web/status/1", "manual"]


class Fontes(ComToque):
    def rascunho(self, **mais):
        dados = revisar.ler(self.pasta)
        dados["posts"][0].update(mais)
        revisar.gravar(self.pasta, dados)

    def linhas(self):
        return [linha.get("fontes") for linha in saiu.ler(self.pasta)]

    def test_cada_parte_que_o_robo_publica_leva_as_fontes(self):
        self.rascunho(fontes=FONTES)
        self.assertEqual(self.tocar(), "Saiu.")
        self.assertEqual(self.linhas(), [FONTES, FONTES])

    def test_outra_rede_tambem_leva_as_fontes(self):
        self.rascunho(fontes=FONTES)
        linha = {campo: "1" for campo in ("quando", "conta", "peca", "id", "link")} | {"rede": "youtube", "chave": "first part", "situacao": "saiu"}
        saiu.registrar({"registro": [linha]}, self.pasta)
        self.assertEqual(self.linhas(), [FONTES])

    def test_o_anotado_a_mao_e_pelo_robo_da_vps_leva_as_fontes_e_completar_as_mantem(self):
        self.rascunho(fontes=FONTES)
        agora = marcar.agora_no_fuso(self.pasta).isoformat()
        saiu.anotar_na_mao(self.pasta, agora, "first part", None)
        saiu.anotar_do_robo(self.pasta, agora, "second part", None)
        self.assertEqual(saiu.completar(self.pasta, [("first part", "9", agora)]), 1)
        self.assertEqual(self.linhas(), [FONTES, FONTES])
        self.assertTrue(saiu.anotado(self.pasta, marcar.agora_no_fuso(self.pasta), "first part"))

    def test_sem_o_campo_ou_com_rascunhos_ilegiveis_a_linha_sai_como_antes(self):
        agora = marcar.agora_no_fuso(self.pasta).isoformat()
        saiu.anotar_na_mao(self.pasta, agora, "first part", None)
        (self.pasta / "revisar/posts.json").write_text("{")
        saiu.anotar_na_mao(self.pasta, agora, "second part", None)
        esperadas = {"quando", "rede", "conta", "peca", "chave", "id", "link", "por", "selo"}
        self.assertEqual([set(linha) for linha in saiu.ler(self.pasta)], [esperadas, esperadas])

    def test_so_id_e_link_sao_copiados(self):
        self.rascunho(fontes=["whatsapp:ab12", "uma frase de outra pessoa", "+55 85 99999-0000", {"nome": "x"}])
        saiu.anotar_na_mao(self.pasta, marcar.agora_no_fuso(self.pasta).isoformat(), "first part", None)
        self.assertEqual(self.linhas(), [["whatsapp:ab12"]])

    def test_texto_igual_em_dois_rascunhos_fica_sem_fonte(self):
        self.rascunho(fontes=FONTES)
        dados = revisar.ler(self.pasta)
        dados["posts"].append(dados["posts"][0] | {"id": "outro", "fontes": ["ia:ff"]})
        revisar.gravar(self.pasta, dados)
        saiu.anotar_na_mao(self.pasta, marcar.agora_no_fuso(self.pasta).isoformat(), "first part", None)
        self.assertEqual(self.linhas(), [None])

    def test_comentar_e_marcar_regravam_o_rascunho_sem_perder_o_campo(self):
        self.rascunho(fontes=FONTES)
        post = revisar.ler(self.pasta)["posts"][0]
        selos = [marcar.selo_da_tela(self.pasta, post["versoes"][-1]), vps_partes.selo(vps_partes.ler(self.pasta, "a"))]
        revisar.agir(self.pasta, "comentar", {"id": "a", "versao": 1, "comentario": "nota", "alvo": "texto", "uid": "1"})
        self.rascunho(estado="aprovado")
        marcar.marcar(self.pasta, {"id": "a", "versao": 1, "pedido": None}, marcar.agora_no_fuso(self.pasta).replace(hour=23, minute=0))
        fila.gravar(fila.ler(self.pasta), self.pasta)
        self.assertEqual(revisar.ler(self.pasta)["posts"][0]["fontes"], FONTES)
        self.rascunho(fontes=[])
        self.assertEqual([marcar.selo_da_tela(self.pasta, post["versoes"][-1]), vps_partes.selo(vps_partes.ler(self.pasta, "a"))], selos)


if __name__ == "__main__":
    unittest.main()
