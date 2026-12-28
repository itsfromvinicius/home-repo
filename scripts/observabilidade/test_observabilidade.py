import datetime as dt
import json
import os
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from scripts.observabilidade import __main__ as cli
from scripts.observabilidade import comparar, contrato, fontes

CHAVE = bytes(range(32))
HORA = "2026-12-26T23:59:00-03:00"
FIM = "2026-12-27T03:01:00Z"
DIA = dt.date(2026, 12, 27)


def criar(i, etapa="tentativa", **campos):
    return contrato.evento(
        CHAVE,
        "fixture",
        i,
        etapa,
        instante=HORA,
        metricas={"pago_microusd": i},
        entrega="a" * 24,
        tentativa=contrato.opaco(CHAVE, "tentativa", i),
        **campos,
    )


class Contrato(unittest.TestCase):
    def test_somente_campos_fechados_e_utc(self):
        e = criar(1)
        self.assertEqual("2026-12-27T02:59:00.000000Z", e["utc"])
        self.assertRegex(e["id"], "^[a-f0-9]{24}$")
        for extra in [
            dict(comando="privado"),
            dict(metricas={"titulo": 1}),
            dict(metricas={"saida": True}),
            dict(metricas={"entrada": -1}),
            dict(schema=True),
            dict(papel={"nome": "privado"}),
            dict(versao="privado"),
            dict(braco="A"),
            dict(estado="livre"),
            dict(utc=HORA),
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                contrato.validar(dict(e, **extra))
        self.assertEqual([e], contrato.unicos([e, e]))
        with self.assertRaises(ValueError):
            contrato.unicos([e, dict(e, estado="falha")])
        with self.assertRaises(ValueError):
            contrato.utc("2026-12-26T12:00:00")

    def test_aceite_explicito_inclui_custo_das_falhas_sem_duplicar(self):
        eventos = [criar(1, estado="falha"), criar(3), criar(4, "merge"), criar(5, "aprovacao"), criar(6, "uso")]

        def resumo():
            return comparar.comparar(eventos, "modelo")["grupos"]["sem_cobertura"]

        self.assertIsNone(resumo()["aceitas_observadas"])
        self.assertIsNone(resumo()["custo_por_aceita"]["pago_microusd"])
        eventos.extend([criar(7, "aceita"), criar(7, "aceita")])
        self.assertEqual(4, resumo()["custo_por_aceita"]["pago_microusd"])
        self.assertEqual(1, resumo()["falhas_observadas"])
        self.assertEqual(1, resumo()["aceitas_observadas"])
        self.assertIsNone(resumo()["custo_por_aceita"]["tabela_microusd"])
        eventos.append(dict(criar(8), origem="fabrica"))
        with self.assertRaises(ValueError):
            resumo()

    def test_aceite_precisa_corresponder_a_entrega_da_tentativa(self):
        a = criar(5)
        b = dict(criar(6), entrega="b" * 24)
        cruzado = dict(criar(7, "aceita"), tentativa=a["tentativa"], entrega=b["entrega"])
        with self.assertRaisesRegex(ValueError, "entrega"):
            comparar.comparar([a, b, cruzado], "modelo")
        correto = dict(cruzado, tentativa=b["tentativa"])
        grupo = comparar.comparar([a, b, correto], "modelo")["grupos"]["sem_cobertura"]
        self.assertEqual(1, grupo["aceitas_observadas"])
        self.assertEqual(11, grupo["custo_por_aceita"]["pago_microusd"])

    def test_campos_da_fabrica_sao_opcionais_no_v1(self):
        campos = "preparo_ms api_ms chamadas contexto_inicial contexto_final contexto_pico taxa_saida_militokens_s"
        for etapa in ("exploracao", "implementacao", "revisao", "retrabalho", "atualizacao"):
            e = dict(criar(1, etapa), metricas=dict.fromkeys(campos.split()))
            self.assertEqual(e, contrato.validar(e))
        self.assertEqual({"pago_microusd": 1}, contrato.validar(criar(1))["metricas"])

    def test_vereditos_do_ciclo(self):
        revisoes = [dict(at=HORA, veredito=v) for v in ("FINDINGS", "CLEAN", "ACHADOS", "?")]
        pr = dict(pr=1, marcos=dict(merge=FIM, revisoes=revisoes), min={})
        estados = [e["estado"] for e in fontes.ciclos(CHAVE, [pr]) if e["etapa"] == "revisao"]
        self.assertEqual(["falha", "ok", "falha", "inconclusivo"], estados)

    def test_rotacao_sem_contar_duas_vezes(self):
        eventos = [
            dict(criar(i), utc=contrato.utc((DIA - dt.timedelta(days=i)).isoformat() + "T00:00:00Z"))
            for i in [0, 6, 7, 364, 365]
        ]
        dados = cli.recorte(eventos + eventos, DIA, "maquina")
        self.assertEqual(2, len(dados["eventos"]))
        self.assertEqual([1] * 4, [d["n"] for d in dados["diario"]])
        self.assertEqual(dict(n=10, sem_dado=1, mediana=4.5, p90=8), comparar.distribuicao([None, *range(10)]))


class Copia(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        raiz = Path(pasta.name)
        self.a = Namespace(copia=raiz / "copia", saida=raiz / "saida", por="maquina", ate=DIA, adicional=None)
        self.arquivo = self.a.saida / "historico.json"
        self.m = dict(
            worker="privado",
            repo="home-repo",
            tarefa="privado",
            tipo="implement",
            aberto=HORA,
            fechado=FIM,
            modelo="nao-usado",
            esforco="high",
            minutos=1,
            pr=5,
            entrada=2,
            saida=4,
            cache_lido=20,
            cache_escrito=8,
        )
        self.gravar("metricas.jsonl", self.m, self.m)
        self.gravar("events.jsonl", dict(at=HORA, kind="spawned", host="mac", worker="privado", message="privado"))

    def gravar(self, nome, *itens):
        p = self.a.copia / nome
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(i) + "\n" for i in itens), encoding="utf-8")

    def chamada(self, modelo, esforco, segundo):
        uso = dict(input=1, output=2, cacheRead=10, cacheWrite=4)
        return dict(
            id=str(segundo),
            timestamp=f"2026-12-27T03:00:0{segundo}Z",
            message=dict(role="assistant", model=modelo, thinkingLevel=esforco, usage=uso, content="privado"),
        )

    def test_troca_real_nao_atribui_tudo_ao_modelo_configurado(self):
        a = self.chamada("opus", "high", 1)
        self.gravar("sessoes/privado.jsonl", a, a, self.chamada("astra", "low", 2))
        self.gravar(
            "_log/pesado.jsonl", dict(worker="privado", at=HORA, espera_s=0, duracao_s=2, rc=1, comando="privado")
        )
        self.gravar(
            "_log/ciclo_pr.jsonl",
            dict(
                pr=5,
                marcos=dict(merge=FIM, ci_verde=HORA, revisoes=[dict(at=HORA, veredito="CLEAN")]),
                min=dict(total=1, ci=0.5, espera_rev=1),
            ),
        )
        self.gravar(
            "_placar/2026-12-26.json",
            dict(
                data="2026-12-26",
                por_conta=[dict(conta="privado", orquestrador="chief", acordadas=5, pontos_estimados=0.3)],
            ),
        )
        cli.executar(self.a)
        primeiro = self.arquivo.read_bytes()
        cli.executar(self.a)
        self.assertEqual(primeiro, self.arquivo.read_bytes())
        self.assertNotIn(b"privado", primeiro)
        self.assertNotIn(b"nao-usado", primeiro)
        if os.name == "posix":
            self.assertEqual(0o600, self.arquivo.stat().st_mode & 0o777)
        d = json.loads(primeiro)
        trechos = [e for e in d["eventos"] if e["etapa"] == "modelo"]
        self.assertEqual(["high", "low"], [e["esforco"] for e in trechos])
        self.assertNotEqual(trechos[0]["modelo"], trechos[1]["modelo"])
        etapas = {e["etapa"]: e for e in d["eventos"]}
        t = etapas["tentativa"]
        self.assertIsNone(t["modelo"])
        self.assertEqual(204, t["metricas"]["tabela_microusd"])
        self.assertIsNone(t["metricas"]["pago_microusd"])
        self.assertEqual(120000, t["metricas"]["total_ms"])
        self.assertEqual(60000, t["metricas"]["ativo_ms"])
        self.assertEqual(t["tentativa"], etapas["pesado"]["tentativa"])
        self.assertEqual("falha", etapas["pesado"]["estado"])
        self.assertEqual(300000, etapas["placar"]["metricas"]["estimativa_micropontos"])
        self.assertEqual(5, d["comparacao"]["placar_por_linha"]["chief"]["acordadas"]["mediana"])
        grupo = d["comparacao"]["grupos"][t["maquina"]]
        self.assertEqual(0, grupo["medidas"]["fila_pesado_ms"]["mediana"])
        self.assertEqual(30000, grupo["medidas"]["ci_ms"]["p90"])
        self.assertEqual(60000, grupo["medidas"]["espera_revisao_ms"]["mediana"])
        self.assertIsNone(grupo["aceitas_observadas"])

    def test_falha_na_abertura_nao_vira_execucao_gratis(self):
        self.gravar("events.jsonl", dict(kind="spawn_failed", at=FIM, worker="privado", error="privado"))
        cli.executar(self.a)
        resumo = json.loads(self.arquivo.read_bytes())["comparacao"]["grupos"]["sem_cobertura"]
        self.assertEqual(2, resumo["tentativas"])
        self.assertEqual(1, resumo["falhas_observadas"])
        self.assertEqual(1, resumo["medidas"]["total_ms"]["sem_dado"])
        self.assertIsNone(resumo["medidas"]["tabela_microusd"]["mediana"])

    def test_cobertura_das_sessoes_nao_depende_da_ordem_dos_arquivos(self):
        self.gravar("sessoes/a.jsonl")
        self.gravar("sessoes/z.jsonl")
        self.assertEqual("ausente", fontes.ler(self.a.copia, CHAVE)[1]["sessao"])
        self.gravar("sessoes/privado.jsonl", self.chamada("opus", "high", 1), self.chamada("opus", "high", 2))
        eventos, cobertura = fontes.ler(self.a.copia, CHAVE)
        self.assertIn("modelo", [e["etapa"] for e in eventos])
        self.assertEqual("ok", cobertura["sessao"])

    def test_sem_sessao_sem_modelo_efetivo_e_sem_preco(self):
        eventos, cobertura = fontes.ler(self.a.copia, CHAVE)
        self.assertEqual("ausente", cobertura["sessao"])
        self.assertIsNone(eventos[0]["modelo"])
        self.assertIsNone(eventos[0]["metricas"]["tabela_microusd"])
        self.gravar("metricas.jsonl", self.m, dict(self.m, fechado="2026-12-28T11:00:00Z"))
        eventos, cobertura = fontes.ler(self.a.copia, CHAVE)
        self.assertEqual([], eventos)
        self.assertEqual(1, cobertura["tentativas_ambiguas"])

    def test_preserva_ultima_leitura_apos_erro_ou_estouro(self):
        cli.executar(self.a)
        antes = self.arquivo.read_bytes()
        with patch.object(cli, "TETO", 100), self.assertRaises(ValueError):
            cli.executar(self.a)
        self.gravar("events.jsonl", "invalido")
        with self.assertRaisesRegex(ValueError, "erro de leitura"):
            cli.executar(self.a)
        self.assertEqual(antes, self.arquivo.read_bytes())
        self.gravar("events.jsonl", dict(kind="told"))
        cli.executar(self.a)
        self.assertEqual("ausente", json.loads(self.arquivo.read_bytes())["cobertura"]["placar"])
