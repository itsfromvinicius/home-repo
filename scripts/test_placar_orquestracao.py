import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import placar_orquestracao as placar

DATA = dt.date(2026, 12, 26)
AGORA = "2026-12-27T02:59:59Z"


class Placar(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.estado = self.raiz / "state/crew"
        self.sessoes = self.raiz / "sessoes"
        self.chief = self.sessoes / ("--" + self.raiz.resolve().as_posix().strip("/").replace("/", "-") + "--")
        self.escrever(self.raiz / "avisos.json", {"frentes": {"frente": []}})

    def escrever(self, arquivo, *itens):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text("".join(json.dumps(i) + "\n" for i in itens), encoding="utf-8")

    def chamada(self, chave, conta, marca=AGORA, modelo="claude-opus"):
        m = dict(
            role="assistant",
            provider="teste",
            accountId=conta,
            model=modelo,
            usage=dict(input=100, cacheRead=1000, cacheWrite=200, output=80),
        )
        return dict(timestamp=marca, id=chave, message=m)

    def rodar(self):
        with patch(
            "sys.argv", ["placar", "--raiz", str(self.raiz), "--sessoes", str(self.sessoes), "--dia", str(DATA)]
        ):
            placar.main()
        arquivo = self.estado / "_placar/2026-12-26.json"
        if os.name == "posix":
            self.assertEqual(0o600, arquivo.stat().st_mode & 0o777)
        texto = arquivo.read_text(encoding="utf-8")
        self.assertNotIn("privada", texto)
        return json.loads(texto)

    def test_teto_unico_e_uma_acordada_por_lote_sem_recontar_copia(self):
        acordar = dict(message=dict(role="user"))
        lote = [
            acordar,
            dict(type="custom_message"),
            self.chamada("1", "privada"),
            self.chamada("2", "privada"),
            acordar,
            self.chamada("3", "outra", modelo="claude-sonnet"),
        ]
        for arquivo in ("1_chief.jsonl", "2_chief.jsonl"):
            self.escrever(self.chief / arquivo, *lote)
        self.escrever(self.sessoes / "ensaio/3_chief.jsonl", acordar, self.chamada("5", "privada"))
        self.escrever(self.sessoes / "a/1_frente-2.jsonl", acordar, self.chamada("4", "privada"))
        self.escrever(self.sessoes / "a/1_worker.jsonl", *lote)
        p = self.rodar()
        self.assertEqual((3, 3 / 7), (p["teto_semanal_conjunto"], p["referencia_diaria"]))
        self.assertEqual(3, len(p["por_conta"]))
        self.assertEqual(2, len({r["conta"] for r in p["por_conta"]}))
        self.assertEqual(3, p["dia"]["acordadas"])
        self.assertEqual(1840, p["dia"]["tokens_por_acordada"])
        self.assertEqual(0.000365, p["ultimos_sete_dias"]["pontos_estimados"])

    def test_mesma_chave_em_contas_distintas_so_deduplica_a_copia(self):
        for i, conta in enumerate(("privada-1", "privada-2", "privada-1")):
            chamada = self.chamada("mesma", conta, modelo="gpt")
            chamada["message"]["provider"] = "openai"
            self.escrever(self.chief / f"{i}_chief.jsonl", dict(message=dict(role="user")), chamada)
        p = self.rodar()
        self.assertEqual(2, len({r["conta"] for r in p["por_conta"]}))
        self.assertEqual(2, p["dia"]["acordadas"])
        self.assertEqual(2, p["ultimos_sete_dias"]["chamadas_sem_preco"])
        self.assertEqual(3, p["teto_semanal_conjunto"])

    def test_descarta_provedor_fora_da_lista_e_identificador_malformado(self):
        for valor in ({"nome": "privada"}, ["privada"], "privada", None):
            with self.subTest(valor=valor):
                chamada = self.chamada("1", {"nome": "privada"})
                chamada["message"].update(provider=valor, content="privada")
                self.escrever(self.chief / "1_chief.jsonl", chamada)
                self.assertEqual("desconhecido: não identificada", self.rodar()["por_conta"][0]["conta"])
        self.assertEqual("claude-bridge: não identificada", placar.conta({"provider": "claude-bridge"}))

    def test_sete_dias_civis_em_fortaleza_e_preco_desconhecido(self):
        marcas = ["2026-12-20T02:59:59Z", "2026-12-20T03:00:00Z", AGORA, "2026-12-27T03:00:00Z"]
        itens = [self.chamada(str(i), None, marca, "gpt") for i, marca in enumerate(marcas)]
        self.escrever(self.chief / "1_chief.jsonl", *itens)
        p = self.rodar()
        self.assertEqual(2, p["ultimos_sete_dias"]["chamadas_sem_preco"])
        self.assertEqual(1, p["dia"]["chamadas_sem_preco"])
        self.assertIsNone(p["dia"]["pontos_estimados"])
        self.assertIsNone(p["dia"]["tokens_por_acordada"])
        self.assertIn("não identificada", p["por_conta"][0]["conta"])

    def test_falta_de_dados_nao_e_zero(self):
        p = self.rodar()
        self.assertIsNone(p["dia"])
        self.assertIsNone(p["ultimos_sete_dias"])
        self.assertEqual(["chief", "frente"], p["sem_registro_na_semana"])
        self.assertTrue(p["operacao"]["erros"])
        for k, valor in p["operacao"].items():
            if k != "erros":
                self.assertIsNone(valor)
        self.assertEqual((None, None), placar.custo({"usage": {"input": 1}}))

    def test_triagens_e_intervencoes_nao_classifica_toda_nota_como_evitavel(self):
        eventos = dict(kind="pr_ready_review", repo="r", number=1, head="a", at=AGORA)
        self.escrever(self.estado / "events.jsonl", eventos, eventos, dict(eventos, kind="told"))
        self.escrever(self.estado / "_log/ciclo_pr.jsonl", *[dict(pr=i, marcos=dict(merge=AGORA)) for i in [1, 1, 2]])
        self.escrever(self.estado / "decisions.jsonl", dict(id="d", para="dono", tipo="gasto"))
        self.escrever(
            self.estado / "_mesa/respostas-do-dono.jsonl", dict(evento="a", decisao="d", tipo="resposta", hora=AGORA)
        )
        nota = dict(evento="b", tipo="nota", hora=AGORA)
        self.escrever(self.estado / "_mesa/barra-do-dono.jsonl", nota, dict(nota, vez=2, evitavel=True))
        self.assertEqual(
            dict(
                prs_entregues=2,
                triagens_de_pr_sem_modelo=1,
                intervencoes_observadas=3,
                por_entrega=1.5,
                aprovacoes_necessarias=1,
                recados_evitaveis=1,
                sem_classificacao=1,
                erros=[],
            ),
            self.rodar()["operacao"],
        )
