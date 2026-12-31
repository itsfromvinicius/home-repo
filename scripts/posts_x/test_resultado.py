import json
from datetime import timedelta
from unittest.mock import patch

from scripts.posts_x import conta, fila, ideias, ideias_hoje, marcas_do_robo, rascunho_ideia, saiu
from scripts.posts_x.caminho import link
from scripts.posts_x.test_envio_ideia import ComIdeia

INTACTAS = [
    ("Copper kettles sing before the water boils", None),
    ("Paper maps still beat the phone on mountain trails", None),
    ("Night buses teach patience better than any book", None),
]
EDITADAS = [
    ("Old clocks lose a minute every rainy week", "Old clocks lose one minute every rainy week"),
    ("Basil grows faster beside the kitchen window", "Basil grows much faster beside the kitchen window"),
    ("A sharp pencil changes how you draw a house", "A sharp pencil changes the way you draw a house"),
    ("Cold bread dough tastes better the next morning", "Cold bread dough tastes far better next morning"),
]
NUNCA_ENVIADA = "Rain gauges deserve a place on every balcony"
REESCRITAS = [
    ("Lighthouses were the first status pages", "Ships read a blinking tower to know all was well"),
    ("Queues at bakeries measure a neighbourhood", NUNCA_ENVIADA),
    ("Spare keys deserve a changelog", "Nobody remembers who holds the second copy"),
]


class ResultadoDoEnvio(ComIdeia):
    def enviar(self, ideia, final, dias=1):
        self.ident = ideias.anotar(self.pasta, ideia)
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": self.ident})
        with patch.object(rascunho_ideia, "_pedir", return_value=ideia):
            rascunho_ideia.preparar(self.pasta, self.ident)
        if final:
            self.tocar_app("editar", self.visto() | {"texto": final})
        quando = self.hora + timedelta(days=dias)
        self.tocar_app("agendar", self.revisar_texto() | {"dia": f"{quando:%Y-%m-%d}", "hora": f"{quando:%H:%M}"})
        self.relogio(quando)
        self.assertEqual(self.entrada()["estado"], "publicado")
        return self.ident, self.entrada()["enviados"][0]

    def abrir(self):
        return {item["link"]: item for item in ideias_hoje.publicadas(self.pasta, {})["publicadas"]}

    def origem(self, numero):
        return self.abrir()[link(numero)]["resultado"]["ideia"]

    def medir(self, numero, marca, vistas, data="2026-01-02T00:00:00Z"):
        bruto = self.pasta.parent / "bruto"
        bruto.mkdir(exist_ok=True)
        metricas = {"visualizacoes": vistas, "curtidas": 2, "respostas": 1, "reposts": 0}
        medida = {"id": f"x:{numero}:{marca}", "fonte": "x", "texto": "", "data": data, "post": f"x:{numero}"}
        with (bruto / "x-medicoes.jsonl").open("a", encoding="utf-8") as linhas:
            linhas.write(json.dumps(medida | {"marca": marca, "idade_h": 25, "metricas": metricas}) + "\n")

    def anotar_saida(self, numero, chave, peca):
        linha = {"id": numero, "rede": "x", "conta": conta.ARROBA, "chave": chave, "peca": peca}
        with (self.pasta / saiu.ARQUIVO).open("a", encoding="utf-8") as linhas:
            linhas.write(json.dumps(linha | {"quando": "2026-01-01T10:00:00+00:00"}) + "\n")

    def marcar_robo(self, **ficha):
        (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps({"z": ficha}), encoding="utf-8")

    def test_dez_envios_apontam_para_a_ideia_de_origem_e_o_texto_nao_apontaria(self):
        ideias.anotar(self.pasta, NUNCA_ENVIADA)
        enviados = []
        for vez, (ideia, final) in enumerate(INTACTAS + EDITADAS + REESCRITAS, 1):
            enviados.append((*self.enviar(ideia, final, vez), ideia, final or ideia))
        abertos = self.abrir()
        ligados = [abertos[link(numero)]["resultado"]["ideia"] for _, numero, _, _ in enviados]
        self.assertEqual(ligados, [ideia for _, _, ideia, _ in enviados])
        caixa = ideias._ler(self.pasta)
        pelo_texto = [(ident, ideias.identidade(final)) for ident, _, _, final in enviados]
        self.assertEqual(sum(ident == outro for ident, outro in pelo_texto), 3)
        self.assertEqual(sum(ident != outro and outro in caixa for ident, outro in pelo_texto), 1)

    def test_abre_a_ideia_o_link_e_as_leituras_de_cada_idade(self):
        _, numero = self.enviar("Synthetic idea", "Final words")
        listas = [self.pasta / saiu.ARQUIVO, self.pasta / ideias.ARQUIVO]
        antes = [arquivo.read_bytes() for arquivo in listas]
        self.medir(numero, "24h", 100)
        self.medir(numero, "7d", 900, "2026-01-09T00:00:00Z")
        self.medir(numero, "7d", 700)
        self.medir(numero, "50h", 5)
        item = self.abrir()[link(numero)]
        self.assertEqual(set(item), {"texto", "link", "resultado"})
        self.assertEqual(item["resultado"]["ideia"], "Synthetic idea")
        leituras = item["resultado"]["leituras"]
        self.assertEqual([x["marca"] for x in leituras], ["24h", "7d", "30d"])
        self.assertEqual([x["metricas"] and x["metricas"]["visualizacoes"] for x in leituras], [100, 900, None])
        self.assertEqual(antes, [arquivo.read_bytes() for arquivo in listas])

    def test_sem_identificador_nao_adivinha_por_texto_nem_por_peca(self):
        self.enviar("Synthetic idea", None)
        self.anotar_saida("999", "synthetic idea", "a")
        self.assertIsNone(self.origem("999"))

    def test_envio_do_robo_liga_pelo_identificador_guardado_na_marca(self):
        ident = ideias.anotar(self.pasta, "Robot idea")
        self.anotar_saida("555", "other words", None)
        ficha = {"ideia_id": ident, "fase": "saiu", "links": [link("555")]}
        self.marcar_robo(**ficha)
        self.assertEqual(self.origem("555"), "Robot idea")
        self.marcar_robo(**ficha | {"fase": "duvida"})
        self.assertIsNone(self.origem("555"))

    def test_dois_vinculos_diferentes_para_o_mesmo_post_nao_escolhem_nenhum(self):
        _, numero = self.enviar("Synthetic idea", None)
        outra = ideias.anotar(self.pasta, "Another idea")
        self.marcar_robo(ideia_id=outra, fase="saiu", links=[link(numero)])
        self.assertIsNone(self.origem(numero))

    def test_so_liga_pelo_registro_do_que_saiu_no_x(self):
        self.anotar_saida("999", "other words", None)
        for passo, esperada in (
            ({"situacao": "saiu"}, "Synthetic idea"),
            ({"situacao": "duvida"}, None),
            ({"situacao": "tentando"}, None),
            ({"situacao": "saiu", "rede": "linkedin"}, None),
            ({"situacao": "saiu", "rede": "youtube"}, None),
        ):
            with self.subTest(passo):
                fila.gravar({"posts": [], "registro": [passo | {"id": "999", "ideia_id": self.ident}]}, self.pasta)
                self.assertEqual(self.origem("999"), esperada)

    def test_marca_sem_ideia_nao_anula_o_vinculo_do_registro(self):
        _, numero = self.enviar("Synthetic idea", None)
        self.marcar_robo(fase="saiu", links=[link(numero)])
        self.assertEqual(self.origem(numero), "Synthetic idea")

    def leituras(self, numero):
        return [x["metricas"] for x in self.abrir()[link(numero)]["resultado"]["leituras"]]

    def test_dois_posts_medidos_na_mesma_idade_mostram_cada_um_o_seu(self):
        self.anotar_saida("111", "first words", None)
        self.anotar_saida("222", "second words", None)
        for numero, no_dia, na_semana in (("111", 100, 1000), ("222", 200, 2000)):
            self.medir(numero, "24h", no_dia)
            self.medir(numero, "7d", na_semana)
        for numero, esperadas in (("111", [100, 1000, None]), ("222", [200, 2000, None])):
            with self.subTest(numero):
                self.assertEqual([m and m["visualizacoes"] for m in self.leituras(numero)], esperadas)
