import fcntl
import json
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from scripts.coletor import guarda
from scripts.posts_x import api, fila, mao, marcar, marcas_do_robo, revisar, robo_pc, vps_partes, vps_postar, vps_video
from scripts.posts_x.test_envio_ideia import ComIdeia
from scripts.posts_x.test_site import navegador_existe
from scripts.posts_x.test_vps import ComVps, mp4

ESCRITOR = """
import fcntl, os, sys
with open(sys.argv[1], 'a+', encoding='utf-8') as arquivo:
    fcntl.flock(arquivo, fcntl.LOCK_EX)
    arquivo.seek(0)
    arquivo.read()
    print('preso', flush=True)
    linha = input()
    if linha:
        print(linha, file=arquivo, flush=True)
        os.fsync(arquivo.fileno())
"""


class ComBarra:
    @contextmanager
    def escritor(self, linha):
        notas = self.pasta / "notas.jsonl"
        (self.pasta / "barra.json").write_text(json.dumps({"notas": str(notas)}))
        with subprocess.Popen(
            [sys.executable, "-c", ESCRITOR, str(notas)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as processo:
            try:
                self.assertEqual(processo.stdout.readline().strip(), "preso")
                yield
            finally:
                processo.communicate(linha + "\n", timeout=3)
                self.assertEqual(processo.returncode, 0)

    def nota(self, alvo="A", imagem="a", tipo="nota", numero=None):
        numero = numero or self.ident
        ponto = {"versao": numero + "@1", "trecho": alvo}
        nota = {"tipo": tipo, "evento": numero, "texto": "change", "ponto": ponto, "imagens": [imagem]}
        with self.escritor(json.dumps(nota)):
            pass


@unittest.skipUnless(navegador_existe(), "sem Chromium nem Playwright neste ambiente")
class NaPagina(ComBarra, ComVps):
    def test_nota_entre_a_montagem_e_o_clique_nao_deixa_reserva_nem_envio(self):
        self.post(("One", 0))
        conferir = vps_postar.vps_tela.conferir

        def anotar(*args):
            conferir(*args)
            with guarda.tranca(self.pasta, esperar=False):
                self.nota(numero="a")

        with patch.object(vps_postar.vps_tela, "conferir", anotar):
            self.enviar()
        self.assertTrue((self.pasta / "notas.jsonl").exists())
        self.assertEqual(self.falso.envios, [])
        self.assertEqual(self.anotadas(), [])
        self.assertFalse(list(self.robo.casa.glob("tentativa-*")))


class UltimaConferencia(ComBarra, ComIdeia):
    def test_fila_antiga_sem_notas_e_com_nota_de_alvo_desconhecido(self):
        self.pedir("agendar", caminho="api", **self.horario)
        estado = fila.ler(self.pasta)
        post = marcar.da_revisao(estado, "a")
        post.pop("selo_cartao")
        post["selo"] = fila.selo_do_post(post, post["partes"], self.pasta)
        self.assertEqual(post["barra"], revisar.SEM_NOTAS)
        self.nota(numero="a")
        post["barra"] = "antigo-sem-alvo"
        fila.gravar(estado, self.pasta)
        self.assertIn("confirme de novo", self.relogio(self.hora)[0])
        salvo = marcar.da_revisao(fila.ler(self.pasta), "a")
        self.assertEqual((salvo["quando"], salvo["partes"]), (post["quando"], post["partes"]))
        self.assertEqual(self.x.pedidos, [])
        self.nota(numero="a", tipo="apagar")
        post["barra"] = revisar.SEM_NOTAS
        fila.gravar(estado, self.pasta)
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["first part", "second part"])

    def test_nota_ao_terminar_a_consulta_barra_a_saida(self):
        self.marcar()
        original = api.Api.procurar

        def consultar(*args):
            resultado = original(*args)
            with guarda.tranca(self.pasta, esperar=False):
                self.nota()
            return resultado

        with patch.object(api.Api, "procurar", consultar):
            self.relogio(self.hora)
        self.assertEqual(self.no_ar(), [])
        self.assertEqual(self.entrada()["estado"], "rascunho")

    def test_nota_durante_a_autenticacao_posterior_a_consulta(self):
        self.marcar()
        original = api.Api.publicar

        def publicar(caminho, *args):
            entrar = caminho.entrar

            def autenticar():
                self.nota()
                return entrar()

            caminho.entrar = autenticar
            return original(caminho, *args)

        with patch.object(api.Api, "publicar", publicar):
            self.relogio(self.hora)
        self.assertEqual(self.no_ar(), [])
        self.assertEqual(fila.ler(self.pasta)["registro"][-1]["situacao"], "nao_saiu")

    def test_mudanca_entre_partes_deixa_duvida_e_preserva_primeiro_id(self):
        dados = revisar.ler(self.pasta)
        revisar._achar(dados, self.ident)["versoes"][-1]["resposta"] = {"texto": "Reply", "imagem": ""}
        revisar.gravar(self.pasta, dados)
        self.marcar()
        original = api.Api.publicar

        def enviar(*args):
            numero = original(*args)
            with guarda.tranca(self.pasta, esperar=False):
                self.nota()
            self.pedir("editar", texto="Another card")
            return numero

        with patch.object(api.Api, "publicar", enviar):
            self.relogio(self.hora)
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["First draft"])
        self.assertEqual(self.entrada()["estado"], "duvida")
        self.assertEqual(self.entrada()["enviados"], [fila.ler(self.pasta)["registro"][0]["id"]])
        self.assertEqual(self.dados()["versao"], 2)

    def test_barra_travada_ou_ilegivel_nao_vale_como_vazia(self):
        self.marcar()
        estado = fila.ler(self.pasta)
        with self.escritor("{"):
            self.assertIn("barra", self.relogio(self.hora)[0])
        fila.gravar(estado, self.pasta)
        self.assertIn("barra", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_evento_incompleto_nao_apaga_nota(self):
        self.nota()
        self.marcar()
        with self.escritor(json.dumps({"evento": self.ident, "tipo": "nota"})):
            pass
        self.assertIn("barra", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_reserva_sob_trava_de_leitura_mas_rede_sem_trava(self):
        self.nota()
        self.marcar()
        gravar, publicar = fila.gravar, api.Api.publicar
        tentativas = []

        def escrever(estado, pasta):
            if estado["registro"] and not tentativas:
                with (pasta / "notas.jsonl").open() as arquivo, self.assertRaises(BlockingIOError):
                    fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
                tentativas.append(estado["registro"][-1]["situacao"])
            gravar(estado, pasta)

        def enviar(*args):
            with guarda.tranca(self.pasta, esperar=False), (self.pasta / "notas.jsonl").open() as arquivo:
                fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return publicar(*args)

        with patch.object(fila, "gravar", escrever), patch.object(api.Api, "publicar", enviar):
            self.relogio(self.hora)
        self.assertEqual(tentativas, ["tentando"])
        self.assertEqual(self.no_ar(), ["First draft"])

    def test_duvida_do_robo_para_agenda_da_api_e_abertura_manual(self):
        self.marcar()
        self.outro_post("Unrelated card")
        with (
            patch.object(robo_pc, "_selo_do_robo", return_value="fake"),
            patch.object(robo_pc, "lancar", return_value=True),
        ):
            self.pedir("agora", id="b", caminho="site", ciente=True)
        with patch.object(robo_pc, "_chamar", return_value=("duvida", "lost", [])):
            robo_pc.rodar(self.pasta, "b")
        self.assertEqual(robo_pc.ver(self.pasta, "b")["fase"], "duvida")
        self.relogio(self.hora)
        self.assertEqual(self.entrada()["estado"], "aprovado")
        self.recusa("dúvida", "mao", ciente=True)
        self.assertEqual(self.x.pedidos, [])

    def test_mesmo_evento_em_outro_trecho_exige_novo_sim(self):
        self.nota()
        self.marcar()
        self.nota(alvo="B")
        self.assertIn("confirme de novo", self.relogio(self.hora)[0])
        self.assertEqual(self.no_ar(), [])

    def test_troca_de_imagem_da_nota_sozinha_bloqueia_cartao_comum(self):
        self.nota(numero="a")
        self.pedir("agendar", caminho="api", **self.horario)
        self.nota(numero="a", imagem="b")
        self.assertIn("confirme de novo", self.relogio(self.hora)[0])
        self.assertEqual(self.no_ar(), [])

    def test_apagar_restabelece_o_conjunto_visto(self):
        pedido = self.marcar()
        self.nota()
        self.nota(tipo="apagar")
        self.assertEqual(pedido["selo"], self.visto()["selo"])
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["First draft"])

    def test_recuperar_nao_restaura_o_toque_antigo(self):
        self.revisar_texto()
        for numero in ("a", self.ident):
            pedido = {k: self.dados(numero)[k] for k in ("id", "selo", "versao")}
            pedido |= {"caminho": "api", "ciente": True}
            self.tocar_app("recusar", pedido)
            self.tocar_app("recuperar", pedido)
            self.tocar_app("agora", pedido, 409)
            self.assertNotEqual(pedido["selo"], self.dados(numero)["selo"])
        self.assertEqual(self.x.pedidos, [])
        self.marcar()
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["First draft"])

    def test_segundo_aparelho_nao_substitui_a_copia_do_primeiro(self):
        pedido = self.revisar_texto()
        abrir = marcar.abrir_a_mao

        def trocar(*args):
            abrir(*args)
            self.tocar_app("editar", pedido | {"texto": "Changed", "aparelho": "two"})

        with patch.object(marcar, "abrir_a_mao", trocar):
            resposta = self.tocar_app("mao", pedido | {"aparelho": "one"})
        self.assertIn("First%20draft", resposta["abrir"])
        self.assertEqual(fila.ler(self.pasta)["a_mao"][self.ident]["partes"][0]["texto"], "First draft")

    def test_abri_antigo_recusa_nota_mesmo_recarregando_a_pagina(self):
        servidor = mao.servidor(self.pasta, 0, lambda *_: None)
        threading.Thread(target=servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        for numero in (self.ident, "a"):
            if numero == self.ident:
                self.tocar_app("aprovar", self.revisar_texto())
            versao = mao.carregar(self.pasta, numero)[0]["versao"]
            self.nota(numero=numero)
            for vista in (versao, mao.carregar(self.pasta, numero)[0]["versao"]):
                dados = {"post": numero, "versao": vista, "aparelho": "old"}
                url = f"http://127.0.0.1:{servidor.server_port}/abri"
                req = urllib.request.Request(url, json.dumps(dados).encode(), {"X-Na-Mao": "1"})
                with self.assertRaises(urllib.error.HTTPError) as erro:
                    urllib.request.urlopen(req, timeout=3).close()
                erro.exception.close()
                self.assertEqual(erro.exception.code, 409)
        self.assertFalse(marcar.abertos_a_mao(self.pasta))

    def test_executor_do_video_confere_a_nota_apos_a_chamada(self):
        casa = self.pasta / "casa-vps"
        casa.mkdir()
        (casa / vps_video.ACEITA).write_text("video")
        dados = revisar.ler(self.pasta)
        revisar._achar(dados, self.ident)["versoes"][-1]["imagem"] = revisar.guardar_video(self.pasta, mp4())
        revisar.gravar(self.pasta, dados)
        pedido = self.revisar_texto() | self.horario | {"caminho": "site"}
        selo = vps_partes.selo(vps_partes.ler(self.pasta, self.ident))
        with patch.object(robo_pc, "_selo_do_robo", return_value=selo):
            self.tocar_app("agendar", pedido)
        robo_pc._anotar(self.pasta, self.ident, fase="esperando")
        ficha = marcas_do_robo.ler(self.pasta)[self.ident]

        def chamar(pasta, numero, selo):
            self.nota()
            motivo = vps_postar.enviar(SimpleNamespace(pasta=pasta, casa=casa), numero, selo)
            self.assertIn("mudou", motivo)
            return "nao_saiu", motivo, []

        with patch.object(robo_pc, "_chamar", chamar), patch.object(vps_postar, "_no_x") as abrir:
            robo_pc._uma_vez(self.pasta, self.ident, ficha)
        abrir.assert_not_called()
        self.assertTrue((self.pasta / "notas.jsonl").exists())
