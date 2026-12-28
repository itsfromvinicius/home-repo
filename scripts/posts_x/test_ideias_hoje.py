import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from . import conta, ideias, ideias_hoje, outras, saiu


class Hoje(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.caixa = {}

    def ideia(self, id, assunto, texto=None, **campos):
        self.caixa[id] = {"texto": texto or id, "assunto": assunto, "data": "2026-01-02", "dono": False} | campos

    def ler(self):
        return ideias_hoje.consultar(self.pasta, {"acao": "hoje"})

    def test_escolhe_pelo_peso_com_variedade_e_sem_repetir_o_que_ja_saiu(self):
        self.ideia("a", "Cobre", pontos=8, origens=[{"fonte": "Atlas de teste"}])
        self.ideia("a2", " cobre ", pontos=7)
        self.ideia("b", "Âmbar", "Parafusos amarelos brilham perto da janela", pontos=10)
        self.ideia("b2", "Bambu", pontos=6, fato="Três metros")
        self.ideia("c", "Prata", "Azulejos celestes esfriam paredes antigas", pontos=13)
        self.ideia("c2", "Âmbar", pontos=2, rascunho=["Ensaio inventado"])
        self.ideia("d", "Estanho", "AZULEJOS CELESTES esfriam paredes antigas", estado="aprovada")
        self.ideia("e", "Vidro", pontos=50, vencida=True)
        self.ideia("f", "Basalto", pontos=4)
        self.ideia("g", "Ardósia", pontos=3)
        ideias._gravar(self.pasta, self.caixa)
        (self.pasta / saiu.ARQUIVO).write_text(
            json.dumps(
                {
                    "id": "1",
                    "link": "https://example.invalid/1",
                    "rede": "x",
                    "conta": conta.ARROBA,
                    "chave": "Parafusos amarelos brilham junto da janela",
                }
            ),
            encoding="utf-8",
        )
        dados = self.ler()
        self.assertEqual([x["id"] for x in dados["pendentes"]], ["a", "b2", "f", "g", "c2"])
        self.assertEqual(
            [x["contexto"] for x in dados["pendentes"]],
            [
                "Origem: Atlas de teste",
                "Fato: Três metros",
                "",
                "",
                "Rascunho: Ensaio inventado",
            ],
        )
        self.assertEqual(len(dados["publicadas"]), 1)

    def test_ideias_sem_assunto_nao_disputam_a_mesma_vaga(self):
        for frase in ("Gaivota de cartolina", "Relógio de areia azul", "Escada para o telhado"):
            ideias.anotar(self.pasta, frase)
        dados = self.ler()
        self.assertEqual((dados["total"], dados["mais"]), (3, False))

    def test_so_link_publicado_nao_exclui_outro_link(self):
        self.ideia("a", "Cobre", "https://example.invalid/a", estado="publicada")
        self.ideia("b", "Prata", "https://example.invalid/b")
        ideias._gravar(self.pasta, self.caixa)
        self.assertEqual([x["id"] for x in self.ler()["pendentes"]], ["b"])

    def test_finalizado_persiste_ate_pedir_mais_ou_mudar_o_dia(self):
        for n in range(10):
            self.ideia(str(n), f"Tema {n % 5}", pontos=n)
        ideias._gravar(self.pasta, self.caixa)
        momento = datetime(2026, 1, 2, 12).astimezone()
        with patch.object(ideias_hoje, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = momento
            primeira = self.ler()
            pedir_mais = {"acao": "mais", "dia": primeira["dia"], "rodada": primeira["rodada"]}
            self.assertEqual(ideias_hoje.consultar(self.pasta, pedir_mais), primeira)
            for i in primeira["pendentes"]:
                ideias.decidir(self.pasta, {"acao": "recusar", "id": i["id"], "tentativa": str(uuid4())})
            arquivo = self.pasta / ideias.ARQUIVO
            antes = arquivo.read_bytes()
            fim = self.ler()
            self.assertEqual((fim["rodada"], fim["pendentes"], fim["mais"]), (1, [], True))
            self.assertEqual(len(fim["voltas"]), 5)
            segunda = ideias_hoje.consultar(self.pasta, pedir_mais)
            self.assertEqual(ideias_hoje.consultar(self.pasta, pedir_mais), segunda)
            self.assertEqual(segunda["rodada"], 2)
            self.assertEqual(len(segunda["pendentes"]), 5)
            relogio.now.return_value = momento.replace(day=3)
            novo_dia = self.ler()
            self.assertEqual((novo_dia["dia"], novo_dia["rodada"]), ("2026-01-03", 1))
            self.assertEqual(arquivo.read_bytes(), antes)


class Registro(unittest.TestCase):
    def test_registra_403_409_200_sem_id_texto_ou_tentativa(self):
        class Pagina:
            def _json(self, status, _):
                return status

        with tempfile.TemporaryDirectory() as pasta, self.assertLogs(outras.REGISTRO, level="INFO") as registro:
            pasta = Path(pasta)
            ident = ideias.anotar(pasta, "Farol violeta de ensaio")
            pedido = {"acao": "aprovar", "id": ident, "tentativa": str(uuid4()), "texto": "texto reservado de teste"}
            with patch.object(outras, "_pedido", return_value=pedido):
                self.assertEqual(outras._caixa(Pagina(), pasta, False), 403)
                self.assertEqual(outras._caixa(Pagina(), pasta, True), 200)
                self.assertEqual(outras._caixa(Pagina(), pasta, True), 409)
            linhas = [r.getMessage() for r in registro.records]
            for status, linha in zip((403, 200, 409), linhas, strict=True):
                self.assertRegex(linha, rf"^outras-ideias decisao=aprovar status={status} hora=\S+\+00:00$")
