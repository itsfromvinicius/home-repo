import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.coletor import opcoes_x, rascunhos_x

LEGADO = {"id": "1", "autor": "ana", "reply": "resposta antiga", "quote": "citação antiga"}


class Opcoes(unittest.TestCase):
    def devolver(self, versao, tipo="reply", numero="1"):
        return {"id": numero, "o_que": "devolvida", "tipo": tipo, "versao": versao}

    def test_ate_tres_por_botao_e_o_campo_antigo_espelha_a_primeira(self):
        item = opcoes_x.montar(LEGADO, {"reply": ["um", "dois", "três", "quatro"], "quote": ["só uma"]})
        self.assertEqual([o["versao"] for o in item["opcoes"]["reply"]], ["r1", "r2", "r3"])
        self.assertEqual((item["reply"], item["quote"]), ("um", "só uma"))

    def test_troca_so_a_devolvida_e_devolvida_antiga_nao_mexe_na_nova(self):
        item = opcoes_x.montar(LEGADO, {"reply": ["um", "dois", "três"], "quote": ["só uma"]})
        novo = opcoes_x.refazer(item, self.devolver("r1"), "um refeito")
        self.assertEqual([o["versao"] for o in novo["opcoes"]["reply"]], ["r4", "r2", "r3"])
        self.assertEqual(novo["opcoes"]["reply"][1:], item["opcoes"]["reply"][1:])
        self.assertEqual((novo["reply"], novo["opcoes"]["quote"]), ("um refeito", item["opcoes"]["quote"]))
        self.assertEqual(opcoes_x.refazer(novo, self.devolver("r1"), "de novo"), novo)
        self.assertEqual(opcoes_x.refazer(novo, self.devolver("r2", numero="9"), "de novo"), novo)

    def test_item_antigo_casa_pelo_mesmo_hash_da_tela(self):
        versao = hashlib.sha256(LEGADO["reply"].encode()).hexdigest()[:12]
        novo = opcoes_x.refazer(LEGADO, self.devolver(versao), "resposta nova")
        self.assertEqual(novo["opcoes"]["reply"], [{"versao": "r1", "texto": "resposta nova"}])
        self.assertEqual((novo["reply"], novo["quote"]), ("resposta nova", "citação antiga"))

    def test_nota_e_devolvida_nao_pesam_contra_o_autor(self):
        with tempfile.TemporaryDirectory() as pasta:
            toques = [self.devolver("r1"), self.devolver("r1") | {"o_que": "nota", "texto": "mais curto"}]
            linhas = "".join(json.dumps(t | {"autor": "ana"}) + "\n" for t in toques * 3)
            (Path(pasta) / "retorno.jsonl").write_text(linhas, encoding="utf-8")
            self.assertEqual(rascunhos_x._notas(Path(pasta)), {"ana": 0})
