import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.posts_x import responder


class Contribuicao(unittest.TestCase):
    def test_so_destaca_contribuicao_com_fonte_propria_confirmada_e_rascunho_presente(self):
        agora = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
        link = "https://x.com/perfil_teste/status/90"
        base = {"publicado_em": agora.isoformat(), "autor": "exemplo", "reply": "Um dado do meu teste"}
        motivo = {"motivo": "Tem um dado do próprio teste", "fonte": link, "tipo": "reply"}
        itens = [
            base | {"id": str(n), "link": f"https://x.com/exemplo/status/{n}", "contribuicao": c}
            for n, c in enumerate(
                [motivo, motivo | {"fonte": "https://x.com/exemplo/status/80"}, motivo | {"tipo": "quote"}, motivo], 1
            )
        ]
        meu = {"id": "90", "fonte": "x-meu", "data": agora.isoformat(), "texto": "Teste sintético", "link": link}
        with tempfile.TemporaryDirectory() as t, patch.object(responder.marcar, "agora_no_fuso", return_value=agora):
            pasta = Path(t) / "robo-coleta"
            (pasta / "rascunhos").mkdir(parents=True)
            (pasta / "rascunhos/2026-12-30.json").write_text(json.dumps({"sininho": itens}), encoding="utf-8")
            (pasta / "meus-posts.jsonl").write_text(json.dumps(meu) + "\n", encoding="utf-8")
            toque = {"id": "4", "o_que": "usei", "tipo": "reply", "texto": "Outra resposta"}
            (pasta / "retorno.jsonl").write_text(json.dumps(toque) + "\n", encoding="utf-8")
            dados = responder.dados(Path(t) / "posts")["itens"]
        self.assertEqual(len(dados), 4)
        self.assertEqual({i["id"]: i["contribuicao"] for i in dados if "contribuicao" in i}, {"1": motivo["motivo"]})
