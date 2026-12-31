import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts.posts_x import marcar, recados, recebidos, revisar, toque
from scripts.posts_x.test_toque import ComToque

PAPEIS = {"escritor": "quem-escreve", "saida": "quem-posta", "frente": "quem-cuida", "chefe": "chief"}
INICIO = datetime.fromisoformat("2026-01-05T10:00:00+01:00")


class Recados(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta, self.estado = Path(temp.name) / "posts", Path(temp.name) / "recados"
        (self.pasta / "revisar").mkdir(parents=True)
        self.estado.mkdir()
        (self.estado / "papeis.json").write_text(json.dumps(PAPEIS))
        self.marcas = [self.estado / f"agy-{n}.reset" for n in (1, 2)]
        troca = mock.patch.object(recados, "COTAS", self.estado)
        troca.start()
        self.addCleanup(troca.stop)
        post = {"id": "a", "titulo": "A", "estado": "para revisar", "comentarios": []}
        revisar.gravar(
            self.pasta, {"posts": [post | {"versoes": [{"n": 1, "texto": "one", "imagem": "", "checado": True}]}]}
        )
        self.surdos = set()
        self.agora, self.ditos, self.vivos, self.aceita = INICIO, [], {"quem-escreve", "quem-posta"}, True
        self.minuto(0)

    def cota(self, *voltas, idades=(0, 0)):
        for marca, volta, idade in zip(self.marcas, voltas, idades, strict=True):
            marca.write_text(volta if isinstance(volta, str) else str((INICIO + timedelta(minutes=volta)).timestamp()))
            gravada = (self.agora - timedelta(minutes=idade)).timestamp()
            os.utime(marca, (gravada, gravada))

    def mandar(self, nome, mensagem, urgente=False):
        aceita = self.aceita and nome not in self.surdos
        if aceita:
            self.ditos.append((nome, mensagem))
        return aceita

    def minuto(self, quantos=1):
        self.agora += timedelta(minutes=quantos)
        relogio = recados.Relogio(self.pasta, self.estado, self.agora, (lambda nome: nome in self.vivos, self.mandar))
        relogio.passar()

    def para(self, nome):
        return [mensagem for quem, mensagem in self.ditos if quem == nome]

    def anotar(self, frase, uid, **mais):
        dados = revisar.ler(self.pasta)
        quando = (self.agora + timedelta(seconds=5)).isoformat(timespec="seconds")
        nota = {
            "versao": 1,
            "alvo": "geral",
            "trecho": None,
            "x": None,
            "y": None,
            "uid": uid,
            "comentario": frase,
            "quando": quando,
        }
        dados["posts"][0]["comentarios"].append(nota | mais)
        dados["posts"][0]["estado"] = "mudando"
        revisar.gravar(self.pasta, dados)

    def tocar(self, acao, **mais):
        quando = (self.agora + timedelta(seconds=5)).isoformat(timespec="seconds")
        linha = {"quando": quando, "acao": acao, "post": "a", "ok": "True", "aparelho": "celular"} | mais
        with open(self.pasta / "revisar/registro.jsonl", "a", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps(linha) + "\n")

    def test_nota_chega_uma_vez_so_ao_escritor(self):
        self.anotar("mais curto", "u1", alvo="texto", trecho="one")
        self.tocar("comentar")
        self.minuto()
        self.minuto()
        [recado] = self.para("quem-escreve")
        self.assertIn("a (versão 1, texto em «one»): «mais curto»", recado)
        self.assertEqual(len(self.ditos), 1)

    def test_cada_toque_vai_ao_seu_papel_e_nada_ao_chief(self):
        for acao in ("editar", "novos", "conferir", "nao-postei"):
            self.tocar(acao)
        self.tocar("toque api", aparelho="")
        self.minuto()
        [escritor], [saida] = self.para("quem-escreve"), self.para("quem-posta")
        self.assertTrue(
            "PEDIU POSTS NOVOS" in escritor and "MUDOU ELE MESMO" in escritor and "conferir" not in escritor
        )
        self.assertTrue(all(nome in saida for nome in ("conferir", "nao-postei", "toque api")))
        self.assertEqual(self.para("chief"), [])

    def test_recusado_pelo_app_e_acao_de_worker_nao_contam(self):
        self.tocar("agendar", ok="", motivo="hora passada")
        self.tocar("agendar (a pedido)", aparelho="")
        self.minuto()
        self.assertEqual(self.ditos, [])

    def test_o_que_havia_antes_de_ligar_nao_e_entregue(self):
        (self.estado / "recibos.json").unlink()
        self.anotar("antiga", "u0")
        self.minuto()
        self.assertEqual(self.ditos, [])

    def test_escritor_fechado_guarda_avisa_o_chief_uma_vez_e_entrega_na_volta(self):
        self.vivos.discard("quem-escreve")
        self.anotar("mais curto", "u1")
        for _ in range(6):
            self.minuto()
        self.assertEqual((self.para("quem-escreve"), len(self.para("chief"))), ([], 1))
        self.vivos.add("quem-escreve")
        self.minuto()
        self.minuto()
        self.assertEqual((len(self.para("quem-escreve")), len(self.para("chief"))), (1, 1))

    def test_recado_que_falha_e_tentado_de_novo(self):
        self.aceita = False
        self.anotar("mais curto", "u1")
        self.minuto()
        self.aceita = True
        self.minuto()
        self.assertEqual([len(self.ditos), self.para("chief")], [1, []])

    def test_quinze_minutos_sem_versao_nova_avisa_a_frente_uma_vez(self):
        self.anotar("mais curto", "u1")
        self.minuto()
        self.minuto(14)
        self.assertEqual(self.para("quem-cuida"), [])
        for _ in range(4):
            self.minuto()
        self.assertEqual((len(self.para("quem-cuida")), self.para("chief")), (1, []))

    def test_sem_frente_nos_papeis_o_atraso_vai_ao_chief(self):
        (self.estado / "papeis.json").write_text(json.dumps({k: v for k, v in PAPEIS.items() if k != "frente"}))
        self.anotar("mais curto", "u1")
        self.minuto()
        self.minuto(15)
        self.tocar("agora", aviso="NÃO SEI se saiu")
        self.minuto()
        self.minuto()
        self.assertEqual(len(self.para("chief")), 2)

    def atrasar(self, uid, *voltas, idades=(0, 0)):
        self.ditos.clear()
        self.anotar("mais curto", uid)
        self.minuto()
        self.agora += timedelta(minutes=15)
        self.cota(*voltas, idades=idades)
        self.minuto(0)
        return len(self.para("quem-cuida"))

    def test_as_duas_contas_recusadas_ha_pouco_calam(self):
        self.assertEqual(self.atrasar("u1", 500, 400), 0)
        self.assertEqual(self.atrasar("u2", 500, 400, idades=(19, 1)), 0)

    def test_quando_a_primeira_conta_volta_recomecam_os_quinze_minutos(self):
        self.assertEqual(self.atrasar("u1", 100, 20), 0)
        self.minuto(18)
        self.assertEqual(self.para("quem-cuida"), [])
        self.minuto()
        self.minuto(5)
        self.assertEqual(len(self.para("quem-cuida")), 1)

    def test_marca_velha_vencida_ou_ilegivel_numa_conta_nao_cala(self):
        casos = (
            ((500, -5), (0, 0)),
            ((500, 500), (0, 21)),
            ((500, 500), (21, 0)),
            (("", 9000), (0, 0)),
            (("logo", 9000), (0, 0)),
            (("inf", "inf"), (0, 0)),
            (("nan", 9000), (0, 0)),
        )
        for n, (voltas, idades) in enumerate(casos):
            with self.subTest(voltas=voltas, idades=idades):
                self.assertEqual(self.atrasar(f"u{n}", *voltas, idades=idades), 1)

    def test_resposta_boa_renova_a_data_da_marca_e_nao_cala(self):
        self.cota(500, 500)
        self.minuto()
        self.anotar("mais curto", "u1")
        for _ in range(3):
            self.minuto(9)
            for marca in self.marcas:
                os.utime(marca, (self.agora.timestamp(),) * 2)
        self.minuto()
        self.assertEqual(len(self.para("quem-cuida")), 1)

    def test_marca_que_ja_existia_ao_ligar_nao_cala(self):
        self.cota(500, 500)
        estado = json.loads((self.estado / "recibos.json").read_text())
        estado.pop("cotas", None)
        (self.estado / "recibos.json").write_text(json.dumps(estado))
        self.anotar("mais curto", "u1")
        self.minuto()
        self.minuto(15)
        self.assertEqual(len(self.para("quem-cuida")), 1)

    def test_frente_que_nao_recebe_passa_ao_chief_na_terceira_falha(self):
        self.surdos = {"quem-cuida"}
        self.anotar("mais curto", "u1")
        self.minuto()
        self.minuto(15)
        self.minuto()
        self.assertEqual(self.para("chief"), [])
        for _ in range(3):
            self.minuto()
        [recado] = self.para("chief")
        self.assertIn("quem-cuida não recebe", recado)
        self.surdos = set()
        self.minuto()
        self.assertEqual((self.para("quem-cuida"), len(self.para("chief"))), ([], 1))

    def test_marca_ausente_nao_cala(self):
        self.cota(500, 500)
        self.marcas[1].unlink()
        self.anotar("mais curto", "u1")
        self.minuto()
        self.minuto(15)
        self.assertEqual(len(self.para("quem-cuida")), 1)

    def test_cota_zerada_nao_cala_resultado_incerto(self):
        self.cota(500, 500)
        self.tocar("agora", aviso="NÃO SEI se saiu")
        self.minuto()
        self.minuto()
        self.assertEqual([len(self.para(nome)) for nome in ("quem-cuida", "quem-posta", "chief")], [1, 1, 1])

    def test_os_quinze_minutos_contam_da_entrega(self):
        self.vivos.discard("quem-escreve")
        self.anotar("mais curto", "u1")
        self.minuto(20)
        self.vivos.add("quem-escreve")
        self.minuto()
        self.assertEqual((len(self.para("quem-escreve")), self.para("quem-cuida")), (1, []))

    def test_resultado_incerto_vai_a_quem_posta_e_ao_chief_uma_vez(self):
        for frase in (
            "NÃO SEI se saiu. Confira no X",
            "Saiu PELA METADE: 1 de 2 no ar",
            "post a parado (caiu): 1 de 2 no ar. Não repito sozinho.",
        ):
            with self.subTest(frase):
                self.ditos.clear()
                self.tocar("agora", aviso=f"x-posts: {frase}")
                self.minuto()
                self.minuto()
                self.assertEqual([frase in m for m in self.para("quem-posta")], [True])
                self.assertEqual([frase in m for m in self.para("chief")], [True])

    def test_incerto_chega_ao_chief_mesmo_com_quem_posta_fechado(self):
        self.vivos.discard("quem-posta")
        self.tocar("agora", aviso="NÃO SEI se saiu")
        self.minuto()
        self.assertEqual((self.para("quem-posta"), len(self.para("chief"))), ([], 1))

    def test_o_que_saiu_ou_nem_comecou_nao_vai_ao_chief(self):
        for frase in (
            "SAIU: https://x.com/exemplo/1",
            "post a parado (sem internet): 0 de 2 no ar. Não repito sozinho.",
            "o dono AGENDOU a para 13:00",
        ):
            self.tocar("toque api", aviso=frase)
            self.minuto()
        self.assertEqual((len(self.para("quem-posta")), self.para("chief")), (3, []))

    def test_versao_nova_a_tempo_nao_chama_o_chief(self):
        self.anotar("mais curto", "u1")
        self.minuto()
        dados = revisar.ler(self.pasta)
        revisar.nova_versao(dados["posts"][0], "two", "", "mais curto")
        revisar.gravar(self.pasta, dados)
        self.minuto(30)
        self.assertEqual(self.para("quem-cuida") + self.para("chief"), [])

    def test_o_aviso_do_app_vai_inteiro_e_o_vazio_nao_conta(self):
        self.tocar("toque api", aviso="x-posts: SAIU pela API: https://x.com/exemplo/1")
        self.tocar("toque robô", aviso="")
        self.minuto()
        [recado] = self.para("quem-posta")
        self.assertIn("SAIU pela API: https://x.com/exemplo/1", recado)
        self.assertNotIn("toque robô", recado)

    def test_app_so_avisa_direto_se_o_relogio_parou(self):
        diretos = []
        servidor = SimpleNamespace(recados=self.estado, avisar=lambda aviso: not diretos.append(aviso))
        self.assertTrue(recebidos.avisar_ou_deixar(servidor, "o dono RECUSOU a"))
        self.assertEqual(diretos, [])
        os.utime(self.estado / "recibos.json", (1, 1))
        self.assertTrue(recebidos.avisar_ou_deixar(servidor, "o dono RECUSOU a"))
        self.assertEqual(diretos, ["o dono RECUSOU a"])

    def test_tela_sabe_quando_o_escritor_recebeu(self):
        self.anotar("mais curto", "u1")
        ver = lambda: recebidos.com_recebidos(revisar.ler(self.pasta), self.estado)["posts"][0]["recebido"]
        self.assertFalse(ver())
        self.minuto()
        self.assertTrue(ver())
        self.anotar("e outra", "u2")
        self.assertFalse(ver())

    def test_nota_da_barra_nao_desfaz_o_recebido(self):
        self.anotar("mais curto", "u1")
        self.minuto()
        barra = {"alvo": "barra", "versao": 1, "comentario": "outra", "quando": None}

        def ver(*notas):
            dados = revisar.ler(self.pasta)
            dados["posts"][0]["comentarios"].extend(notas)
            return recebidos.com_recebidos(dados, self.estado)["posts"][0]["recebido"]

        self.assertTrue(ver(barra, barra | {"origem": "manual"}))
        self.assertFalse(ver({"versao": 1, "comentario": "nova", "quando": "depois", "uid": "u2"}, barra))
        revisar.gravar(self.pasta, {"posts": [revisar.ler(self.pasta)["posts"][0] | {"comentarios": []}]})
        self.assertFalse(ver(barra))

    def test_arquivo_ilegivel_avisa_uma_vez(self):
        (self.pasta / "revisar/posts.json").write_text("{")
        for _ in range(3):
            with self.assertRaises(ValueError):
                recados.rodar(self.pasta, self.estado, (lambda _: True, self.mandar))
        self.assertEqual(len(self.para("chief")), 1)


class AvisoDeVerdade(ComToque):
    def ao_chief(self, falhas):
        self.x.falhas.update(falhas)
        visto = marcar.selo_da_tela(self.pasta, revisar.ler(self.pasta)["posts"][0]["versoes"][-1])
        aviso = toque.tocar(
            self.pasta, {"id": "a", "versao": "1", "selo": visto, "caminho": "api", "hora": ""}, self.caminhos()
        )[1]
        return bool(recados.PEDE_O_DONO.search(aviso))

    def test_o_x_cai_depois_de_receber(self):
        self.assertTrue(self.ao_chief({"post": ["cai_depois"]}))

    def test_a_segunda_parte_e_recusada(self):
        self.assertTrue(self.ao_chief({"post": [None, (403, "no")]}))

    def test_saiu_inteiro(self):
        self.assertFalse(self.ao_chief({}))

    def test_a_internet_cai_antes_de_publicar(self):
        self.assertFalse(self.ao_chief({"imagem": ["cai"]}))


if __name__ == "__main__":
    unittest.main()
