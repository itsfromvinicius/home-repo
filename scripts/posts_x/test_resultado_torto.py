import json
import tempfile
import unittest
from pathlib import Path

from scripts.posts_x import conta, ideias, ideias_hoje, marcas_do_robo, resultado, saiu

BOA = {"visualizacoes": 5, "curtidas": 0}


class ResultadoComDadoTorto(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name) / "posts"
        self.pasta.mkdir()
        (self.pasta.parent / "bruto").mkdir()
        saidas = [
            {
                "id": numero,
                "rede": "x",
                "conta": conta.ARROBA,
                "chave": f"post {numero}",
                "quando": "2026-01-01T10:00:00Z",
            }
            for numero in ("111", "222")
        ]
        (self.pasta / saiu.ARQUIVO).write_text("".join(json.dumps(s) + "\n" for s in saidas), encoding="utf-8")
        self.ident = ideias.anotar(self.pasta, "Synthetic idea")
        self.linha = {"id": "111", "situacao": "saiu", "ideia_id": self.ident}
        self.ficha = {"fase": "saiu", "ideia_id": self.ident, "links": ["https://x.com/a/status/111"]}

    def fila(self, dados):
        (self.pasta / "fila.json").write_text(json.dumps(dados), encoding="utf-8")

    def marcas(self, dados):
        (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps(dados), encoding="utf-8")

    def medicoes(self, *trocas):
        base = {"fonte": "x", "texto": "", "data": "2026-01-02T00:00:00Z", "post": "x:111", "marca": "24h"}
        linhas = [json.dumps(base | {"id": f"m{i}", "metricas": BOA} | troca) for i, troca in enumerate(trocas)]
        (self.pasta.parent / resultado.MEDICOES).write_text("\n".join(linhas) + "\n", encoding="utf-8")

    def resultados(self):
        itens = ideias_hoje.publicadas(self.pasta, {})["publicadas"]
        self.assertEqual([item["texto"] for item in itens], ["post 111", "post 222"])
        return [item["resultado"] for item in itens]

    def origens(self):
        return [item["ideia"] for item in self.resultados()]

    def do_dia(self):
        return self.resultados()[0]["leituras"][0]["metricas"]

    def test_linha_torta_da_fila_e_pulada_sozinha(self):
        outra = self.linha | {"id": "222"}
        for nome, torta in {
            "nula": None,
            "texto": "x",
            "lista": [],
            "numero": 7,
            "ideia em lista": outra | {"ideia_id": ["a"]},
            "ideia em objeto": outra | {"ideia_id": {"a": 1}},
            "id em lista": outra | {"id": ["222"]},
        }.items():
            with self.subTest(nome):
                self.fila({"registro": [torta, self.linha]})
                self.assertEqual(self.origens(), ["Synthetic idea", None])

    def test_ficha_torta_do_robo_e_pulada_sozinha(self):
        outra = self.ficha | {"links": ["https://x.com/a/status/222"]}
        for nome, torta in {
            "nula": None,
            "texto": "x",
            "lista": [],
            "sem fase": {nome: valor for nome, valor in outra.items() if nome != "fase"},
            "fase nula": outra | {"fase": None},
            "links nulo": outra | {"links": None},
            "links em numero": outra | {"links": 7},
            "links com nulo": outra | {"links": [None]},
            "ideia em lista": outra | {"ideia_id": ["a"]},
        }.items():
            with self.subTest(nome):
                self.marcas({"a": torta, "z": self.ficha})
                self.assertEqual(self.origens(), ["Synthetic idea", None])

    def test_link_torto_nao_leva_junto_o_link_bom_da_mesma_ficha(self):
        self.marcas({"z": self.ficha | {"links": [None, *self.ficha["links"]]}})
        self.assertEqual(self.origens(), ["Synthetic idea", None])

    def test_medicao_torta_e_pulada_e_a_boa_continua(self):
        depois = {"data": "2026-01-03T00:00:00Z"}
        for nome, torta in {
            "metricas em texto": {"metricas": "abc"},
            "metricas em numero": {"metricas": 7},
            "metricas em lista": {"metricas": ["curtidas"]},
            "metricas nulas": {"metricas": None},
            "marca em lista": {"marca": ["24h"]},
            "post em lista": {"post": ["x:111"]},
        }.items():
            with self.subTest(nome):
                self.medicoes({}, depois | torta)
                self.assertEqual(self.do_dia(), BOA)
                self.medicoes(torta)
                self.assertIsNone(self.do_dia())

    def test_metrica_que_nao_e_numero_sai_nula_e_o_zero_continua_zero(self):
        for nome, valor in {"nula": None, "texto": "5", "nan": float("nan"), "booleana": True, "lista": [5]}.items():
            with self.subTest(nome):
                self.medicoes({"metricas": BOA | {"visualizacoes": valor}})
                self.assertEqual(self.do_dia(), {"visualizacoes": None, "curtidas": 0})

    def test_fila_ou_marcas_inteiras_ilegiveis_deixam_so_o_resultado_indisponivel(self):
        inteiras = {"json quebrado": b"{", "lista": b"[]", "nulo": b"null", "fora do utf-8": b"\xff"}
        casos = [
            (nome, arquivo, dado) for nome, dado in inteiras.items() for arquivo in ("fila.json", marcas_do_robo.ESTADO)
        ]
        casos += [
            ("registro nulo", "fila.json", b'{"registro": null}'),
            ("registro objeto", "fila.json", b'{"registro": {}}'),
        ]
        for nome, arquivo, dado in casos:
            with self.subTest(nome, arquivo=arquivo):
                self.fila({"registro": [self.linha]})
                self.marcas({"z": self.ficha})
                self.assertEqual(self.origens(), ["Synthetic idea", None])
                (self.pasta / arquivo).write_bytes(dado)
                self.assertEqual(self.resultados(), [None, None])

    def test_ideia_vazia_na_marca_nao_anula_o_vinculo_da_fila(self):
        self.fila({"registro": [self.linha]})
        self.marcas({"z": self.ficha | {"ideia_id": ""}})
        self.assertEqual(self.origens(), ["Synthetic idea", None])

    def test_arquivo_que_o_sistema_nao_abre_deixa_o_resultado_indisponivel(self):
        for arquivo in ("fila.json", marcas_do_robo.ESTADO):
            with self.subTest(arquivo):
                (self.pasta / arquivo).mkdir()
                self.assertEqual(self.resultados(), [None, None])
                (self.pasta / arquivo).rmdir()

    def test_sem_fila_nem_marcas_so_nao_ha_ideia(self):
        self.assertEqual(self.origens(), [None, None])
