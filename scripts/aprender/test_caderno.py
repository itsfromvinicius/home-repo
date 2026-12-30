import contextlib
import io
import json
import os
from unittest import mock

from scripts import pessoal
from scripts.aprender import caderno
from scripts.aprender.amostra import DIA, Amostra


def hora(relogio):
    return f"{DIA}T{relogio}:00+00:00"


def versao(n, texto, **mais):
    return {"n": n, "texto": texto, "imagem": ""} | mais


class Caderno(Amostra):
    def setUp(self):
        super().setUp()
        self.paes = {"id": "paes", "estado": "mudando", "versoes": [versao(1, "The oven lied"), versao(2, "Your oven lies!", resposta={"texto": "Buy a probe"})], "comentarios": []}
        self.eventos = []

    def gravar(self):
        self.escrever(self.pasta / "posts/revisar/posts.json", {"posts": [self.paes]})
        self.escrever(self.pasta / "posts/revisar/registro.jsonl", self.eventos)

    def decidir(self, relogio, acao, nota=None, numero=2):
        self.eventos.append({"quando": hora(relogio), "acao": acao, "post": "paes"})
        if nota:
            self.paes["comentarios"].append({"versao": numero, "quando": hora(relogio), "alvo": "geral", "trecho": None, "comentario": nota})
        self.gravar()
        return caderno.atualizar(self.pasta)

    def test_a_nota_entra_com_a_versao_que_ele_leu_e_a_decisao_velha_nao_muda(self):
        self.decidir("09:00", "comentar", "troca o fim", numero=1)
        self.paes["versoes"][0]["texto"] = "The oven told"
        linhas = self.decidir("10:00", "recusar")
        self.assertEqual([(l["decisao"], l["versao"], l["texto"]) for l in linhas], [("mudança", 1, "The oven lied"), ("recusou", 2, "Your oven lies!\n\nBuy a probe")])
        self.assertEqual(linhas[0]["notas"][0]["comentario"], "troca o fim")

    def test_mutante_rodar_de_novo_ou_agendar_o_que_ja_aprovou_nao_repete_a_linha(self):
        self.decidir("09:00", "aprovar")
        self.assertEqual(len(self.decidir("09:05", "agendar")), 1)
        self.assertEqual(len(caderno.atualizar(self.pasta)), 1)
        self.assertEqual(len(self.decidir("09:10", "caminho")), 1)

    def test_mutante_so_vale_o_check_que_rodou_antes_da_decisao_dele(self):
        antes = {"quando": hora("08:00"), "texto": "your oven lies", "nao": ["p-agora", "p-viveu"], "voltou": True}
        self.escrever(self.pasta / caderno.CHECKS, [antes, antes | {"quando": hora("11:00"), "nao": [], "voltou": False}])
        linha = self.decidir("09:00", "recusar")[0]
        self.assertEqual(linha["check"], {"quando": hora("08:00"), "nao": ["p-agora", "p-viveu"], "voltou": True})
        self.assertIn("voltou, 2 “não”", caderno.tabela([linha]))

    def test_mutante_leitura_perdida_fica_vazia_e_nunca_vira_zero(self):
        self.escrever(self.pasta / "posts/saiu.jsonl", [{"rede": "x", "id": "7", "quando": hora("12:00"), "chave": "your oven lies!"}])
        self.escrever(self.pasta / caderno.LEITURAS, [{"post": "7", "marca": "1h", "estado": "perdida"}, {"post": "7", "marca": "3h", "estado": "lido", "visualizacoes": 40}])
        linha = self.decidir("09:00", "agendar")[0]
        self.assertEqual((linha["no_ar"]["id"], linha["visualizacoes"]), ("7", {"1h": None, "3h": 40, "24h": None}))
        self.assertIn("| sem leitura | 40 | sem leitura |", caderno.tabela([linha]))

    def test_o_escritor_le_a_regra_viva_a_que_caiu_sai_e_o_selo_muda_com_a_decisao(self):
        self.escrever(self.pasta / caderno.REGRAS, [{"id": "a", "estado": "pista", "diz": "Fale do forno dela"}, {"id": "b", "estado": "caiu", "diz": "Feche com pergunta"}])
        self.decidir("09:00", "comentar", "asse mais o fim")
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            caderno.main(["--pasta", str(self.pasta), "--regras"])
        lido, selo = saida.getvalue(), caderno.vivas(self.pasta)[1]
        self.assertIn("- [pista] Fale do forno dela", lido)
        self.assertIn("nota dele: asse mais o fim", lido)
        self.assertNotIn("Feche com pergunta", lido)
        self.escrever(self.videos / "config.json", {caderno.CHAVE: str(self.pasta)})
        with mock.patch.dict(os.environ, {pessoal.VARIAVEL: str(self.videos)}):
            self.assertIn("lidas", caderno.conferir_leitura(f"SELO: {selo}"))
            self.decidir("10:00", "recusar")
            self.assertIn("não traz o selo", caderno.conferir_leitura(f"SELO: {selo}"))

    def test_o_check_se_anota_so_com_a_pasta_configurada(self):
        with mock.patch.dict(os.environ, {pessoal.VARIAVEL: str(self.videos)}):
            caderno.guardar_check("Your oven lies", [], False)
            self.assertFalse((self.pasta / caderno.CHECKS).exists())
            self.escrever(self.videos / "config.json", {caderno.CHAVE: str(self.pasta)})
            caderno.guardar_check("Your oven lies", ["p-agora"], False)
        arquivo = self.pasta / caderno.CHECKS
        self.assertEqual(json.loads(arquivo.read_text(encoding="utf-8"))["nao"], ["p-agora"])
        self.assertEqual(arquivo.stat().st_mode & 0o777, 0o600)

    def dizer(self, *ditas, segunda=40):
        self.escrever(self.pasta / "fuso.txt", "UTC")
        posts = [{"id": nome, "versoes": [versao(1, f"Way {nome}")], "comentarios": []} for nome, _, _ in ditas]
        self.escrever(self.pasta / "posts/revisar/posts.json", {"posts": posts})
        self.escrever(self.pasta / "posts/revisar/registro.jsonl", [{"quando": hora("08:00"), "acao": "aprovar", "post": nome} for nome, _, _ in ditas])
        self.escrever(self.pasta / "posts/saiu.jsonl", [{"rede": "x", "id": nome, "quando": quando, "chave": f"way {nome}"} for nome, quando, _ in ditas])
        medidas = [{"post": f"x:{nome}", "marca": "24h", "idade_h": idade, "metricas": {"visualizacoes": vistas}} for (nome, _, idade), vistas in zip(ditas, (40, segunda), strict=True)]
        self.escrever(self.pasta / caderno.COLETA, medidas)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            caderno.main(["--pasta", str(self.pasta), "--marcar", "forno", *(nome for nome, _, _ in ditas)])
        return saida.getvalue()

    def test_mutante_familia_so_compara_na_mesma_faixa_com_dois_dias_e_as_duas_com_24_h(self):
        casos = {
            "dele: 40 contra 40": ("2026-03-12T13:10:00+00:00", 24),
            "faixas de hora diferentes": ("2026-03-12T15:10:00+00:00", 24),
            "1 dia entre elas": ("2026-03-10T11:10:00+00:00", 24),
            "falta a leitura de 24 h": ("2026-03-12T11:10:00+00:00", 40),
        }
        for esperado, (quando, idade) in casos.items():
            with self.subTest(esperado):
                (self.pasta / caderno.CADERNO).unlink(missing_ok=True)
                self.assertIn(esperado, self.dizer(("a", hora("11:00"), 24), ("b", quando, idade)))

    def test_mutante_diferenca_menor_que_o_vaivem_dele_e_empate(self):
        ditas = (("a", hora("11:00"), 24), ("b", "2026-03-12T11:10:00+00:00", 24))
        self.assertIn("empate", self.dizer(*ditas, segunda=159))
        (self.pasta / caderno.CADERNO).unlink()
        self.assertIn("pista: 40 contra 160", self.dizer(*ditas, segunda=160))

    def test_meia_noite_conta_na_faixa_e_no_dia_da_noite_anterior(self):
        self.assertIn("1 dia entre elas", self.dizer(("a", hora("21:00"), 24), ("b", "2026-03-11T00:10:00+00:00", 24)))
