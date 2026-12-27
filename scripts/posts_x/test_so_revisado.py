import unittest
from datetime import timedelta

from scripts.posts_x import fila, marcar, marcas_do_robo, revisar
from scripts.posts_x.test_caminhos_e_checks import DoApp

BARRA = "sem revisão"


class SoRevisado(DoApp):
    def setUp(self):
        super().setUp()
        (self.pasta / "LIGADO-api").touch()

    def post(self):
        return revisar.ler(self.pasta)["posts"][0]

    def estado(self, estado):
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = estado
        revisar.gravar(self.pasta, dados)

    def amanha(self):
        return {"dia": f"{marcar.agora_no_fuso(self.pasta) + timedelta(days=1):%Y-%m-%d}", "hora": "12:00"}

    def agenda(self):
        arquivos = (self.pasta / "fila.json", self.pasta / marcas_do_robo.ESTADO)
        return [a.read_bytes() if a.exists() else None for a in arquivos]

    def nada_sai(self):
        antes = self.agenda(), self.post()
        for acao, mais in (("agora", {}), ("agendar", self.amanha())):
            for caminho in ("api", "site"):
                with self.subTest(acao, caminho=caminho):
                    self.recusa(BARRA, acao, caminho=caminho, **mais)
            with self.subTest(acao, caminho="sem escolher"):
                self.recusa(BARRA, acao, selo="", **mais)
        for acao in ("mao", "aprovar"):
            with self.subTest(acao):
                self.recusa(BARRA, acao)
        self.assertEqual((self.agenda(), self.post()), antes)
        self.assertEqual(self.enviados(), [])

    def test_proposta_sem_revisao_nao_sai_por_caminho_nenhum(self):
        self.versao(checado=False)
        self.estado("para revisar")
        self.nada_sai()

    def test_nem_a_que_ele_ja_aprovou(self):
        self.versao(checado=False)
        self.estado("aprovado")
        self.nada_sai()

    def test_so_a_marca_de_verdade_vale(self):
        for marca in (None, "", "sim", 1):
            with self.subTest(marca=marca):
                self.versao(checado=marca)
                self.recusa(BARRA, "aprovar")

    def test_a_tela_mostra_e_o_botao_nasce_barrado(self):
        self.versao(checado=False)
        check = self.check("revisao")
        self.assertEqual((check["frase"], check["bloqueia"]), (revisar.SEM_REVISAO, True))

    def test_proposta_sem_revisao_aceita_nota_sem_marcar(self):
        self.versao(checado=False)
        self.estado("para revisar")
        antes = self.agenda()
        self.pedir("comentar", comentario="quero este")
        self.assertEqual((self.post()["estado"], self.agenda()), ("mudando", antes))

    def test_texto_que_ele_troca_espera_revisao(self):
        self.pedir("editar", texto="another first part")
        self.nada_sai()

    def test_resposta_que_ele_troca_espera_revisao(self):
        self.pedir("editar", texto2="another second part")
        self.nada_sai()

    def test_trocar_so_a_imagem_nao_pede_revisao(self):
        self.pedir("editar", imagem="")
        self.assertEqual(self.check("revisao")["frase"], "")
        self.pedir("agendar", caminho="api", **self.amanha())
        self.assertEqual(marcar.agenda_de(fila.ler(self.pasta), "a")["estado"], "marcado")

    def test_voltar_ao_texto_revisado_vale(self):
        self.pedir("editar", texto="another first part")
        self.pedir("editar", texto="first part")
        self.assertEqual(self.check("revisao")["frase"], "")

    def test_trocar_a_imagem_do_que_nao_foi_revisado_continua_barrado(self):
        self.versao(checado=False)
        self.pedir("editar", imagem="")
        self.nada_sai()


if __name__ == "__main__":
    unittest.main()
