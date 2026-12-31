import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import responder

AGORA = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
LINK = "https://x.com/perfil_teste/status/90"
MOTIVO = {"motivo": "Tem um dado do próprio teste", "fonte": LINK, "tipo": "reply"}
BASE = {
    "publicado_em": AGORA.isoformat(),
    "autor": "exemplo",
    "quote": "Outro texto",
    "reply": "Um dado do meu teste",
}


def _meu(numero, fonte, link):
    return {"id": numero, "fonte": fonte, "data": AGORA.isoformat(), "texto": "Teste sintético", "link": link}


def _dados(fichas, posts=(), toques=(), estragar=lambda registro: None):
    itens = [
        BASE
        | {"id": str(n), "link": f"https://x.com/exemplo/status/{n}"}
        | ({} if ficha is None else {"contribuicao": ficha})
        for n, ficha in enumerate(fichas, 1)
    ]
    meus = [_meu("90", "x-meu", LINK), *posts]
    with tempfile.TemporaryDirectory() as t, patch.object(responder.marcar, "agora_no_fuso", return_value=AGORA):
        pasta = Path(t) / "robo-coleta"
        (pasta / "rascunhos").mkdir(parents=True)
        (pasta / "rascunhos/2026-12-30.json").write_text(json.dumps({"sininho": itens}), encoding="utf-8")
        for nome, linhas in (("meus-posts.jsonl", meus), ("retorno.jsonl", toques)):
            (pasta / nome).write_text("".join(json.dumps(linha) + "\n" for linha in linhas), encoding="utf-8")
        estragar(pasta / "meus-posts.jsonl")
        return responder.dados(Path(t) / "posts")["itens"]


def _promovidos(dados):
    return {item["id"]: item["contribuicao"] for item in dados if "contribuicao" in item}


class Contribuicao(unittest.TestCase):
    def test_so_destaca_contribuicao_com_fonte_propria_confirmada_e_rascunho_presente(self):
        fichas = [
            MOTIVO,
            MOTIVO | {"fonte": "https://x.com/exemplo/status/80"},
            MOTIVO | {"tipo": "outro"},
            MOTIVO,
        ]
        toque = {"id": "4", "o_que": "usei", "tipo": "reply", "texto": "Outra resposta"}
        dados = _dados(fichas, toques=[toque])
        self.assertEqual(len(dados), 4)
        self.assertEqual(_promovidos(dados), {"1": MOTIVO["motivo"]})

    def test_fonte_so_vale_quando_o_registro_e_de_post_proprio(self):
        outros = [f"https://x.com/perfil_teste/status/{n}" for n in (91, 92)] + ["https://exemplo.test/93"]
        posts = [_meu("91", "x-a", outros[0]), _meu("92", "x-z", outros[1]), _meu("93", "x-meu", outros[2])]
        dados = _dados([MOTIVO | {"fonte": link} for link in outros], posts=posts)
        self.assertEqual(len(dados), 3)
        self.assertEqual(_promovidos(dados), {})

    def test_rascunho_vazio_ou_so_com_espacos_nao_vira_destaque(self):
        for reply in ("", "   "):
            with self.subTest(repr(reply)), patch.dict(BASE, reply=reply):
                dados = _dados([MOTIVO, MOTIVO | {"tipo": "quote"}])
                self.assertEqual(_promovidos(dados), {"2": MOTIVO["motivo"]})

    def test_motivo_vale_de_um_ate_120_caracteres(self):
        fichas = [MOTIVO | {"motivo": texto} for texto in ("a", "b" * 120, "c" * 121, "  ")]
        self.assertEqual(_promovidos(_dados(fichas)), {"1": "a", "2": "b" * 120})

    def test_ficha_malformada_ou_ausente_nao_derruba_a_fila(self):
        fichas = [None, "texto solto", MOTIVO | {"motivo": 5}, MOTIVO | {"fonte": [LINK]}, MOTIVO]
        dados = _dados(fichas)
        self.assertEqual(len(dados), 5)
        self.assertEqual(_promovidos(dados), {"5": MOTIVO["motivo"]})

    def test_registro_ilegivel_ou_malformado_vira_zero_destaques_sem_perder_a_fila(self):
        def pasta_no_lugar(registro):
            registro.unlink()
            registro.mkdir()

        def data_que_estoura(registro):
            linha = _meu("91", "x-meu", LINK) | {"data": "0001-01-01T00:00:00+23:00"}
            registro.write_text(json.dumps(linha) + "\n", encoding="utf-8")

        def aninhado_demais(registro):
            registro.write_text("[" * 200_000, encoding="utf-8")

        for estragar in (pasta_no_lugar, data_que_estoura, aninhado_demais):
            with self.subTest(estragar.__name__):
                dados = _dados([MOTIVO, None], estragar=estragar)
                self.assertEqual({item["id"] for item in dados}, {"1", "2"})
                self.assertEqual(_promovidos(dados), {})

    def test_registro_sem_permissao_de_leitura_vira_zero_destaques(self):
        with patch.object(responder.responder_contribuicao.guarda, "ler", side_effect=PermissionError) as ler:
            dados = _dados([MOTIVO])
        ler.assert_called_once()
        self.assertEqual([item["id"] for item in dados], ["1"])
        self.assertEqual(_promovidos(dados), {})
