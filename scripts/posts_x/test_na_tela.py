import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from scripts.posts_x import app, fila, marcar, na_tela, revisar, saiu

IDEIA = "Tests can lie\n\nSo break the code first"
PNG = b"\x89PNG um"


class NaTela(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name) / "persona/posts"
        self.pasta.mkdir(parents=True, mode=0o700)
        (self.pasta.parent / "fuso.txt").write_text("UTC", encoding="utf-8")
        self.agora = marcar.agora_no_fuso(self.pasta)

    def mexer(self, acao, *resto):
        estado = fila.ler(self.pasta)
        resposta = acao(estado, *resto, self.pasta, self.agora)
        fila.gravar(estado, self.pasta)
        return resposta

    def incluir(self, frase=IDEIA, **campos):
        return self.mexer(na_tela.incluir, [{"partes": [frase], "origem": "conversa privada"} | campos])[0]["id"]

    def perdido(self, *partes, **campos):
        return self.mexer(fila.incluir, {"partes": list(partes or [IDEIA]), "origem": "aberta"} | campos)["id"]

    def trazer(self, *pedidos, gravar=True):
        return self.mexer(na_tela.trazer if gravar else na_tela.olhar, list(pedidos))

    def marcar_so_depois_da_revisao(self, numero):
        pedido, quando = {"id": numero, "versao": 1}, self.agora + timedelta(days=1)
        with self.assertRaisesRegex(revisar.Recusa, revisar.SEM_REVISAO):
            marcar.marcar(self.pasta, pedido, quando)
        self.assertEqual([p["estado"] for p in fila.ler(self.pasta)["posts"]], ["rascunho"])
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["versoes"][-1]["checado"] = True
        revisar.gravar(self.pasta, dados)
        marcar.marcar(self.pasta, pedido, quando)

    def tela(self):
        return app.dados(self.pasta)["posts"]

    def arquivos(self):
        return {a: a.read_bytes() for a in self.pasta.rglob("*") if a.is_file()}

    def test_ideia_incluida_aparece_para_revisar_sem_aprovar_nem_marcar(self):
        imagem = self.pasta.parent / "i.png"
        imagem.write_bytes(PNG)
        numero = self.incluir(pt="Teste mente", anexo=str(imagem))
        (post,) = self.tela()
        self.assertEqual((post["id"], post["agenda"], post["pt"]), (numero, None, "Teste mente"))
        self.assertRegex(post["estado"], "revisar$")
        self.assertEqual((post["partes"][0]["texto"], bool(post["partes"][0]["imagem"])), (IDEIA, True))
        self.assertEqual([p["estado"] for p in fila.ler(self.pasta)["posts"]], ["rascunho"])

    def test_marcar_a_ideia_troca_o_rascunho_em_vez_de_duplicar(self):
        numero = self.incluir()
        self.marcar_so_depois_da_revisao(numero)
        (na_fila,) = fila.ler(self.pasta)["posts"]
        self.assertEqual(
            (na_fila["estado"], na_fila["revisao"], na_fila["origem"]), ("aprovado", numero, "conversa privada")
        )

    def test_a_mesma_ideia_noutro_dia_nao_entra_de_novo(self):
        self.incluir()
        antes = self.arquivos()
        self.agora += timedelta(days=1)
        self.assertRaisesRegex(ValueError, na_tela.JA_NA_TELA, self.incluir)
        self.assertEqual(self.arquivos(), antes)

    def test_o_que_a_tela_nao_mostra_e_recusado_em_vez_de_sumir(self):
        foto = self.pasta.parent / "i.jpg"
        foto.write_bytes(b"\xff\xd8 foto")
        self.assertRaisesRegex(ValueError, "PNG", self.incluir, anexo=str(foto))
        self.assertRaisesRegex(ValueError, "tem 3", self.incluir, partes=["um", "dois", "tres"])
        self.assertEqual((self.tela(), fila.ler(self.pasta)["posts"]), ([], []))

    def test_trazer_so_mostra_e_com_gravar_leva_uma_vez_o_texto_em_ingles(self):
        pedido = {"id": self.perdido("Teste mente"), "partes": [IDEIA, "And then fix it"], "pt": "Teste mente"}
        antes = self.arquivos()
        self.assertIn("iria para a tela", self.trazer(pedido, gravar=False)[0])
        self.assertEqual(
            {a: json.loads(c) for a, c in self.arquivos().items()}, {a: json.loads(c) for a, c in antes.items()}
        )
        self.assertIn("num texto só", self.trazer(pedido | {"pt": ["Teste mente"]}, gravar=False)[0])
        self.assertIn("na tela, para revisar", self.trazer(pedido)[0])
        self.assertIn(na_tela.JA_NA_TELA, self.trazer(pedido)[0])
        (post,) = self.tela()
        principal, resposta = post["partes"]
        self.assertEqual([principal["texto"], resposta["texto"]], pedido["partes"])
        self.assertRegex(post["estado"], "revisar$")
        self.assertIsNone(post["agenda"])

    def test_rascunho_antigo_sem_todos_os_campos_abre_na_tela_e_da_para_marcar(self):
        antigo = {"id": "25-12-antigo", "estado": "rascunho", "partes": [IDEIA]}
        antigo["quando"] = self.agora.isoformat()
        fila.gravar({"posts": [antigo]}, self.pasta)
        self.trazer({"id": "25-12-antigo"})
        self.assertEqual([p["agenda"] for p in self.tela()], [None])
        self.marcar_so_depois_da_revisao("25-12-antigo")
        self.assertEqual([p["estado"] for p in fila.ler(self.pasta)["posts"]], ["aprovado"])

    def test_o_que_saiu_ou_foi_recusado_nao_volta(self):
        saiu.anotar_na_mao(self.pasta, self.agora.isoformat(), IDEIA, None)
        publicado, recusado = self.perdido(), self.perdido("Segundo rascunho")
        velho = {
            "id": "velho",
            "titulo": "",
            "estado": "",
            "versoes": [],
            "comentarios": [],
            "opcoes": {"textos": [], "imagens": []},
        }
        revisar.nova_versao(velho, "Second draft", "", "")
        velho["versoes"][0]["pt"] = "Segundo rascunho"
        revisar.gravar(self.pasta, {"posts": [velho | {"estado": "recusado"}]})
        avisos = self.trazer({"id": publicado}, {"id": recusado})
        self.assertIn("já saiu", avisos[0])
        self.assertIn("velho (recusado)", avisos[1])
        self.assertEqual(len(revisar.ler(self.pasta)["posts"]), 1)


if __name__ == "__main__":
    unittest.main()
