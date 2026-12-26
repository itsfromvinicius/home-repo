import json
import os
import types
import unittest

from scripts.test_crew import CrewCase
from scripts.test_crew_retomar import BRIDGE, Base, resposta

OPUS = "claude-bridge/claude-opus-5-6"
PALAVRAS = "pode usar high nesta tarefa"
ACIMA = (
    OPUS + ":high",
    OPUS + ":xhigh",
    OPUS + ":max",
    OPUS + ":hihg",
    "openai-codex/astra-15-5:high",
    "agy/gemini-4-neon-high",
)
PERMITIDOS = (OPUS + ":low", OPUS + ":medium", "agy/gemini-4-neon-medium", "fable", "opus")


class Spawn(CrewCase):
    def abrir(self, modelo, **campos):
        dados = dict(
            repo="Test",
            task="job",
            type=None,
            model=modelo,
            request="faça",
            request_file=None,
            done="feito",
            context=None,
            host="local",
            start_timeout=5,
            prompt_timeout=10,
            dry_run=True,
        )
        return self.crew.cmd_spawn(types.SimpleNamespace(**dict(dados, **campos)))

    def test_recusa_acima_de_medium_antes_de_criar_qualquer_coisa(self):
        for modelo in ACIMA:
            with self.subTest(modelo), self.assertRaises(self.crew.Fail) as recusa:
                self.abrir(modelo, dry_run=False)
            self.assertEqual(recusa.exception.step, "route")
            self.assertIn("--esforco-alto-do-dono", recusa.exception.error)
            self.assertFalse(os.path.exists(self.crew.meta_path("t-job")))

    def test_low_e_medium_abrem(self):
        for modelo in PERMITIDOS:
            with self.subTest(modelo):
                self.assertTrue(self.abrir(modelo)["ok"])

    def test_com_as_palavras_do_dono_abre_e_elas_ficam_na_ficha(self):
        feito = self.abrir(OPUS + ":high", esforco_alto_do_dono=PALAVRAS)
        self.assertEqual((feito["thinking"], feito["esforco_do_dono"]), ("high", PALAVRAS))

    def test_opcao_sem_as_palavras_e_recusada(self):
        for vazio in ("", "  ", "sim"):
            with self.subTest(vazio), self.assertRaises(self.crew.Fail) as recusa:
                self.abrir(OPUS + ":high", esforco_alto_do_dono=vazio)
            self.assertIn("palavras do dono", recusa.exception.error)

    def test_recusa_o_high_escrito_no_roteamento(self):
        alta, real = dict(model=OPUS, thinking="high"), self.crew.load
        roteamento = dict(default="implement", routes=dict(implement=alta), on_request=dict(forte=alta))
        self.crew.load = lambda nome: roteamento if nome == "model_routing.json" else real(nome)
        self.addCleanup(setattr, self.crew, "load", real)
        for modelo in (None, "forte"):
            with self.subTest(modelo), self.assertRaises(self.crew.Fail) as recusa:
                self.abrir(modelo)
            self.assertEqual(recusa.exception.step, "route")

    def test_nenhuma_rota_do_repositorio_passa_de_medium_e_o_chefe_abre_em_sonnet(self):
        with open(os.path.join(self.crew.ROOT, "model_routing.json"), encoding="utf-8") as f:
            roteamento = json.load(f)
        for nome, rota in dict(roteamento["routes"], **roteamento["on_request"]).items():
            with self.subTest(nome):
                self.assertIn(rota["thinking"], ("low", "medium"))
        self.assertEqual(self.crew.route_for("chefe", None), ("claude-bridge/claude-sonnet-5-6", "medium"))

    def test_cada_rota_abre_no_modelo_que_o_dono_escolheu(self):
        opus, sonnet = "claude-bridge/claude-opus-5-6", "claude-bridge/claude-sonnet-5-6"
        esperado = {
            (opus, "medium"): ("orchestrate", "plan", "review", "prototype", "wayfinder"),
            (sonnet, "medium"): (None, "chefe", "implement"),
            (sonnet, "low"): ("merge", "research", "secondmate", "mecanico"),
        }
        for rota, tipos in esperado.items():
            for tipo in tipos:
                with self.subTest(tipo):
                    self.assertEqual(self.crew.route_for(tipo, None), rota)

    def test_as_palavras_viajam_para_a_outra_maquina(self):
        frota = self.crew.module("crew_frota")
        pedido = types.SimpleNamespace(
            cmd="retomar", name="t-job", start_timeout=5, prompt_timeout=10, esforco_alto_do_dono=PALAVRAS
        )
        self.assertIn("--esforco-alto-do-dono=" + PALAVRAS, frota.argv_de(pedido))
        abrir = types.SimpleNamespace(
            cmd="spawn",
            repo="Test",
            task="job",
            type=None,
            model=OPUS + ":high",
            request="faça",
            request_file=None,
            done="feito",
            context=None,
            frente=None,
            start_timeout=5,
            prompt_timeout=10,
            dry_run=False,
            esforco_alto_do_dono=PALAVRAS,
        )
        self.assertIn("--esforco-alto-do-dono=" + PALAVRAS, frota.argv_de(abrir))


class Retomar(Base):
    def em_high(self, conversa="high", **campos):
        self.parado(type="implement", model=OPUS, thinking="high", **campos)
        provedor, _, nome = OPUS.partition("/")
        mensagem = dict(role="assistant", provider=provedor, model=nome, stopReason="stop", content=[])
        self.escrever(
            "t-job",
            [
                json.dumps(evento)
                for evento in (
                    dict(type="thinking_level_change", thinkingLevel=conversa),
                    dict(type="message", message=mensagem),
                )
            ],
        )

    def voltar(self, **campos):
        resultado = self.crew.module("crew_retomada").retomar(
            types.SimpleNamespace(name="t-job", start_timeout=5, prompt_timeout=10, **campos)
        )
        return resultado, self.herdr.launched[resultado["pane"]]

    def test_conversa_em_high_volta_na_mesma_conversa_em_medium(self):
        self.em_high()
        resultado, comando = self.voltar()
        self.assertIn("--session-id t-job ", comando)
        self.assertIn("--model %s:medium" % OPUS, comando)
        self.assertEqual(resultado["troca"], dict(antes=OPUS + ":high", agora=OPUS + ":medium"))
        self.assertEqual(self.crew.read_meta("t-job")["thinking"], "medium")
        self.assertNotIn("trocou_de", self.crew.read_meta("t-job"))

    def test_ficha_em_high_nao_reabre_high_quando_a_conversa_ja_esta_em_medium(self):
        self.em_high("medium", desfecho=BRIDGE)
        self.responder = lambda _: resposta("error", BRIDGE["message"])
        resultado, comando = self.voltar()
        self.assertEqual(resultado["copia"], "caiu no recomeço")
        self.assertIn("--model %s:medium" % OPUS, comando)
        self.assertNotIn("troca", resultado)
        self.assertEqual(self.crew.read_meta("t-job")["thinking"], "medium")

    def test_segunda_tentativa_ainda_avisa_o_worker_da_troca(self):
        self.em_high("medium", trocou_de=OPUS + ":high")
        resultado, _ = self.voltar()
        self.assertEqual(resultado["troca"], dict(antes=OPUS + ":high", agora=OPUS + ":medium"))
        self.assertIn("Modelo trocado de %s:high" % OPUS, self.mensagens[-1][1])
        self.assertNotIn("trocou_de", self.crew.read_meta("t-job"))

    def test_continua_em_high_quando_o_dono_pediu_ao_abrir(self):
        self.em_high(esforco_do_dono=PALAVRAS)
        resultado, comando = self.voltar()
        self.assertNotIn("troca", resultado)
        self.assertNotIn("--model", comando)

    def test_continua_em_high_quando_o_dono_pede_ao_retomar(self):
        self.em_high()
        resultado, _ = self.voltar(esforco_alto_do_dono=PALAVRAS)
        self.assertNotIn("troca", resultado)
        self.assertEqual(self.crew.read_meta("t-job")["esforco_do_dono"], PALAVRAS)

    def test_opcao_sem_as_palavras_nao_mexe_no_worker(self):
        self.em_high()
        with self.assertRaises(self.crew.Fail) as recusa:
            self.voltar(esforco_alto_do_dono="")
        self.assertEqual(recusa.exception.step, "route")
        self.assertTrue(self.herdr.panes["w4:p1"]["alive"])


if __name__ == "__main__":
    unittest.main()
