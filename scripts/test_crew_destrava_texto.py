import unittest
from unittest import mock

from scripts import test_crew_destrava as destrava
from scripts.fabrica import test_espera_fluxo as fluxo
from scripts.fabrica.test_passo import HEAD, VELHO
from scripts.fabrica.test_rigor import oficial

pergunta_do_dono = destrava.pergunta_do_dono
CLARO = "## Para decidir\n- **Muda:** Agentes passam a avisar quando param. O resto segue igual.\n- **Blast Radius:** a Fábrica para\n- **Desfazer:** reverter a mudança\n"
PARADA = f"<!-- fabrica:fluxo-espera-sim {VELHO} {HEAD} 99 -->\nTexto\n\n- Quer mudar: `.github/workflows/agent-implement.yml`\n"


class Fluxo(destrava.Caso):
    def parada(self, cartao="", pr=False):
        api = destrava.Fabrica(pr=pr)
        api.comentar(f"{PARADA}\n{cartao}")
        self.t.varrer(api)
        return api

    def test_caso_1682_sem_texto_claro_vai_ao_chief(self):
        self.parada()
        self.assertEqual([], self.destrava())
        self.assertTrue(self.avisos("cartão Para decidir"))

    def test_cartao_sem_um_dos_tres_campos_vai_ao_chief(self):
        for campo in ("Muda", "Blast Radius", "Desfazer"):
            with self.subTest(campo):
                self.t.guardar_avisados({})
                antes = len(self.avisos("cartão Para decidir"))
                self.parada(CLARO.replace(f"**{campo}:**", "**Outro:**"))
                self.assertEqual([], self.destrava())
                self.assertEqual(antes + 1, len(self.avisos("cartão Para decidir")))

    def test_titulo_diz_o_que_passa_a_fazer_e_o_numero_vira_link(self):
        self.parada(CLARO)
        (tela,) = self.d.lista()["faltam"]
        self.assertEqual("Agentes passam a avisar quando param", tela["titulo"])
        self.assertEqual("https://github.com/dono/home-repo/issues/7", tela["link"])
        self.assertEqual("#7", tela["destrava"]["rotulo"])
        self.assertIn("Muda: Agentes passam a avisar quando param. O resto segue igual", tela["saber"])
        self.assertIn("Risco: a Fábrica para", tela["saber"])
        self.assertEqual("Desfazer: reverter a mudança", tela["se_errar"])
        self.assertEqual("Aprovar só abre a PR. Entrar de vez pede outro sim.", tela["efeito"])
        self.assertNotIn(".yml", str({campo: tela[campo] for campo in ("titulo", "saber", "efeito")}))

    def test_em_pr_ja_aberta_aprovar_so_atualiza_a_pr(self):
        self.parada(CLARO, pr=True)
        self.assertEqual("Aprovar só atualiza a PR. Entrar de vez pede outro sim.", self.aberta()["efeito"])


class Mescla(destrava.CasoDaMescla):
    def test_caso_1691_titulo_sem_numero(self):
        self.t.varrer(self.api)
        d = self.aberta()
        self.assertEqual("A trava fica mais firme", d["titulo"])
        self.assertNotRegex(d["titulo"] + d["efeito"], r"\d|PR")

    def test_pergunta_antiga_na_tela_e_refeita(self):
        self.t.varrer(self.api)
        velha = self.aberta()["id"]
        self.mudar(velha, question="PR #12: pode entrar?")
        self.t.varrer(self.api)
        self.assertNotEqual(velha, self.aberta()["id"])

    def test_sem_frase_clara_vai_ao_chief(self):
        self.parar(oficial())
        self.api.pr["body"] = destrava.CARTAO.replace("a trava fica mais firme", "muda o agent-implement.yml")
        self.t.varrer(self.api)
        self.assertEqual([], self.destrava())
        self.assertTrue(self.avisos("12 palavras"))


class Fechada(destrava.Caso):
    def test_caso_1694_sai_da_tela_mesmo_se_o_resto_da_rodada_quebra(self):
        api = destrava.Fabrica()
        api.comentar(f"{PARADA}\n{CLARO}")
        self.t.varrer(api)
        api.estado = "closed"
        self.t.varrer(api)
        self.assertEqual([], self.faltam())

        api.estado = "open"
        self.t.varrer(api)
        outra = dict(number=8, state="open", labels=[{"name": destrava.estado.PESSOA}])
        with (
            mock.patch.object(destrava.paradas_do_dono, "paradas", return_value=[outra]),
            mock.patch.object(self.t, "examinar", return_value="sem pergunta"),
            mock.patch.object(self.t, "avisar", side_effect=OSError("chief fora")),
            self.assertRaises(OSError),
        ):
            self.t.varrer(api)
        self.assertEqual([], self.faltam())


class TituloClaro(unittest.TestCase):
    def test_so_a_primeira_frase_curta_e_sem_termo_tecnico(self):
        self.assertEqual("Avisar ou calar?", pergunta_do_dono.titulo_claro("Avisar ou calar?"))
        self.assertEqual("O robô avisa", pergunta_do_dono.titulo_claro("o robô avisa; o resto fica"))
        self.assertTrue(pergunta_do_dono.titulo_claro("um " * 12))
        for ruim in (
            "",
            "um " * 13,
            "Publicar a mudança de fluxo",
            "Mudar o workflow",
            "Fechar a 1682",
            "Mexer em scripts/crew",
            "Trocar o crew.py",
            "Mexer no `gancho`",
            "Pedir needs-a-human",
            "Abrir outra PR",
        ):
            with self.subTest(ruim):
                self.assertIsNone(pergunta_do_dono.titulo_claro(ruim))


class EntregaGuardada(fluxo.Base):
    def test_o_cartao_de_quem_mudou_o_fluxo_vai_no_pedido(self):
        casos = (
            ("agent-implement.yml", False, "pr-body.md"),
            ("agent-implement-pr.yml", True, "pr-reply.md"),
            ("agent-review.yml", True, "review-verdict.md"),
        )
        for _, _, texto in casos:
            cartao = CLARO.replace("reverter a mudança", f"voltar {texto}")
            (self.pacote / texto).write_text(f"## Spec: PASS\n\nfeito\n\n{cartao}", encoding="utf-8")
        for arquivo, da_pr, texto in casos:
            with self.subTest(arquivo):
                api = self.esperando(fluxo=arquivo, da_pr=da_pr)
                corpo = api.comentarios[0]["body"]
                cartao = pergunta_do_dono.cartao_para_decidir(corpo)
                self.assertEqual(f"voltar {texto}", cartao["Desfazer"])
                self.assertEqual("a Fábrica para", cartao["Blast Radius"])

    def test_entrega_sem_cartao_segue_pedindo_o_sim(self):
        corpo = self.esperando().comentarios[0]["body"]
        self.assertNotIn("## Para decidir", corpo)
        self.assertIn("+on: push", corpo)


if __name__ == "__main__":
    unittest.main()
