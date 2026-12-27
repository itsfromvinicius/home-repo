import contextlib
import struct
import unittest
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from unittest import mock

from scripts.posts_x import (
    destino,
    mao,
    marcar,
    marcas_do_robo,
    revisar,
    robo_pc,
    saiu,
    site,
    vps_partes,
    vps_postar,
    vps_tela,
    vps_video,
)
from scripts.posts_x.test_caminhos_e_checks import DoApp, png
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.veredito_do_robo import veredito
from scripts.posts_x.x_falso_tela import TelaFalsa

RAIZ = Path(__file__).resolve().parents[2]
ROBO = f"""import sys
from pathlib import Path
sys.path.insert(0, {str(RAIZ)!r})
from scripts.posts_x import vps_partes, vps_postar
from scripts.posts_x.test_vps import navegador
pasta = Path(__file__).resolve().parents[1]
"""
LINHAS = "First line 🧪\n\nSecond line, não é?"


def mp4(segundos=4, codec=b"avc1"):
    cabeca = b"mvhd" + bytes(12) + struct.pack(">II", 1000, int(segundos * 1000))
    return b"\x00\x00\x00\x18ftypisom" + bytes(12) + cabeca + codec + bytes(80)


@contextlib.contextmanager
def navegador():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        aberto = pw.chromium.launch()
        pagina = aberto.new_page()
        pagina.set_default_timeout(8000)
        yield pagina
        aberto.close()


class ComVps(DoApp):
    def setUp(self):
        super().setUp()
        self.falso = TelaFalsa()
        self.addCleanup(self.falso.fechar)
        self.robo = vps_postar.Robo(self.pasta, self.pasta / "casa-vps", navegador, self.falso.base)
        esperas = {
            "ASSENTAR_MS": 50,
            "ESPERA_NA_TELA": 2,
            "ESPERA_NO_PERFIL": 1,
            "ESPERA_DA_THREAD": 2,
            "PRAZO_DO_BOTAO_MS": 3000,
        }
        for remendo in (mock.patch.multiple(vps_tela, **esperas), mock.patch.object(site, "ESPERA_MS", 3000)):
            remendo.start()
            self.addCleanup(remendo.stop)

    def guardar(self, imagem):
        nome = f"{sha256(imagem).hexdigest()[:12]}.png"
        (self.pasta / "revisar" / "img" / nome).write_bytes(imagem)
        return nome

    def post(self, *partes):
        prontas = []
        for n, (escrito, quantas) in enumerate(partes):
            nomes = [self.guardar(png(1200 + 10 * n + i, 675)) for i in range(quantas)]
            prontas.append({"texto": escrito, "imagem": nomes[0] if nomes else "", "imagens": nomes})
        primeira, *resto = prontas
        self.versao(**primeira, resposta=resto[0] if resto else None, mais=resto[1:])
        return [(p["texto"], len(p["imagens"])) for p in prontas]

    def enviar(self, falha=""):
        self.falso.falha = falha
        return vps_postar.enviar(self.robo, "a", vps_partes.selo(vps_partes.ler(self.pasta, "a")))

    def enviados(self):
        return [[(p["texto"], len(p["anexos"])) for p in envio] for envio in self.falso.envios]

    def anotadas(self):
        return [linha for linha in saiu.ler(self.pasta) if linha.get("por") == "robo-x"]


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class PelaVps(ComVps):
    def test_cada_formato_sai_igual_uma_vez_e_com_print(self):
        formatos = (
            [(LINHAS, 0)],
            [("one", 1)],
            [("one", 4)],
            [("one", 0), ("two", 0)],
            [("one", 0), ("two", 1)],
            [("one", 0), ("two", 0), ("three", 0)],
            [("one", 1), ("two", 0), ("three", 1), ("four", 0)],
        )
        for formato in formatos:
            with self.subTest(formato):
                self.setUp()
                esperado = self.post(*formato)
                fase, _, links = veredito(self.enviar())
                self.assertEqual((fase, len(links), self.enviados()), ("saiu", len(formato), [esperado]))
                self.assertEqual([linha["id"] for linha in self.anotadas()], [um.rsplit("/", 1)[1] for um in links])
                self.assertEqual(len(list((self.pasta / vps_postar.PROVAS).glob("*.png"))), len(formato))

    def test_o_mesmo_post_nao_sai_duas_vezes(self):
        self.post(("one", 0))
        self.enviar()
        self.assertNotIn("SAIU", self.enviar())
        self.assertEqual(len(self.falso.envios), 1)

    def test_tela_estranha_antes_do_clique_nao_envia_nem_deixa_anotacao(self):
        self.post(("one", 1))
        for falha in ("texto", "rascunho", "imagem_some", "imagem_falhou", "imagem_presa", "coberto"):
            with self.subTest(falha):
                self.assertEqual(veredito(self.enviar(falha))[0], "nao_saiu")
                self.assertEqual((self.falso.envios, self.anotadas()), ([], []))
                self.assertFalse((self.pasta / destino.PARADO).exists())

    def test_aviso_do_x_para_o_robo(self):
        self.post(("one", 0))
        for falha in (
            "acesso",
            "outra_conta",
            "verificacao_tarde",
            "captcha_tarde",
            "alerta",
            "outra_janela",
            "limite",
            "faixa",
        ):
            with self.subTest(falha):
                (self.pasta / destino.PARADO).unlink(missing_ok=True)
                self.assertEqual(veredito(self.enviar(falha))[0], "nao_saiu")
                self.assertEqual((self.falso.envios, self.anotadas()), ([], []))
                self.assertTrue((self.pasta / destino.PARADO).exists())
        self.assertIn("PARADO-vps", self.enviar())

    def test_sessao_caida_nao_deixa_o_robo_parado_depois_de_entrar(self):
        self.post(("one", 0))
        self.assertEqual((veredito(self.enviar("login"))[0], self.falso.envios), ("nao_saiu", []))
        self.assertFalse((self.pasta / destino.PARADO).exists())
        self.assertEqual((veredito(self.enviar())[0], len(self.falso.envios)), ("saiu", 1))

    def test_parar_ligado_durante_a_montagem_impede_o_clique(self):
        self.post(("one", 0))
        for nome in ("PARAR", site.PARADO, destino.PARADO):
            with (
                self.subTest(nome),
                mock.patch.object(vps_tela, "conferir", lambda *_, nome=nome: (self.pasta / nome).touch()),
            ):
                self.assertEqual(veredito(self.enviar())[0], "nao_saiu")
                self.assertEqual((self.falso.envios, self.anotadas()), ([], []))
            (self.pasta / nome).unlink()

    def test_tentativa_de_um_nome_parecido_nao_prende_o_post(self):
        self.robo.casa.mkdir(exist_ok=True)
        (self.robo.casa / f"tentativa-a-agendado-{'0' * 16}").touch()
        self.assertEqual(vps_postar.impedimento(self.robo, "a", ["one"], None), "")
        (self.robo.casa / f"tentativa-a-{'0' * 16}").touch()
        self.assertIn("tentativa", vps_postar.impedimento(self.robo, "a", ["one"], None))

    def test_aviso_depois_do_clique_para_o_robo_e_fica_em_duvida(self):
        self.post(("one", 0), ("two", 0))
        self.assertEqual(veredito(self.enviar("recusado"))[0], "duvida")
        self.assertIn("limitou", (self.pasta / destino.PARADO).read_text(encoding="utf-8"))
        self.assertEqual([linha["link"] for linha in self.anotadas()], [None, None])
        self.assertNotIn(f"/{vps_tela.conta.ARROBA}", self.falso.abertas)

    def test_resto_de_outro_post_na_mesma_aba_e_recusado_antes_de_escrever(self):
        partes = [vps_partes.Parte("one\n\ntwo", (), ())]
        with navegador() as pagina:
            vps_tela.abrir(pagina, self.falso.base)
            vps_tela.montar(pagina, partes)
            vps_tela.conferir(pagina, partes)
            with self.assertRaisesRegex(vps_tela.site.TelaDiferente, "rascunho dentro"):
                vps_tela.abrir(pagina, self.falso.base)
        with navegador() as pagina:
            vps_tela.abrir(pagina, self.falso.base)

    def test_resto_da_api_tirado_da_agenda_nao_prende_o_robo(self):
        self.post(("one", 0))
        self.marcar_para("a", 24)
        self.assertIn("fila da API", self.enviar())
        marcar.tirar(self.pasta, "a")
        self.assertEqual(marcar.fila.ler(self.pasta)["posts"][0]["estado"], "rascunho")
        self.assertEqual((veredito(self.enviar())[0], len(self.falso.envios)), ("saiu", 1))

    def test_sem_confirmacao_vira_duvida_e_nao_repete(self):
        for falha, achadas in (("perdido", 0), ("metade", 1)):
            with self.subTest(falha):
                self.setUp()
                self.post(("one", 0), ("two", 0))
                self.assertEqual(veredito(self.enviar(falha))[0], "duvida")
                self.assertEqual(sum(linha["link"] is not None for linha in self.anotadas()), achadas)
                self.assertNotIn("SAIU", self.enviar())
                self.assertEqual(len(self.falso.envios), 1)

    def test_aba_que_morre_antes_do_clique_nao_envia_e_depois_vira_duvida_sem_repetir(self):
        for passo, fase, envios in (("conferir", "nao_saiu", 0), ("confirmar", "duvida", 1)):
            with self.subTest(passo):
                self.setUp()
                self.post(("one", 0))
                with mock.patch.object(vps_tela, passo, lambda pagina, *_: pagina.goto("chrome://crash")):
                    self.assertEqual(veredito(self.enviar())[0], fase)
                self.assertEqual((len(self.falso.envios), len(self.anotadas())), (envios, envios))
                if envios:
                    self.assertNotIn("SAIU", self.enviar())
                    self.assertEqual(len(self.falso.envios), 1)

    def test_x_que_demora_a_responder_ao_clique_ainda_sai_uma_vez(self):
        self.post(("one", 0))
        self.assertEqual((veredito(self.enviar("clique_lento"))[0], len(self.falso.envios)), ("saiu", 1))

    def test_clique_que_passa_do_prazo_so_e_conferido_lendo(self):
        self.post(("one", 0))
        with mock.patch.object(vps_tela, "PRAZO_DO_CLIQUE_MS", 700):
            fase, _, links = veredito(self.enviar("clique_preso"))
            self.assertNotIn("SAIU", self.enviar())
        self.assertEqual((fase, len(links), len(self.falso.envios)), ("saiu", 1, 1))
        self.assertEqual([linha["link"] is None for linha in self.anotadas()], [False])

    def test_clique_que_falha_e_nao_aparece_no_perfil_fica_em_duvida(self):
        self.post(("one", 0))
        with mock.patch.object(vps_tela, "clicar", side_effect=TimeoutError) as clicar:
            self.assertEqual(veredito(self.enviar())[0], "duvida")
            self.assertNotIn("SAIU", self.enviar())
        self.assertEqual((clicar.call_count, self.falso.envios, len(self.anotadas())), (1, [], 1))
        self.assertIn(f"/{vps_tela.conta.ARROBA}", self.falso.abertas)

    def test_post_que_so_aparece_no_perfil_e_achado(self):
        self.post(("one", 0))
        self.assertEqual(veredito(self.enviar("so_no_perfil"))[0], "saiu")

    def test_texto_trocado_depois_do_sim_nao_abre_o_x(self):
        self.post(("one", 0))
        selo = vps_partes.selo(vps_partes.ler(self.pasta, "a"))
        self.post(("other", 0))
        self.assertIn("selo", vps_postar.enviar(self.robo, "a", selo))
        self.assertEqual(self.falso.abertas, [])


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class DoBotao(ComVps):
    def setUp(self):
        super().setUp()
        (self.pasta / destino.PROVA_DE_THREAD).touch()
        simulado = self.pasta / destino.SIMULADO
        simulado.mkdir(exist_ok=True)
        (simulado / "partes.py").write_text(
            f"{ROBO}print(vps_partes.selo(vps_partes.ler(pasta, sys.argv[1])))\n", encoding="utf-8"
        )
        robo = f"vps_postar.Robo(pasta, pasta / 'casa-vps', navegador, {self.falso.base!r})"
        (simulado / "postar.py").write_text(
            f"{ROBO}print(vps_postar.enviar({robo}, *sys.argv[1:]))\n", encoding="utf-8"
        )
        self.lancados = []
        remendo = mock.patch.object(robo_pc, "lancar", lambda _, numero: self.lancados.append(numero) or True)
        remendo.start()
        self.addCleanup(remendo.stop)

    def marcar_robo(self):
        dia = marcar.agora_no_fuso(self.pasta) + timedelta(days=1)
        return self.pedir("agendar", caminho="site", dia=f"{dia:%Y-%m-%d}", hora="12:00")

    def saiu_pela_vps(self):
        robo_pc.rodar(self.pasta, "a", intervalo=0)
        robo = self.dados()["robo"]
        self.assertEqual(
            (robo["estado"], len(robo["links"]), len(self.falso.envios)),
            ("saiu", len(self.falso.no_ar), 1),
            robo["frase"],
        )

    def test_postar_agora_sai_pela_vps(self):
        self.post(("one", 1), ("two", 1))
        self.assertIn("VPS", self.pedir("agora", caminho="site")["aviso"])
        self.saiu_pela_vps()

    def test_marcado_sai_pela_vps_na_hora_e_uma_vez(self):
        self.post(("one", 0), ("two", 1))
        self.assertIn("sem precisar do seu PC", self.marcar_robo()["aviso"])
        quando = datetime.fromisoformat(marcas_do_robo.ler(self.pasta)["a"]["quando"])
        for segundos, lancados in ((-1, []), (1, ["a"]), (6, ["a"])):
            with mock.patch.object(robo_pc, "_agora", lambda ate=quando + timedelta(seconds=segundos): ate):
                robo_pc.vigiar(self.pasta)
            self.assertEqual(self.lancados, lancados)
        with mock.patch.object(robo_pc, "_agora", lambda: quando + timedelta(seconds=7)):
            self.saiu_pela_vps()

    def com_video(self, dados, aceita=True):
        nome = f"{sha256(dados).hexdigest()[:12]}.mp4"
        (self.pasta / "revisar" / "img" / nome).write_bytes(dados)
        self.versao(texto="a clip", imagem=nome, imagens=[nome], resposta=None, mais=[])
        casa = self.pasta / "casa-vps"
        casa.mkdir(exist_ok=True)
        (casa / vps_video.ACEITA).write_text("video" if aceita else "", encoding="utf-8")
        remendo = mock.patch.multiple(vps_video, ESPERA_DO_PREPARO_MS=3000, ESPERA_NO_AR=1, VOLTAS_NO_AR=2)
        remendo.start()
        self.addCleanup(remendo.stop)

    def recusado(self, frase, *toques):
        for tocar in toques or (lambda: self.pedir("agora", caminho="site"), self.marcar_robo):
            with self.assertRaisesRegex(revisar.Recusa, frase):
                tocar()
        self.assertEqual((self.lancados, self.falso.envios, marcas_do_robo.ler(self.pasta)), ([], [], {}))

    def test_video_com_o_robo_sem_aceitar_fica_so_para_ver(self):
        self.com_video(mp4(), aceita=False)
        self.assertIn("só para ver", self.check("imagem")["frase"])
        self.recusado("só para ver")

    def test_video_sai_na_hora_pelo_robo(self):
        self.com_video(mp4())
        self.assertTrue(self.check("imagem")["ok"])
        self.pedir("agora", caminho="site")
        self.saiu_pela_vps()

    def test_video_marcado_sai_pelo_robo_na_hora(self):
        self.com_video(mp4())
        self.marcar_robo()
        quando = datetime.fromisoformat(marcas_do_robo.ler(self.pasta)["a"]["quando"])
        with mock.patch.object(robo_pc, "_agora", lambda: quando + timedelta(seconds=1)):
            robo_pc.vigiar(self.pasta)
        self.assertEqual(self.lancados, ["a"])
        with mock.patch.object(robo_pc, "_agora", lambda: quando + timedelta(seconds=7)):
            self.saiu_pela_vps()

    def test_video_so_sai_pelo_robo(self):
        self.com_video(mp4())
        self.recusado("só pelo Robô", lambda: self.marcar_para("a", 24))
        self.pedir("aprovar")
        self.assertIn("só pelo Robô", mao.porque_nao_abrir(self.pasta, "a", ""))
        na_mao = self.pasta / "na-mao.json"
        self.assertNotIn(".mp4", na_mao.read_text(encoding="utf-8") if na_mao.exists() else "")

    def test_video_fora_do_formato_e_recusado_no_toque_e_diz_o_motivo(self):
        self.com_video(mp4(0.2))
        self.recusado("meio segundo")

    def test_video_desligado_depois_da_reserva_nao_sai_e_diz_o_motivo(self):
        self.com_video(mp4())
        self.pedir("agora", caminho="site")
        (self.pasta / "casa-vps" / vps_video.ACEITA).unlink()
        robo_pc.rodar(self.pasta, "a", intervalo=0)
        robo = self.dados()["robo"]
        self.assertEqual((robo["estado"], self.falso.envios), ("nao_saiu", []))
        self.assertIn("vídeo", robo["frase"])

    def test_o_que_o_app_nao_mostra_nao_sai_nem_e_marcado(self):
        for formato in ([("one", 0), ("two", 0), ("three", 0)], [("one", 2)], [("one", 0), ("two", 2)]):
            self.post(*formato)
            for tocar in (lambda: self.pedir("agora", caminho="site"), self.marcar_robo):
                with self.subTest(formato), self.assertRaisesRegex(revisar.Recusa, "ainda não mostra"):
                    tocar()
        self.assertEqual((self.lancados, self.falso.envios, marcas_do_robo.ler(self.pasta)), ([], [], {}))

    def test_parte_escondida_que_chega_depois_do_toque_nao_sai(self):
        self.post(("one", 0))
        self.pedir("agora", caminho="site")
        dados = revisar.ler(self.pasta)
        revisar._achar(dados, "a")["versoes"][-1]["mais"] = [{"texto": "hidden", "imagem": ""}]
        revisar.gravar(self.pasta, dados)
        robo_pc.rodar(self.pasta, "a", intervalo=0)
        self.assertEqual((self.dados()["robo"]["estado"], self.falso.envios), ("nao_saiu", []))

    def test_robo_parado_avisa_ja_na_reserva_e_diz_como_voltar(self):
        self.post(("one", 0))
        self.marcar_robo()
        parado = f"{destino.ROBO_PARADO}: o X avisou que limitou os posts"
        (self.pasta / destino.SIMULADO / "sonda.txt").write_text(parado, encoding="utf-8")
        with mock.patch.object(robo_pc, "_avisar") as avisar:
            robo_pc.vigiar(self.pasta)
        self.assertIn("apague", avisar.call_args.args[1])
        self.assertIn(destino.PARADO, avisar.call_args.args[1])

    def test_sessao_caida_avisa_na_reserva_e_perto_da_hora_com_o_link(self):
        self.post(("one", 0))
        self.marcar_robo()
        (self.pasta / destino.SIMULADO / "sonda.txt").write_text(destino.SESSAO_CAIU, encoding="utf-8")
        quando = datetime.fromisoformat(marcas_do_robo.ler(self.pasta)["a"]["quando"])
        casa, avisos = self.pasta / "casa-vps", []
        casa.mkdir(exist_ok=True)
        (casa / "entrada.txt").write_text("https://entrar.exemplo/", encoding="utf-8")
        with (
            mock.patch.object(destino, "CASA", casa),
            mock.patch.object(robo_pc, "_avisar", lambda _, frase: avisos.append(frase)),
        ):
            for minutos in (300, 299, 10, 9):
                with mock.patch.object(robo_pc, "_agora", lambda ate=quando - timedelta(minutes=minutos): ate):
                    robo_pc.vigiar(self.pasta)
        self.assertEqual(len(avisos), 2)
        self.assertTrue(all("AVISE O DONO" in a and "https://entrar.exemplo/" in a for a in avisos), avisos)
        self.assertEqual(self.lancados, [])

    def test_reserva_feita_para_o_pc_nao_muda_para_a_vps_sozinha(self):
        self.marcar_robo()
        ficha = marcas_do_robo.ler(self.pasta)["a"]
        self.assertEqual(robo_pc._impedido(self.pasta, "a", ficha), "")
        del ficha["onde"]
        self.assertIn("mudou de lugar", robo_pc._impedido(self.pasta, "a", ficha))


if __name__ == "__main__":
    unittest.main()
