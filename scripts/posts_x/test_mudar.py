from datetime import timedelta
from unittest import mock

from scripts.posts_x import fila, item, marcar, mudar, pacote, pacote_exemplo, test_pacote
from scripts.posts_x.revisar import Recusa
from scripts.video.publicar import pacote as pacotes

AGORA, MINUTO = test_pacote.AGORA, test_pacote.MINUTO
DEPOIS = AGORA + 120 * MINUTO
NOVO = "Olá, ação 🎬\nsecond line"


class ComMudanca(test_pacote.ComPacote):
    def setUp(self):
        super().setUp()
        relogio = mock.patch.object(marcar, "agora_no_fuso", return_value=AGORA)
        relogio.start()
        self.addCleanup(relogio.stop)

    def pedido(self, rede, **novo):
        cartao = self.na_tela()[rede]
        antes = {"id": cartao["id"], "visto": cartao["visto"], "dia": cartao["data"], "hora": cartao["hora"]}
        return antes | {"titulo": cartao["titulo"], "texto": cartao["partes"][0]} | novo

    def mudar(self, rede, **novo):
        return mudar.mudar(self.pasta, [self.pedido(rede, **novo)], AGORA)

    def nao_muda(self, trecho, pedido):
        antes = fila.ler(self.pasta)
        with self.assertRaisesRegex(Recusa, trecho):
            mudar.mudar(self.pasta, [pedido], AGORA)
        self.assertEqual(fila.ler(self.pasta), antes)

    def aprovar(self, *redes):
        return pacote.aprovar(self.pasta, self.toque(*redes), AGORA)


class Regras(ComMudanca):
    def test_hora_nova_em_cada_rede_so_sai_depois_do_novo_sim_e_uma_vez(self):
        self.ligar(*item.REDES)
        self.por(*item.REDES, quando=AGORA + 90 * MINUTO)
        for rede in item.REDES:
            self.mudar(rede, dia=f"{DEPOIS:%Y-%m-%d}", hora=f"{DEPOIS:%H:%M}")
        self.assertEqual(set(self.estados().values()), {"rascunho"})
        self.rodar(121)
        self.assertEqual([self.no_ar(rede) for rede in item.REDES], [[]] * 5)
        self.aprovar(*item.REDES)
        for minutos in (100, 119):
            self.rodar(minutos)
        self.assertEqual([self.no_ar(rede) for rede in item.REDES], [[]] * 5)
        for minutos in (120, 125, 180):
            self.rodar(minutos)
        self.assertEqual([len(self.no_ar(rede)) for rede in item.REDES], [1] * 5)

    def test_texto_novo_muda_so_naquela_rede_e_sai_igual(self):
        self.ligar(*item.REDES)
        self.por(*item.REDES, quando=AGORA)
        velho = self.posts()["tiktok"]["partes"]
        for rede in ("facebook", "linkedin", "youtube"):
            self.mudar(rede, texto=NOVO.replace("\n", "\r\n"))
        self.assertEqual(self.posts()["tiktok"]["partes"], velho)
        self.assertEqual(self.estados()["tiktok"], "aprovado")
        self.aprovar("facebook", "linkedin", "youtube")
        for minutos in (0, 5, 60):
            self.rodar(minutos)
        for rede in ("facebook", "linkedin", "youtube"):
            self.assertEqual(self.no_ar(rede), [NOVO])
        self.assertEqual(self.no_ar("tiktok"), velho)

    def test_mudar_depois_do_sim_antigo_derruba_o_sim(self):
        self.ligar("tiktok")
        self.por("tiktok", quando=DEPOIS, sim=False)
        sim = self.toque("tiktok")
        pacote.aprovar(self.pasta, sim, AGORA)
        self.mudar("tiktok", texto=NOVO)
        self.assertNotIn("selo", self.posts()["tiktok"])
        self.recusa("mudou", sim)
        self.rodar(120)
        self.assertEqual(self.no_ar("tiktok"), [])

    def test_o_que_nao_cabe_nao_entra_e_o_sim_antigo_fica(self):
        self.por("instagram", "youtube", quando=DEPOIS)
        self.nao_muda("texto vazio", self.pedido("instagram", texto="  "))
        self.nao_muda("2200|2\\.200", self.pedido("instagram", texto="a" * 2201))
        self.nao_muda("título", self.pedido("youtube", titulo="a" * 101))
        self.nao_muda("já passou", self.pedido("instagram", dia="2020-01-01"))
        self.nao_muda("escolha o dia", self.pedido("instagram", dia=""))
        self.nao_muda("nada mudou", self.pedido("instagram"))

    def test_tela_velha_e_post_que_ja_andou_nao_mudam(self):
        self.por("facebook", quando=DEPOIS)
        velho = self.pedido("facebook", texto="other")
        self.mudar("facebook", texto=NOVO)
        self.nao_muda("mudou depois", velho)
        for estado, trecho in (("publicado", "já saiu"), ("enviando", "está saindo"), ("duvida", "pode ter saído")):
            novo = velho | {"visto": "x"}
            self.mudar_estado("facebook", estado)
            self.nao_muda(trecho, novo)

    def test_x_e_pedido_estranho_sao_recusados(self):
        self.por_do_x(DEPOIS)
        self.nao_muda("não muda por aqui", self.pedido("x", texto="other"))
        for estranho in (None, [], [1], [{}], [self.pedido("x") | {"texto": 3}]):
            with self.assertRaisesRegex(Recusa, "ilegível"):
                mudar.mudar(self.pasta, estranho, AGORA)

    def test_video_que_ja_subiu_nao_apaga_nem_perde_o_link(self):
        self.ligar("youtube", "facebook")
        self.por("youtube", "facebook", quando=AGORA + 30 * MINUTO)
        self.rodar()
        subida = self.posts()["youtube"]["midia"]
        self.mudar("youtube", dia=f"{DEPOIS:%Y-%m-%d}", hora=f"{DEPOIS:%H:%M}")
        self.mudar("facebook", dia=f"{DEPOIS:%Y-%m-%d}", hora=f"{DEPOIS:%H:%M}")
        self.assertEqual(self.posts()["youtube"]["midia"], subida)
        self.assertNotIn("midia", self.posts()["facebook"])
        self.mudar("youtube", texto=NOVO)
        self.assertNotIn("midia", self.posts()["youtube"])
        self.assertIn(subida, self.posts()["youtube"]["aviso"])
        self.assertIn(subida, self.tubo.videos)

    def test_a_hora_escolhida_e_a_do_fuso_do_dono(self):
        self.por("tiktok", quando=DEPOIS)
        (self.raiz / "persona/fuso.txt").write_text("America/Fortaleza")
        dia = AGORA + timedelta(days=2)
        self.mudar("tiktok", dia=f"{dia:%Y-%m-%d}", hora="09:30")
        quando = fila.momento(self.posts()["tiktok"]["quando"])
        self.assertEqual((quando.utcoffset(), f"{quando:%H:%M}"), (timedelta(hours=-3), "09:30"))
        self.assertEqual(self.na_tela()["tiktok"]["hora"], "09:30")

    def test_video_longo_muda_a_hora_mas_nao_o_texto(self):
        sem_problema = mock.patch.object(pacotes, "problemas", return_value=[])
        sem_problema.start()
        self.addCleanup(sem_problema.stop)
        pasta = pacote_exemplo.montar(self.raiz / "exemplo")
        longo = next(i for i in pacote.montar(pasta)["itens"] if i["legenda"])
        pedido = {"id": longo["id"], "visto": longo["visto"], "titulo": longo["titulo"], "texto": longo["partes"][0]}
        dia = AGORA + timedelta(days=30)
        pedido |= {"dia": f"{dia:%Y-%m-%d}", "hora": "10:10"}
        self.assertEqual(longo["muda"], "hora")
        with self.assertRaisesRegex(Recusa, "pacote"):
            mudar.mudar(pasta, [pedido | {"texto": NOVO}])
        self.assertEqual(mudar.mudar(pasta, [pedido]), [longo["id"]])
        novo = next(i for i in pacote.montar(pasta)["itens"] if i["id"] == longo["id"])
        self.assertEqual((novo["hora"], novo["partes"], novo["problema"]), ("10:10", longo["partes"], ""))


class PelaTela(test_pacote.Servidor):
    def test_mudar_pede_o_cabecalho_e_avisa(self):
        futuro = AGORA + timedelta(days=9000)
        self.por("tiktok", quando=futuro)
        cartao = self.na_tela()["tiktok"]
        pedido = {campo: cartao[campo] for campo in ("id", "visto", "hora", "titulo")} | {"dia": cartao["data"], "texto": NOVO}
        self.assertEqual(self.pedir("mudar", {"itens": [pedido]})[0], 403)
        self.assertEqual(self.pedir("mudar", {"itens": [pedido]}, X_Na_Mao="1")[0], 200)
        self.esperar_avisos(1)
        self.assertIn("falta o novo sim", self.avisos[0])
        self.assertEqual(self.estados(), {"tiktok": "rascunho"})
        self.assertEqual(self.posts()["tiktok"]["partes"], [NOVO])
