import unittest
from unittest import mock

from scripts.fabrica import atualiza_falha, espera_fluxo, paradas, passo, travas
from scripts.freios import sim_no_pedido

HEAD = "a" * 40
PARECER = (
    f"Registro de revisão independente\n\nVeredito: CLEAN\nHead: {HEAD}\nExige pessoa: sim\n\n"
    "## Para o dono decidir\n\n**dinheiro:** Gastar com o plano novo?\n\nRecomendo: não.\n"
)


def comentado(aviso):
    cliente = mock.Mock()
    cliente.todas.return_value = []
    paradas.comentar(paradas.Alvo(cliente, 12, HEAD, mock.Mock()), aviso)
    return cliente.pedir.call_args.args[2]["body"]


def dados(**campos):
    return {"head": HEAD, "arquivos": ["AGENTS.md"], "registros": [], "corpo": "- **Muda:** a trava.\n", **campos}


class LinhaDaDecisao(unittest.TestCase):
    def test_chamada_ao_dono_traz_a_decisao_em_uma_linha(self):
        aviso = paradas.Aviso("espera decisão", "dono", "Decida se segue.", paradas.PESSOA)
        self.assertIn("\n- Decisão nova: Decida se segue.", comentado(aviso))
        self.assertNotIn("Decisão nova", comentado(aviso._replace(etiqueta=paradas.BLOQUEIO, quem="chief")))

    def test_a_pergunta_do_revisor_vira_a_decisao(self):
        self.assertEqual("Gastar com o plano novo?", paradas.pergunta_do_revisor(dados(registros=[PARECER])))
        self.assertIsNone(paradas.pergunta_do_revisor(dados(registros=[PARECER.replace(HEAD, "b" * 40)])))

    def test_so_a_espera_pelo_dono_com_decisao_ganha_a_linha(self):
        base = paradas.Aviso("m", "dono", "Faça.", paradas.PESSOA)
        for quem in ("chief", "Fábrica"):
            with self.subTest(quem):
                self.assertEqual("", paradas.linha_da_decisao(base._replace(quem=quem)))
        for etiqueta in (paradas.BLOQUEIO, "z"):
            with self.subTest(etiqueta):
                self.assertEqual("", paradas.linha_da_decisao(base._replace(etiqueta=etiqueta)))

    def test_o_parecer_sem_pergunta_deixa_a_mudanca_como_decisao(self):
        self.assertEqual("Gastar com o plano novo?", travas.decisao_do_parecer(dados(registros=[PARECER])))
        self.assertIn("a trava", travas.decisao_do_parecer(dados()))

    def test_pergunta_de_produto_leva_a_do_revisor(self):
        with mock.patch.object(paradas.laco, "pergunta", return_value="Responda."):
            aviso = paradas.diagnostico(None, {}, dados(registros=[PARECER]))
            self.assertEqual("Gastar com o plano novo?", aviso.decisao)
            for registros, esperada in (([PARECER], "Gastar com o plano novo?"), ([], "Responda.")):
                with (
                    self.subTest(esperada),
                    mock.patch.object(passo, "desarmar"),
                    mock.patch.object(paradas, "parar") as parar,
                ):
                    passo.aplicar(None, {"number": 12}, dados(registros=registros, etiquetas=set()), "labeled")
                    self.assertEqual(esperada, parar.call_args.args[1])

    def test_sim_pedido_no_lugar_do_veto_nao_pede_segunda_revisao(self):
        veto = paradas.Aviso(travas.FALTA_O_SIM, "chief", "x")
        with (
            mock.patch.object(travas.rigor, "trava", return_value=("o registro diz Exige pessoa: sim", False)),
            mock.patch.object(travas, "so_falta_adiar_a_prova", return_value=False),
        ):
            aviso, segunda = travas.travar(None, {}, dados(), veto)
        self.assertFalse(segunda)
        self.assertEqual(paradas.PESSOA, aviso.etiqueta)

    def conferir(self, motivo):
        with (
            mock.patch.object(travas.rigor, "falta_independente", return_value=False),
            mock.patch.object(sim_no_pedido, "motivo_da_chamada", return_value=motivo),
        ):
            return travas.conferir(None, {"number": 12}, dados(autor="x"))

    def test_trava_pede_o_sim_dizendo_o_que_se_decide(self):
        aviso = self.conferir("muda quem pode aprovar")
        self.assertEqual(paradas.PESSOA, aviso.etiqueta)
        self.assertIn("muda quem pode aprovar", comentado(aviso).split("Decisão nova: ")[1].split("\n")[0])

    def test_volta_que_falta_nao_chama_o_dono(self):
        aviso = self.conferir(sim_no_pedido.SEM_VOLTA)
        self.assertEqual((paradas.BLOQUEIO, "chief"), (aviso.etiqueta, aviso.quem))
        self.assertIn("- O que libera: a linha Desfazer no corpo", comentado(aviso))
        self.assertEqual("mesclar", self.conferir(None))

    def test_pergunta_da_atualizacao_e_do_fluxo_protegido(self):
        texto = f"{atualiza_falha.PERGUNTA}\n\nQual das duas regras vale?\n"
        with mock.patch.object(atualiza_falha.atualiza_aviso, "comeco_do_arquivo", return_value=texto):
            self.assertEqual("Qual das duas regras vale?", atualiza_falha.pergunta_escrita())
        pendencia = espera_fluxo.Pendencia(12, HEAD, HEAD, "5", {})
        corpo = espera_fluxo.pergunta("dono/repo", pendencia, ([".github/workflows/x.yml"], "+x\n"), "")
        self.assertIn("\n- Decisão nova: publicar a mudança", corpo)


if __name__ == "__main__":
    unittest.main()
