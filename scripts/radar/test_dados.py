import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest import mock

from scripts.radar import dados, radar
from scripts.radar.__main__ import principal
from scripts.radar.test_radar import AGORA, Rede


def placar(nota=21.5):
    linhas = [
        {"date": "2029-01-03", "name": "Sistema B", "folder": "envio-b", "resolved": nota},
        {"date": "2029-01-01", "name": "Sistema A", "folder": "envio-a", "resolved": 0},
        {"date": "2030-01-01", "name": "Sem nota numérica", "folder": "sem-nota", "resolved": "99"},
    ]
    return json.dumps({"leaderboards": [{"name": "Lite", "results": linhas}, {"name": "Verified", "results": linhas}]})


def tarifas(entrada=1.5):
    return f"""## Model pricing
{dados.CABECALHO}
| --- | --- | --- | --- | --- | --- |
| Claude Inventado A | ${entrada} / MTok | $90 / MTok | $91 / MTok | $92 / MTok | $8 / MTok |
| Claude Inventado B ([restrito](https://exemplo.test)) | $2 / MTok | — | — | — | $9 / MTok |
| Claude Sem preço | sob consulta | — | — | — | — |

## Outra tabela
{dados.CABECALHO}
| Claude Fora | $5 / MTok | — | — | — | $10 / MTok |
"""


class VisitaDados(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.rede = Rede({dados.SWE.url: placar(), dados.CLAUDE.url: tarifas()})

    def visitar(self, dias=0):
        return radar.visitar_dados(self.pasta, agora=AGORA + timedelta(days=dias), baixar=self.rede)

    def test_lista_antiga_com_dois_assuntos_e_sem_ideias_ou_leitura_do_x(self):
        with mock.patch.object(radar, "_do_x", side_effect=AssertionError("não lê X")):
            self.assertEqual(self.visitar(), {"dados": 2, "erros": {}})
        preco, swe = dados.lista(self.pasta)
        self.assertEqual(swe["data"], "2029-01-03")
        self.assertEqual(swe["periodo"], "Submissões de 2029-01-01 a 2029-01-03")
        self.assertEqual([p["resolvidas_pct"] for p in swe["pontos"]], [0, 21.5])
        self.assertEqual(preco["data"], AGORA.date().isoformat())
        self.assertEqual(
            preco["pontos"],
            [
                {"modelo": "Claude Inventado A", "entrada_usd": 1.5, "saida_usd": 8},
                {"modelo": "Claude Inventado B", "entrada_usd": 2, "saida_usd": 9},
            ],
        )
        for item, fonte in zip((preco, swe), (dados.CLAUDE, dados.SWE), strict=True):
            self.assertEqual((item["tipo"], item["para"], item["link"]), ("dado", "home-posts-novos", fonte.url))
            self.assertTrue(all(item[c] for c in ("mede", "periodo", "licenca", "ressalva")))
        self.assertEqual(set(p.name for p in self.pasta.iterdir()), {".tranca", "dados.json", "estado-dados.json"})

    def test_visita_diaria_condicional_e_sem_duplicata_mesmo_quando_reenvia(self):
        self.visitar()
        anterior = dados.lista(self.pasta)
        pedidos = self.rede.pedidos[:]
        self.assertEqual(self.visitar(dias=0.99)["dados"], 0)
        self.assertEqual(self.rede.pedidos, pedidos)
        self.assertEqual(self.visitar(dias=1)["dados"], 0)
        for fonte in dados.FONTES:
            self.assertIn((fonte.url, {"If-None-Match": "v1"}), self.rede.pedidos[len(pedidos) :])
        self.rede = Rede({dados.SWE.url: placar(), dados.CLAUDE.url: tarifas()})
        self._sem_validadores()
        self.assertEqual(self.visitar(dias=2)["dados"], 0)
        self.assertEqual(dados.lista(self.pasta), anterior)

    def _sem_validadores(self):
        arquivo = self.pasta / "estado-dados.json"
        estado = json.loads(arquivo.read_text(encoding="utf-8"))
        for fonte in estado["fontes"].values():
            fonte.pop("condicao")
        arquivo.write_text(json.dumps(estado), encoding="utf-8")

    def test_atualiza_so_assunto_mudado_e_mantem_o_que_falhou(self):
        self.visitar()
        _, swe = dados.lista(self.pasta)
        self._sem_validadores()
        self.rede = Rede({dados.SWE.url: '{"leaderboards": []}', dados.CLAUDE.url: tarifas(entrada=7)})
        self.assertEqual(
            self.visitar(dias=1), {"dados": 1, "erros": {dados.SWE.nome: "formato inesperado (ValueError)"}}
        )
        preco, swe_depois = dados.lista(self.pasta)
        self.assertEqual(swe_depois, swe)
        self.assertEqual(preco["pontos"][0]["entrada_usd"], 7)
        self.assertEqual(preco["data"], (AGORA + timedelta(days=1)).date().isoformat())

    def test_sem_pontos_comparaveis_nem_assuntos_fora_da_tabela(self):
        self.rede = Rede(
            {
                dados.SWE.url: '{"leaderboards": [{"name":"Lite","results":[]}]}',
                dados.CLAUDE.url: tarifas().replace("Model | Base input", "Model | Other input"),
            }
        )
        resultado = self.visitar()
        self.assertEqual(set(resultado["erros"]), {dados.SWE.nome, dados.CLAUDE.nome})
        self.assertEqual(dados.lista(self.pasta), [])

    def test_cli_de_consulta_nao_visita(self):
        self.visitar()
        saida = io.StringIO()
        with mock.patch.object(radar, "PASTA", self.pasta), mock.patch("sys.argv", ["radar", "dados"]):
            with mock.patch.object(radar, "visitar_dados", side_effect=AssertionError), redirect_stdout(saida):
                principal()
        self.assertEqual(json.loads(saida.getvalue()), dados.lista(self.pasta))
