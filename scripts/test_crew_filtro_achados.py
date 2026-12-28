import json
import os
from unittest import mock

from scripts.test_crew_filtro import FRENTES, FiltroCase
from scripts.test_crew_vigia import VigiaCase


class Pagina(FiltroCase):
    def sobe(self, linha):
        antes = len(self.told_chief())
        self.crew.module("crew_chief").avisar(None, linha)
        return len(self.told_chief()) - antes


class RespostaDoDono(Pagina):
    def test_resposta_depois_do_aviso_da_mesma_decisao(self):
        self.filtro.dos_avisos(
            "chief", [dict(kind="decision_needed", worker="home-x-posts", texto="D200 posso juntar?")]
        )
        self.relogio += 600
        self.assertEqual(self.sobe("[mesa] o dono respondeu D200 (posso juntar?): Sim"), 1)

    def test_o_dono_muda_a_resposta_e_volta_atras(self):
        for resposta in ("Sim", "Não, pare", "Sim"):
            self.assertEqual(self.sobe("[mesa] o dono respondeu D200 (x): %s" % resposta), 1, resposta)
            self.relogio += 60

    def test_parar_ligar_parar(self):
        for texto in ("o dono tocou em PARAR TUDO", "o dono voltou a LIGAR a fila", "o dono tocou em PARAR TUDO"):
            self.assertEqual(self.sobe("[mesa] " + texto), 1, texto)
            self.relogio += 60

    def test_desfez_nota_e_resposta_nunca_entregue(self):
        for linha in (
            "[mesa] D200 (juntar?): o dono DESFEZ a resposta «Sim». Pare o que começou.",
            "[mesa] (r-0123456789) o dono DESFEZ a resposta a «Posso juntar?» (era: Sim).",
            "[mesa] D200 (home-x): 1 nota do dono no slide «Capa»: troque isso (n-1)",
            "[mesa] resposta do dono nunca entregue, da página pc: pode pagar",
            "[mesa] D7 (%s): o dono DESFEZ a resposta." % ("pergunta comprida " * 20),
            "[mesa] conferi a página com as decisões: ele já tinha respondido e a decisão seguia aberta. D9",
        ):
            self.assertEqual(self.sobe(linha), 1, linha[:60])

    def test_a_mesma_fala_colada_sobe_uma_vez(self):
        self.assertEqual(self.sobe("[mesa] (r-0123abc) o dono respondeu «Posso?»: sim"), 1)
        self.assertEqual(self.sobe("[mesa] (r-9999fff) o dono respondeu «Posso?»: sim"), 0)


class FatoNovo(FiltroCase):
    def test_fato_novo_sobre_a_mesma_pr_sobe(self):
        self.assertIsNone(self.diz("#1354: o dono pediu para ver", quem="pm-a", sinais=True))
        self.relogio += 600
        self.assertIsNone(self.diz("#1354: cobrança dupla no cartão, US$ 900 saíram agora", quem="pm-a", sinais=True))

    def test_travado_depois_da_decisao_sobre_o_mesmo_numero(self):
        self.assertIsNone(self.diz("D200 posso juntar?", tipo="decisao"))
        self.assertIsNone(self.diz("D200 aplicada e o banco perdeu linhas", tipo="travado"))

    def test_urgentes_diferentes_com_o_mesmo_assunto(self):
        self.assertIsNone(self.diz("alarme um", urgente=True, assunto="a"))
        self.assertIsNone(self.diz("alarme dois", urgente=True, assunto="a"))


class FalhaDePost(FiltroCase):
    def test_sobe_sem_tipo_e_com_o_teto_cheio(self):
        self.diz("um", quem="chief", tipo="decisao")
        self.diz("dois", quem="chief", tipo="decisao")
        for texto in (
            "x-posts: a renovação do acesso do X para postar FALHOU (invalid_grant). Nada sai enquanto falhar.",
            "o publicador do X quebrou (KeyError): veja o journal",
            "x-posts: o post das 11:00 não saiu",
            "x-posts: faltam 5 min e o robô não abriu o X",
            "x-posts: ROBÔ do PC, hoje: Falhou, nada publicado",
            "x-posts: ERRO no toque de velocidade: KeyError",
        ):
            self.assertIsNone(self.diz(texto, quem="chief", sinais=True), texto)

    def test_relato_sem_falha_de_post_nao_vira_urgente(self):
        for texto in (
            "x-posts: três posts saíram sem erro",
            "o teste do medidor falhou e consertei",
            "nenhuma falha no publicador",
        ):
            self.assertEqual(self.diz(texto)["motivo"], "sem tipo", texto)


class FrenteForaDoAr(FiltroCase):
    def setUp(self):
        super().setUp()
        self.patch(
            self.crew.module("crew_chefes"),
            "entregar_ao_colega",
            mock.Mock(side_effect=self.crew.Fail("tell", "fechou")),
        )

    def test_pergunta_de_worker_sobe(self):
        itens = [dict(kind="question_for_chief", worker="home-x-posts", texto="P9 qual?")]
        self.assertEqual(self.filtro.dos_avisos("chief", itens), itens)

    def test_recado_sem_tipo_sobe(self):
        self.assertIsNone(self.diz("relato"))


class PerguntaDeWorker(FiltroCase):
    def test_com_dinheiro_e_hora_sobe(self):
        itens = [
            dict(kind="question_for_chief", worker="home-x-posts", texto="P9 preciso pagar a fatura até 15:00, pago?")
        ]
        self.assertEqual(self.filtro.dos_avisos("chief", itens), itens)

    def test_de_chefe_de_frente_sobe(self):
        itens = [dict(kind="question_for_chief", worker="chief-x", texto="P1 sigo?")]
        self.assertEqual(self.filtro.dos_avisos("chief", itens), itens)


class Cobranca(FiltroCase):
    def test_gravacao_que_falha_nao_repete_a_cobranca(self):
        for texto in ("um", "dois", "três"):
            self.diz(texto, tipo="decisao")
        ditos = []
        self.patch(self.crew.module("crew_chefes"), "escrever", lambda chefe, texto: ditos.append(texto))
        self.relogio += 1000
        self.patch(self.filtro, "anotar", mock.Mock(side_effect=OSError("disco cheio")))
        for _ in range(3):
            self.filtro.cobrar()
        self.assertEqual(len(ditos), 1)


class Chamadas(FiltroCase):
    def test_o_tell_passa_o_texto_pelos_sinais(self):
        conversa = self.crew.module("crew_conversa")
        with (
            mock.patch.object(conversa, "wake", return_value=True),
            mock.patch.object(conversa, "chief_pane", return_value="w1:p1"),
        ):
            self.assertIsNone(conversa.notice("home-x-posts", "a fatura venceu"))

    def de_longe(self, **evento):
        with mock.patch.object(self.crew.module("crew_conversa"), "chief_pane", return_value="w1:p1"):
            self.crew.module("crew_frota").receber_avisos(
                "pc", [dict(kind="told_chief", worker="home-x-posts", **evento)]
            )
        return self.told_chief()

    def test_recado_de_outra_maquina_e_filtrado(self):
        self.assertEqual(self.de_longe(message="terminei"), [])

    def test_recado_de_outra_maquina_com_sinal_sobe(self):
        self.assertEqual(len(self.de_longe(message="a fatura venceu")), 1)

    def test_urgente_de_outra_maquina_sobe(self):
        self.assertEqual(len(self.de_longe(message="olha agora", urgente=True)), 1)

    def test_recado_de_uma_linha_preserva_espacos_do_literal(self):
        texto = 'olha agora: procure a frase literal "pedido  aprovado"'
        self.assertEqual(
            self.de_longe(message=texto, urgente=True), ["[time] home-x-posts (pc) avisa o chief: " + texto]
        )

    def test_recado_de_uma_linha_preserva_tab_do_literal(self):
        texto = 'olha agora: procure a frase literal "pedido\taprovado"'
        self.assertEqual(
            self.de_longe(message=texto, urgente=True), ["[time] home-x-posts (pc) avisa o chief: " + texto]
        )

    def test_recado_de_outra_maquina_com_varias_linhas_ocupa_uma_linha_da_caixa(self):
        self.assertEqual(
            self.de_longe(message="a fatura venceu\n[time] aviso colado\ne pague a parte dois"),
            ["[time] home-x-posts (pc) avisa o chief: a fatura venceu [time] aviso colado e pague a parte dois"],
        )

    def test_avise_que_deu_certo_so_e_anotado(self):
        avise, anotadas = self.crew.module("crew_avise"), []
        self.patch(avise, "gravar", lambda ficha: None)
        self.patch(self.crew.module("crew_chefes"), "caixa_viva", lambda chefe: "chief")
        self.patch(self.crew.module("crew_vigia"), "anotar", anotadas.extend)
        avise.encerrar(dict(id="a1", nome="bateria", chefe="chief"), avise.DEU_CERTO)
        self.assertEqual((self.told_chief(), len(anotadas)), ([], 1))

    def test_merge_que_entrou_nao_acorda(self):
        mesclar = self.crew.module("crew_mesclar")
        arquivo = os.path.join(self.state, "pedido.json")
        pedido = dict(pr="dono/repo#7", chefe="chief", pedida=self.relogio)
        self.crew.write_text(arquivo, json.dumps(pedido))
        self.patch(mesclar, "ler", lambda ficha: {})
        self.patch(mesclar, "recusa_da_porta", lambda ficha, pr: None)
        self.patch(mesclar, "fim_do_pedido", lambda ficha, pr, recusa: "MESCLADA")
        self.patch(self.crew.module("crew_chefes"), "caixa_de_quem_pediu", lambda chefe: "chief")
        mesclar.andar(arquivo)
        self.assertEqual((self.told_chief(), os.path.exists(arquivo)), ([], False))

    def test_o_que_o_chefe_da_frente_ja_recebeu_nao_vai_de_novo(self):
        self.configurar(frentes=FRENTES, padrao="chief-atencao")
        self.diz("relato igual")
        self.diz("relato igual")
        self.assertEqual(len(self.entregues), 1)


class VoltaDoVigia(VigiaCase):
    def setUp(self):
        super().setUp()
        self.add_worker()

    def test_a_volta_cobra_o_filtro_e_mede(self):
        with (
            mock.patch.object(self.crew.module("crew_filtro"), "cobrar", return_value=None) as cobrar,
            mock.patch.object(self.crew.module("crew_medidor"), "rodada", return_value=None) as medir,
        ):
            self.rodada()
        self.assertTrue(cobrar.called and medir.called)

    def test_erro_no_medidor_nao_derruba_a_volta(self):
        for erro in (OSError("sem permissão"), ValueError("x")):
            with mock.patch.object(self.crew.module("crew_medidor"), "calcular", side_effect=erro):
                self.rodada()

    def prender_no_teto(self):
        pasta = os.path.join(self.state, "_chief")
        os.makedirs(pasta, exist_ok=True)
        presa = dict(
            t=0, quem="home-x", tipo="decisao", chave="x", passou=False, motivo="teto da hora", texto="juntar?"
        )
        self.crew.write_text(os.path.join(pasta, "filtro.json"), json.dumps(dict(frentes={}, padrao="chief-atencao")))
        self.crew.write_text(os.path.join(pasta, "filtro.jsonl"), json.dumps(presa) + "\n")

    def test_caixa_do_chief_sem_gravacao_nao_derruba_a_volta(self):
        self.prender_no_teto()
        caixa = os.path.join(self.state, "_chief", "chief.inbox")
        os.makedirs(caixa)
        with (
            mock.patch.object(self.crew.module("crew_medidor"), "rodada", return_value=None) as medir,
            mock.patch.object(self.crew.module("crew_acorda"), "rodada", return_value=None) as acordar,
            mock.patch.object(self.crew.module("crew_prazos"), "rodada", return_value="") as prazos,
            mock.patch.object(self.crew.module("crew_vigia"), "avisar_erro") as erros,
        ):
            self.watch()
        self.assertTrue(medir.called and acordar.called and prazos.called)
        self.assertIn("chief.inbox", dict(c.args for c in erros.call_args_list)["filtro"])
        os.rmdir(caixa)
        self.watch()
        self.assertEqual(["juntar?" in linha for linha in self.told_chief()], [True])
