import json
import subprocess
import unittest
from datetime import timedelta
from unittest import mock

from scripts.posts_x import recados, revisar, robo_pc, toque
from scripts.posts_x import test_recados as base

QUEM = {"quem-posta", "quem-cuida"}
COM_CHEFE = QUEM | {"chief"}


class Montagem(unittest.TestCase):
    mandar_base, para, tocar, anotar = base.Recados.mandar, base.Recados.para, base.Recados.tocar, base.Recados.anotar

    def setUp(self):
        base.Recados.setUp(self)
        self.urgentes = []
        self.ligado = True
        for alvo, nome, falso in (
            (toque, "relogio_ligado", lambda: self.ligado),
            (robo_pc, "_agora", lambda: self.agora),
        ):
            troca = mock.patch.object(alvo, nome, falso)
            troca.start()
            self.addCleanup(troca.stop)
        (self.pasta / "LIGADO-api").touch()

    minuto = base.Recados.minuto

    def mandar(self, nome, mensagem, urgente=False):
        aceita = self.mandar_base(nome, mensagem)
        if aceita:
            self.urgentes.append(urgente)
        return aceita

    def hora(self, minutos):
        return (self.agora + timedelta(minutes=minutos)).isoformat(timespec="seconds")

    def fila(self, *posts, **mais):
        (self.pasta / "fila.json").write_text(json.dumps({"posts": list(posts), "registro": []} | mais))

    def post(self, estado, minutos=-60, nome="a", **mais):
        return {
            "id": f"f-{nome}",
            "revisao": nome,
            "estado": estado,
            "quando": self.hora(minutos),
            "partes": [{}, {}],
            "enviados": [],
            "toque": "api",
        } | mais

    def robo(self, fase, minutos=-60, **mais):
        ficha = {
            "fase": fase,
            "quando": self.hora(minutos),
            "motivo": "exemplo",
            "batida": self.hora(0),
            "selo": "s",
        } | mais
        (self.pasta / "robo-pc.json").write_text(json.dumps({"a": ficha}))

    def revisado(self, estado):
        dados = revisar.ler(self.pasta)
        dados["posts"][0]["estado"] = estado
        revisar.gravar(self.pasta, dados)

    def quem(self):
        return sorted(nome for nome, _ in self.ditos)

    def avisa(self, destinos, trecho, voltas=3):
        for _ in range(voltas):
            self.minuto()
        self.assertEqual(self.quem(), sorted(destinos))
        self.assertTrue(all(trecho in mensagem for _, mensagem in self.ditos), self.ditos)
        self.assertTrue(all(self.urgentes))

    def cala(self):
        self.minuto()
        self.assertEqual(self.ditos, [])


class ToqueResolvido(Montagem):
    def test_cada_toque_resolvido_por_codigo_nao_manda_nada(self):
        avisos = {"agora": "x-posts: o dono mandou POSTAR AGORA a pela API. Saiu."}
        for acao in ("agendar", "tirar", "agora", "mao", "postei", "caminho", "aprovar", "recusar", "recuperar"):
            with self.subTest(acao):
                self.tocar(acao, **({"aviso": avisos[acao]} if acao in avisos else {}))
                self.cala()
                entregues = json.loads((self.estado / "recibos.json").read_text())["entregues"]
                self.assertEqual(
                    {r["para"] for chave, r in entregues.items() if chave.startswith(f"toque|{acao}|")}, {"código"}
                )

    def test_agora_que_saiu_por_cada_caminho_nao_manda_nada(self):
        for fim in ("a pelo ROBÔ da VPS", "a (publicado)", "a pelo robô. Saiu."):
            self.tocar("agora", aviso=f"x-posts: o dono mandou POSTAR AGORA {fim}")
            self.cala()

    def test_agora_que_nao_saiu_avisa_com_urgencia(self):
        frases = (
            "pela API. Não saiu: exemplo (0 de 1 no ar).",
            "pela API. Marcado para as 10:00.",
            "pela API. NÃO SAIU: há um intervalo",
            "(aprovado)",
        )
        for n, frase in enumerate(frases):
            with self.subTest(frase):
                self.ditos.clear()
                self.tocar("agora", aviso=f"x-posts: o dono mandou POSTAR AGORA a {frase}", post=str(n))
                self.avisa(["quem-posta"], frase)

    def test_aprovar_que_tirou_da_agenda_avisa(self):
        frase = "o dono APROVOU a versão 2 de a (nada publicado, SAIU DA AGENDA: marcar de novo)"
        self.tocar("aprovar", aviso=f"x-posts: {frase}")
        self.minuto()
        self.assertEqual((self.quem(), self.urgentes), (["quem-posta"], [False]))
        self.assertIn(frase, self.ditos[0][1])

    def test_frase_de_duvida_avisa_mesmo_em_toque_calado(self):
        self.tocar("agendar", aviso="x-posts: o dono AGENDOU a, há um post em dúvida")
        self.minuto()
        self.assertEqual(self.quem(), ["chief", "quem-cuida", "quem-posta"])
        self.assertTrue(all(self.urgentes))

    def test_o_que_segue_acordando_vai_sem_urgencia(self):
        for acao in ("editar", "salvar", "novos", "coisa-nova", "comentar-outro"):
            with self.subTest(acao):
                self.ditos.clear()
                self.urgentes.clear()
                self.tocar(acao)
                self.minuto()
                self.assertEqual((len(self.ditos), self.urgentes), (1, [False]))

    def test_nota_acorda_o_escritor_sem_urgencia(self):
        self.anotar("mais curto", "u1")
        self.minuto()
        self.assertEqual((self.quem(), self.urgentes), (["quem-escreve"], [False]))


class PeloEstado(Montagem):
    def test_marcado_que_passou_da_hora_avisa_depois_de_duas_voltas(self):
        self.fila(self.post("aprovado", -9))
        self.minuto()
        self.assertNotIn("não saiu", " ".join(m for _, m in self.ditos))
        self.ditos.clear()
        self.avisa(QUEM, "não saiu")

    def test_duvida_vai_tambem_ao_chefe(self):
        self.fila(self.post("duvida"))
        self.avisa(COM_CHEFE, "NÃO SEI")

    def test_parado_avisa(self):
        self.fila(self.post("parado", aviso="exemplo"))
        self.avisa(QUEM, "parado sem sair")

    def test_pela_metade_vai_tambem_ao_chefe_mesmo_com_a_revisao_postada(self):
        self.revisado("postado")
        for estado in ("parado", "rascunho"):
            with self.subTest(estado):
                self.ditos.clear()
                self.fila(self.post(estado, enviados=["1"], nome=estado))
                self.avisa(COM_CHEFE, "pela metade")

    def test_preso_em_enviando_so_depois_de_dez_minutos(self):
        self.fila(self.post("enviando"), registro=[{"post": "f-a", "quando": self.hora(0)}])
        self.minuto(8)
        self.assertEqual(self.ditos, [])
        self.avisa(QUEM, "preso em enviando")

    def test_voltou_a_rascunho_sem_sair(self):
        self.fila(self.post("rascunho", aviso="passou 2 h do horário sem sair"))
        self.avisa(QUEM, "voltou a rascunho")

    def test_fases_ruins_do_robo(self):
        self.robo("duvida")
        self.avisa(COM_CHEFE, "NÃO SEI se o robô postou")
        self.ditos.clear()
        self.robo("nao_saiu")
        self.avisa(QUEM, "o robô não postou")

    def test_robo_marcado_vencido_vira_nao_saiu(self):
        self.robo("marcado", -30)
        self.avisa(QUEM, "o robô não postou: o servidor não disparou")

    def test_encerrado_antigo_nao_avisa(self):
        self.revisado("recusado")
        self.fila(self.post("parado", aviso="exemplo"), self.post("parado", nome="b"), a_mao={"b": {"postei": "x"}})
        self.robo("nao_saiu")
        self.cala()

    def test_revisao_postada_sem_parte_na_fila_nao_avisa(self):
        self.revisado("postado")
        self.fila(self.post("parado", aviso="exemplo"))
        self.cala()

    def test_o_que_ja_saiu_ou_so_e_rascunho_nao_avisa(self):
        self.fila(
            self.post("publicado", enviados=["1", "2"]),
            self.post("rascunho", nome="b"),
            self.post("recusado", nome="c", enviados=["1"]),
        )
        self.robo("saiu")
        self.cala()

    def test_tentativa_velha_do_mesmo_post_nao_conta(self):
        self.fila(self.post("parado", id="velho"), self.post("publicado", id="novo"))
        self.cala()

    def test_estado_antigo_sem_a_chave_nova(self):
        antigo = json.loads((self.estado / "recibos.json").read_text())
        antigo.pop("problemas", None)
        (self.estado / "recibos.json").write_text(json.dumps(antigo))
        self.fila(self.post("duvida"))
        self.avisa(COM_CHEFE, "NÃO SEI")

    def test_problema_que_some_e_volta_avisa_de_novo(self):
        parado = self.post("parado")
        for estado, total in (("parado", 2), ("publicado", 2), ("parado", 4)):
            self.fila(parado | {"estado": estado})
            self.minuto()
            self.assertEqual(len(self.ditos), total)

    def test_fila_ilegivel_avisa_o_chefe_com_urgencia(self):
        (self.pasta / "fila.json").write_text("{")
        for _ in range(2):
            with self.assertRaises(ValueError):
                recados.rodar(self.pasta, self.estado, (lambda _: True, self.mandar))
        self.assertEqual((self.quem(), self.urgentes), (["chief"], [True]))


class HoraEmRisco(Montagem):
    def em_risco(self, frase, minutos=20, **mais):
        self.fila(self.post("aprovado", minutos, **mais))
        self.avisa(QUEM, frase)

    def test_tudo_parado(self):
        (self.pasta / "PARAR").touch()
        self.em_risco("tudo parado")

    def test_caminho_parado(self):
        (self.pasta / "PARADO-api").touch()
        self.em_risco("caminho api está parado")

    def test_caminho_desligado(self):
        (self.pasta / "LIGADO-api").unlink()
        self.em_risco("envio por api está desligado", toque=None)

    def test_outra_rede_usa_a_propria_chave(self):
        self.em_risco("envio por youtube está desligado", rede="youtube", toque=None)

    def test_publicador_desligado(self):
        self.ligado = False
        self.em_risco("publicador está desligado")

    def test_outra_duvida_trava_a_fila(self):
        self.fila(self.post("aprovado", 20), self.post("duvida", nome="b"))
        self.minuto()
        self.assertEqual(sum("travando" in m for m in self.para("quem-posta")), 1)

    def test_longe_ou_caminho_solto_nao_avisa(self):
        self.fila(self.post("aprovado", 20))
        self.cala()
        (self.pasta / "PARAR").touch()
        self.fila(self.post("aprovado", 45))
        self.cala()

    def test_robo_parado_ou_nao_pronto(self):
        for n, arquivo in enumerate(("PARAR", "PARADO-vps", "PARADO-site")):
            with self.subTest(arquivo):
                self.ditos.clear()
                (self.pasta / arquivo).touch()
                self.robo("marcado", 20 + n)
                self.avisa(QUEM, arquivo)
                (self.pasta / arquivo).unlink()
        self.ditos.clear()
        self.robo("marcado", 25, falta="o Chrome está desligado")
        self.avisa(QUEM, "Chrome")

    def test_robo_com_outra_duvida(self):
        self.fila(self.post("duvida", nome="b"))
        self.robo("marcado", 20)
        self.minuto()
        self.assertEqual(sum("travando" in m for m in self.para("quem-posta")), 1)

    def travados(self):
        self.ditos.clear()
        self.minuto()
        return sorted(
            {m.split(": ")[1].removeprefix("PROBLEMA em ") for m in self.para("quem-posta") if "travando" in m}
        )

    def test_cada_fila_so_olha_a_propria_duvida(self):
        (self.pasta / "LIGADO-youtube").touch()
        youtube = {"rede": "youtube", "toque": "youtube"}
        self.robo("duvida", motivo="exemplo")
        self.fila(self.post("aprovado", 10, nome="api"))
        self.assertEqual(self.travados(), [])
        (self.pasta / "robo-pc.json").unlink()
        self.fila(self.post("duvida", nome="x"), self.post("aprovado", 11, nome="video", **youtube))
        self.assertEqual(self.travados(), [])
        self.fila(self.post("duvida", nome="yt", **youtube), self.post("aprovado", 12, nome="api2"))
        self.assertEqual(self.travados(), [])
        self.fila(self.post("duvida", nome="yt", **youtube), self.post("aprovado", 13, nome="video2", **youtube))
        self.assertEqual(self.travados(), ["video2"])
        self.fila(self.post("duvida", nome="x"), self.post("aprovado", 14, nome="api3"))
        self.assertEqual(self.travados(), ["api3"])

    def test_robo_que_passou_da_hora(self):
        self.robo("esperando", -15, chamada=None)
        with mock.patch.object(robo_pc, "_vivo", lambda _: True):
            self.avisa(QUEM, "não saiu")


class Entrega(Montagem):
    def test_na_terceira_falha_vai_ao_chefe_uma_vez(self):
        self.surdos = {"quem-cuida"}
        self.fila(self.post("parado"))
        self.minuto()
        self.minuto()
        self.assertEqual(self.para("chief"), [])
        for _ in range(3):
            self.minuto()
        [recado] = self.para("chief")
        self.assertIn("quem-cuida não recebe", recado)
        self.surdos = set()
        self.minuto()
        self.assertEqual(self.para("quem-cuida"), [])

    def test_falha_e_tentada_de_novo_na_volta_seguinte(self):
        self.aceita = False
        self.fila(self.post("parado"))
        self.minuto()
        self.aceita = True
        self.avisa(QUEM, "parado")

    def mandar_de_verdade(self, ajuda, resposta, urgente):
        feitos = []

        def rodar(comando, **_):
            feitos.append(comando[2:])
            saida = ajuda if comando[-1] == "--help" else json.dumps(resposta)
            return subprocess.CompletedProcess(comando, 0, saida, "")

        with mock.patch.object(recados.subprocess, "run", rodar):
            return recados.mandar("x", "y", urgente), feitos[-1]

    def test_urgente_so_leva_a_opcao_se_o_tell_oferece(self):
        self.assertEqual(
            self.mandar_de_verdade("usage: --urgente", {"ok": True}, True), (True, ["tell", "x", "y", "--urgente"])
        )
        self.assertEqual(self.mandar_de_verdade("usage: --revisa", {"ok": True}, True), (True, ["tell", "x", "y"]))
        self.assertEqual(self.mandar_de_verdade("usage: --urgente", {"ok": True}, False), (True, ["tell", "x", "y"]))

    def test_guardado_conta_como_entregue(self):
        self.assertTrue(self.mandar_de_verdade("", {"guardado": True}, False)[0])
        self.assertFalse(self.mandar_de_verdade("", {}, False)[0])


if __name__ == "__main__":
    unittest.main()
