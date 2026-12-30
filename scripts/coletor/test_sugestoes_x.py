import json
import unittest
from unittest import mock

from scripts import agy_contas
from scripts.coletor import rascunhos_x, sugestoes_x_checks, test_leitor_vps
from scripts.video.escrita import neon

FONTE = "https://x.com/fromvinicius/status/90"


def sugestao(tipo, texto="My fixture kept the original count", **mudancas):
    return {"n": 0, "tipo": tipo, "fonte": FONTE, "motivo": "Medi a contagem no meu teste", "texto": texto} | mudancas


def resposta(*itens):
    return json.dumps({"sugestoes": itens})


def parecer(chave, **mudancas):
    return {"chave": chave, "texto": True, "voz": True, "contribuicao": True} | mudancas


class SoNeon(test_leitor_vps.Base):
    def setUp(self):
        super().setUp()
        self.agora = test_leitor_vps.AGORA
        self.coleta = self.persona / "robo-coleta"
        self.coleta.mkdir(exist_ok=True)
        bruto = self.persona / "bruto"
        bruto.mkdir()
        novo = dict(
            id="x-robo:marcados:1",
            secao="marcados",
            fonte="x-robo",
            autor="perfil_teste",
            texto="cache medido",
            data=self.agora.isoformat(),
            visto_em=self.agora.isoformat(),
            link="https://x.com/perfil_teste/status/1",
        )
        self.meus = self.coleta / "meus-posts.jsonl"
        anterior = dict(id="90", fonte="x-meu", link=FONTE, data=self.agora.isoformat(), texto="Prova do cache")
        (bruto / "x-robo.jsonl").write_text(json.dumps(novo) + "\n", encoding="utf-8")
        self.meus.write_text(json.dumps(anterior) + "\n", encoding="utf-8")

    def test_persiste_so_texto_com_tres_checks_positivos_e_fonte_propria(self):
        escritor = resposta(sugestao("reply"), sugestao("quote"), sugestao("ideia", "Qual foi a contagem?"))
        revisor = json.dumps({"pareceres": [parecer(0), parecer(1, voz=False), parecer(2, contribuicao=False)]})
        with (
            mock.patch.object(agy_contas, "espera", return_value=None),
            mock.patch.object(neon, "perguntar", side_effect=[escritor, revisor]) as chamado,
        ):
            self.assertEqual(rascunhos_x.rascunhar(self.persona, self.agora), 1)
        self.assertEqual(
            [(c.args[0], c.args[2]) for c in chamado.call_args_list],
            [(neon.MODELO, "escritor"), (neon.MODELO, "revisor")],
        )
        self.assertTrue(
            all(
                "São exemplos de foco, não uma ordem para sempre perguntar" in c.args[1] for c in chamado.call_args_list
            )
        )
        [cartao] = json.loads((self.coleta / "rascunhos/2026-12-27.json").read_text())["sininho"]
        self.assertEqual(cartao["reply"], "My fixture kept the original count")
        self.assertEqual(cartao["quote"], "")
        self.assertEqual(
            cartao["contribuicao"], {"tipo": "reply", "motivo": "Medi a contagem no meu teste", "fonte": FONTE}
        )
        self.assertEqual(cartao["modelo"], neon.MODELO)
        self.assertFalse((self.coleta / "ideias-do-sininho.jsonl").exists())
        self.modelo.assert_not_called()

    def test_sem_cota_antes_do_escritor_nem_neon_nem_fallback(self):
        with (
            mock.patch.object(agy_contas, "espera", return_value=12345),
            mock.patch.object(neon, "perguntar") as chamado,
        ):
            with self.assertRaises(neon.SemCotaAgora):
                rascunhos_x.rascunhar(self.persona, self.agora)
        chamado.assert_not_called()
        self.modelo.assert_not_called()
        self.assertFalse((self.coleta / "rascunhos").exists())

    def test_cota_acaba_entre_escritor_e_revisor_nao_guarda_nada(self):
        with (
            mock.patch.object(agy_contas, "espera", side_effect=[None, 12345]),
            mock.patch.object(neon, "perguntar", return_value=resposta(sugestao("ideia"))) as chamado,
        ):
            with self.assertRaises(neon.SemCotaAgora):
                rascunhos_x.rascunhar(self.persona, self.agora)
        chamado.assert_called_once()
        self.modelo.assert_not_called()
        self.assertFalse((self.coleta / "rascunhos").exists())
        self.assertFalse((self.coleta / "ideias-do-sininho.jsonl").exists())


class RegrasDeTexto(unittest.TestCase):
    def test_rejeita_fonte_inventada_e_texto_que_nao_passou_no_codigo(self):
        r = resposta(
            sugestao("reply", fonte=FONTE + "1"), sugestao("quote", texto="Um texto com @perfil"), sugestao("ideia")
        )
        self.assertEqual(sugestoes_x_checks.candidatos(r, 1, {FONTE: "Uma medição"}), [sugestao("ideia")])

    def test_duas_perguntas_nao_barram_o_texto_por_si_so(self):
        ficha = sugestao("reply", "Same fixture? Or did you change the input?")
        self.assertEqual(sugestoes_x_checks.candidatos(resposta(ficha), 1, {FONTE: "Uma medição"}), [ficha])

    def test_nao_aceita_parecer_duplicado_ausente_ou_com_booleano_implicito(self):
        propostas = [sugestao("reply"), sugestao("quote"), sugestao("ideia"), sugestao("reply", n=1)]
        r = json.dumps({"pareceres": [parecer(0), parecer(0, texto=False), parecer(1, contribuicao=1), parecer(3)]})
        self.assertEqual(sugestoes_x_checks.passaram(r, propostas), propostas[-1:])
