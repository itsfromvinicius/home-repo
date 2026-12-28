import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.coletor import guarda, seu_dia, x, x_leitura, x_retrato
from scripts.coletor import __main__ as coletor
from scripts.coletor import test_seu_dia_pagina as dia_falso
from scripts.coletor.x_falso import XFalso, post

AGORA = datetime(2026, 3, 10, 15, 2, tzinfo=UTC)
DIA = timedelta(days=1)
HORA = timedelta(hours=1)


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.bruto = self.pasta / "bruto"

    def leitor(self, chamada, agora=AGORA):
        return x_leitura.Leitor(("42", {}), x_leitura.Caderno(self.pasta), agora, chamada)


class Coleta(Base):
    def test_le_o_total_uma_vez_por_dia_local_e_reserva_cota(self):
        perfil = Mock(return_value={"data": {"id": "42", "public_metrics": {"followers_count": 0}}})
        fim = AGORA.replace(hour=2, minute=59)
        for agora in (fim - HORA, fim, fim + timedelta(minutes=1)):
            list(self.leitor(perfil, agora).seguidores())
        self.assertEqual(perfil.call_count, 2)
        perfil.assert_called_with("https://api.x.com/2/users/me?user.fields=public_metrics", None, {})
        arquivo = self.bruto / x_leitura.SEGUIDORES
        registros = guarda.ler(arquivo)
        self.assertEqual(
            [(i["id"], i["total"]) for i in registros], [("x:seguidores:2026-03-09", 0), ("x:seguidores:2026-03-10", 0)]
        )
        self.assertEqual(arquivo.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.leitor(perfil).caderno.gasto(x_leitura.ciclo_de(AGORA)), 20)

    def test_sem_cota_nao_toca_na_api_e_sem_dado_nao_inventa_zero(self):
        perfil = Mock(return_value={"data": {"id": "42"}})
        leitor = self.leitor(perfil)
        ciclo = x_leitura.ciclo_de(AGORA)
        leitor.caderno.gastar(ciclo, x_leitura.TETO_DO_CICLO - 19)
        with self.assertRaisesRegex(RuntimeError, "não devolveu"):
            list(leitor.seguidores())
        self.assertEqual(list(leitor.seguidores()), [])
        with self.assertRaises(x_leitura.GastoAlto):
            list(self.leitor(perfil, AGORA + DIA).seguidores())
        perfil.assert_called_once()
        self.assertEqual(guarda.ler(self.bruto / x_leitura.SEGUIDORES), [])

    def test_rodada_do_x_inclui_total_e_posts_sem_notificacoes(self):
        falso = XFalso([post(1, AGORA - HORA)])
        falso.agora = AGORA
        perfil = {"data": {"id": "42", "public_metrics": {"followers_count": 7}}}
        chamar = Mock(side_effect=lambda url, *args: perfil if "/users/me?" in url else falso(url, *args))
        with patch.object(coletor, "_leitor_x", return_value=self.leitor(chamar)):
            self.assertTrue(coletor._coletar_fonte("x", self.bruto / "x.jsonl", AGORA.date() - DIA))
        self.assertEqual(guarda.ler(self.bruto / x_leitura.SEGUIDORES)[0]["total"], 7)
        self.assertEqual([item["id"] for item in guarda.ler(self.bruto / "x.jsonl")], ["x:1"])
        self.assertEqual(falso.enderecos, ["/2/users/42/tweets", "/2/users/42/mentions"])

    def test_timeout_do_perfil_nao_repete_cobranca_nem_impede_posts(self):
        falso = XFalso([post(1, AGORA - HORA)])
        perfil = Mock(side_effect=TimeoutError)

        def chamar(url, *args):
            return perfil(url, *args) if "/users/me?" in url else falso(url, *args)

        for agora in (AGORA, AGORA + HORA):
            falso.agora = agora
            with patch.object(coletor, "_leitor_x", return_value=self.leitor(chamar, agora)):
                coletor._coletar_fonte("x", self.bruto / "x.jsonl", AGORA.date() - DIA)
        self.assertEqual(perfil.call_count, 1)
        self.assertEqual(self.leitor(chamar).caderno.gasto(x_leitura.ciclo_de(AGORA)) - falso.lidos, 10)
        self.assertEqual(guarda.ler(self.bruto / x_leitura.SEGUIDORES), [])
        self.assertEqual([item["id"] for item in guarda.ler(self.bruto / "x.jsonl")], ["x:1"])

    def test_janela_uma_hora_faz_uma_leitura_e_nao_escreve_outros_marcos(self):
        hora = AGORA.replace(minute=0)
        falso = XFalso([post(1, hora - 2 * HORA), post(2, hora - HORA), post(3, hora - 3 * HORA)])
        falso.agora = AGORA
        for _ in range(2):
            x_leitura.medir_uma_hora(self.leitor(falso))
        [medida] = guarda.ler(self.bruto / "x-medicoes.jsonl")
        self.assertEqual((medida["post"], medida["marca"], medida["idade_h"]), ("x:1", "1h", 2))
        self.assertEqual(falso.enderecos, ["/2/users/42/tweets"])
        self.assertIn("non_public_metrics", falso.pedidos[0]["post.fields"])
        self.assertFalse((self.bruto / x_leitura.SEGUIDORES).exists())

    def test_video_vem_da_midia_e_reply_da_referencia_mesmo_sem_arroba(self):
        reply = post(
            2,
            AGORA - 2 * HORA,
            author_id="42",
            in_reply_to_user_id="31",
            referenced_tweets=[{"type": "replied_to"}],
            attachments={"media_keys": ["7_falso"]},
        )
        chamar = XFalso([reply])
        chamar.agora = AGORA

        def incluir(*args):
            return chamar(*args) | {"includes": {"media": [{"media_key": "7_falso", "type": "video"}]}}

        x_leitura.medir_uma_hora(self.leitor(incluir))
        [lido] = guarda.ler(self.bruto / "x.jsonl")
        self.assertEqual((lido["tipo_retrato"], lido["video"]), ("resposta", True))
        self.assertEqual(x.registro(reply | {"in_reply_to_user_id": "42"})["tipo_retrato"], "fio")
        self.assertEqual(x.registro(reply | {"referenced_tweets": [{"type": "quoted"}]})["tipo_retrato"], "citacao")
        self.assertEqual(chamar.pedidos[0]["expansions"], "attachments.media_keys")


def semear(pasta):
    bruto = pasta / "bruto"
    agora = AGORA - timedelta(minutes=2)
    seguidores = [
        {"id": f"total{i}", "fonte": "x", "texto": "", "data": x.hora(agora - i * DIA), "total": total}
        for i, total in ((0, 120), (1, 118), (7, 111))
    ]
    guarda.acrescentar(bruto / x_leitura.SEGUIDORES, seguidores)
    textos = (
        "E se a fila ficasse mais simples? #Fila",
        "O vídeo mostra uma saída.",
        "A primeira tentativa.",
        "1. Comece pequeno.",
        "Uma resposta curta.",
        "Uma ideia nova.",
    )
    extras = ({}, {"video": True}, {}, {"conversation_id": "3"}, {"conversation_id": "14"}, {})
    posts, medidas = [], []
    for i, (texto, extra, cliques) in enumerate(zip(textos, extras, (4, 9, 2, 1, None, 0)), 1):
        quando = agora - DIA + timedelta(minutes=10) if i == 6 else agora - DIA - timedelta(minutes=10 * i)
        item = post(i, quando, "@ficticio " + texto if i == 5 else texto, **extra)
        numeros = {"impression_count": i * 10, "like_count": 0, "reply_count": 0, "repost_count": 0}
        if cliques is not None:
            numeros["user_profile_clicks"] = cliques
        medir = item | {"public_metrics": numeros}
        posts.append(x.registro(item))
        marca = "7d" if i == 6 else "24h"
        medidas.append(x.medicao(medir, marca, agora + (6 * DIA + HORA if i == 6 else timedelta(0))))
    guarda.acrescentar(bruto / "x.jsonl", posts)
    guarda.acrescentar(bruto / "x-medicoes.jsonl", medidas)
    aviso = {
        "id": "aviso-falso",
        "data": x.hora(agora - DIA + timedelta(minutes=20)),
        "tipo": "seguidor",
        "autor": "pessoa_ficticia",
    }
    avisos = (
        aviso,
        aviso,
        aviso | {"id": "outra-notificacao", "tipo": "curtida"},
        aviso | {"id": "resposta-falsa", "tipo": "resposta"},
        aviso | {"id": "fora-do-periodo", "data": x.hora(agora - DIA)},
    )
    guarda.trocar(bruto / x_retrato.SININHO, "\n".join(json.dumps(item) for item in avisos))
    guarda.trocar(
        pasta / "x-rotulos.json", json.dumps({"x:2": {"assunto": "Vídeo de teste", "abertura": "Demonstração"}})
    )
    return x_retrato.retrato(pasta, AGORA.date())


class Retrato(Base):
    def _html(self):
        pasta = self.pasta / "seu-dia"
        with (
            patch.object(seu_dia, "_resumo", return_value=dia_falso.CHEIO["resumo"]),
            patch.object(seu_dia, "mescladas", return_value=[]),
            patch.object(seu_dia, "rodape", return_value=[]),
            patch.object(seu_dia, "contar_whatsapp", return_value=None),
            patch.object(seu_dia, "_ler", return_value={}),
        ):
            dados = seu_dia.montar(pasta, AGORA.date(), AGORA.date(), AGORA)
        seu_dia.gravar(pasta, AGORA.date(), dados)
        _, _, corpo = dia_falso.seu_dia_pagina.responder(pasta, AGORA)
        return corpo.decode()

    def test_aviso_mostra_horario_individual_e_posts_mesmo_sem_saldo(self):
        semear(self.pasta)
        (self.bruto / x_leitura.SEGUIDORES).unlink()
        agora = AGORA.replace(hour=13, minute=0)
        avisos = [dict(id=str(n), tipo="seguidor", data=x.hora(agora + timedelta(minutes=n))) for n in (7, 25)]
        guarda.trocar(self.bruto / x_retrato.SININHO, "\n".join(map(json.dumps, avisos)))
        guarda.acrescentar(self.bruto / "x.jsonl", [x.registro(post(30, agora, "Rascunho de demonstração."))])
        html = self._html()
        for esperado in (
            "10:07",
            "10:25",
            "Rascunho de demonstração.",
            "saldo pela API: sem leitura",
            "coincidência, não prova",
        ):
            self.assertIn(esperado, html)

    def test_sininho_ilegivel_nao_derruba_a_pagina_nem_vira_zero(self):
        semear(self.pasta)
        for ilegivel in (b'{"tipo":', b"\xff"):
            with self.subTest(ilegivel=ilegivel):
                (self.bruto / x_retrato.SININHO).write_bytes(ilegivel)
                html = self._html()
                self.assertIn("16 (4/5 posts)", html)
                self.assertIn("Sininho: sem leitura", html)
                self.assertNotIn("avisos individuais: 0", html)

    def test_catalogo_preserva_o_formato_do_ranking_e_retrato_usa_referencia(self):
        item = post(
            31,
            AGORA - DIA,
            "Resposta de demonstração.",
            conversa=30,
            author_id="42",
            in_reply_to_user_id="31",
            referenced_tweets=[{"type": "replied_to"}],
        )
        numeros = {"impression_count": 11, "like_count": 0, "reply_count": 0, "repost_count": 0}
        registro = x.registro(item)
        medida = x.medicao(item | {"public_metrics": numeros}, "24h", AGORA)
        guarda.acrescentar(self.bruto / "x.jsonl", [registro])
        guarda.acrescentar(self.bruto / "x-medicoes.jsonl", [medida])
        [ficha] = x.catalogo([registro], [medida], lambda texto: texto)
        self.assertEqual(ficha["formato"], "fio")
        retrato = x_retrato.retrato(self.pasta, AGORA.date())
        self.assertEqual(retrato["dia"]["reply"]["total"], 11)
        self.assertEqual([grupo["grupo"] for grupo in retrato["semana"]["Tipo"]], ["Reply"])

    def test_medicoes_do_dia_amostra_semanal_e_coincidencia_sem_nomes(self):
        retrato = semear(self.pasta)
        self.assertEqual(retrato["seguidores"], {"hoje": 120, "dia": 2, "semana": 9, "hora": "12:00"})
        dia = retrato["dia"]
        self.assertEqual(dia["perfil"], {"total": 16, "medidos": 4, "casos": 5})
        self.assertEqual([dia[tipo]["total"] for tipo in ("reply", "fora")], [50, 100])
        self.assertEqual([item["cliques"] for item in dia["top"]], [9, 4, 2])
        semana = retrato["semana"]
        self.assertEqual(
            [(g["grupo"], g["casos"], g["pista"]) for g in semana["Tipo"]],
            [("Fio", 2, True), ("Post", 1, True), ("Reply", 1, True), ("Vídeo", 1, True)],
        )
        for nome, grupo in (
            ("Tamanho", "Até 80"),
            ("Assunto", "#fila"),
            ("Assunto", "Vídeo de teste"),
            ("Hora", "11h"),
            ("Abertura", "Pergunta"),
            ("Abertura", "Lista"),
            ("Abertura", "Demonstração"),
        ):
            self.assertIn(grupo, [item["grupo"] for item in semana[nome]])
        janela = retrato["coincidencias"]
        self.assertEqual((janela["liquido"], janela["avisos"]), (2, 1))
        self.assertEqual(janela["horas"][0]["posts"][0]["texto"], "Uma ideia nova.")
        self.assertNotIn("pessoa_ficticia", json.dumps(retrato, ensure_ascii=False))

    def test_sem_leitura_nao_vira_zero_nem_reaproveita_total_velho(self):
        semear(self.pasta)
        amanha = x_retrato.retrato(self.pasta, (AGORA + DIA).date())
        self.assertIsNone(amanha["seguidores"]["hoje"])
        self.assertIsNone(amanha["dia"]["perfil"]["total"])
        self.assertIsNone(amanha["coincidencias"]["liquido"])
        self.assertEqual(amanha["coincidencias"]["horas"], [])
        self.assertEqual(len(amanha["semana"]["Tipo"]), 4)

    def test_o_seu_dia_monta_e_entrega_o_retrato_no_mesmo_html(self):
        esperado = semear(self.pasta)
        with (
            patch.object(seu_dia, "_resumo", return_value=dia_falso.CHEIO["resumo"]),
            patch.object(seu_dia, "mescladas", return_value=[]),
            patch.object(seu_dia, "rodape", return_value=[]),
            patch.object(seu_dia, "contar_whatsapp", return_value=None),
            patch.object(seu_dia, "_ler", return_value={}),
        ):
            dados = seu_dia.montar(self.pasta / "seu-dia", AGORA.date(), AGORA.date(), AGORA)
        self.assertEqual(dados["rastreio_x"], esperado)
        dia = self.pasta / "seu-dia"
        seu_dia.gravar(dia, AGORA.date(), dados)
        _, _, corpo = dia_falso.seu_dia_pagina.responder(dia, AGORA)
        html = corpo.decode()
        for trecho in (
            "Seguidores hoje:</b> 120",
            "+9",
            "16 (4/5 posts)",
            "reply 50",
            "fora de reply 100",
            "Retrato dos 7 dias",
            "2 casos · pista",
            "coincidência, não prova",
            "avisos individuais",
        ):
            self.assertIn(trecho, html)
