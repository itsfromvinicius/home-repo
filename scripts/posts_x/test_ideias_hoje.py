import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from . import conta, ideias, ideias_hoje, outras, rascunho_ideia, revisar, saiu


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
        self.assertNotIn("publicadas", dados)
        self.assertTrue(dados["pendentes"][-1]["tem_rascunho"])
        self.assertNotIn("rascunho", dados["pendentes"][-1])

    def test_publicacoes_ordenam_antes_de_paginar_e_nao_incluem_aprovadas(self):
        self.ideia("a", "Cobre", " aprovação não é post", estado="aprovada")
        self.ideia("b", "Bambu", "Publicação sem data", estado="publicada")
        ideias._gravar(self.pasta, self.caixa)
        linhas = [
            {
                "id": str(n),
                "quando": f"2026-01-{n:02}T00:00:00+00:00",
                "rede": "x",
                "conta": conta.ARROBA,
                "chave": f"Post do telescópio {n:02}",
            }
            for n in range(1, 23)
        ]
        linhas += [linhas[1], linhas[-1] | {"conta": "perfil-inventado"}, linhas[-1] | {"id": None}]
        (self.pasta / saiu.ARQUIVO).write_text("\n".join(map(json.dumps, linhas)), encoding="utf-8")
        primeira = ideias_hoje.publicadas(self.pasta, {})
        segunda = ideias_hoje.publicadas(self.pasta, {"inicio": 20})
        self.assertEqual(primeira["total"], 23)
        self.assertEqual(
            [x["texto"] for x in primeira["publicadas"]], [f"Post do telescópio {n:02}" for n in range(22, 2, -1)]
        )
        self.assertEqual(
            [x["texto"] for x in segunda["publicadas"]],
            ["Post do telescópio 02", "Post do telescópio 01", "Publicação sem data"],
        )
        self.assertTrue(primeira["publicadas"][0]["link"].endswith("/22"))
        self.assertEqual(segunda["publicadas"][-1]["link"], "")
        aprovadas = ideias.consultar(self.pasta, {"acao": "aprovadas"})
        self.assertEqual([x["id"] for x in aprovadas["ideias"]], ["a"])

    def test_abrir_publicadas_nao_dispara_preparo(self):
        dados = outras._despachar(self.pasta, {"acao": "publicadas"})
        self.assertEqual(dados, {"publicadas": [], "total": 0})

    def test_preparo_devolve_409_com_o_aviso_do_escritor_e_a_tentativa(self):
        class Pagina:
            def _json(self, status, dados):
                return status, dados

        ident = ideias.anotar(self.pasta, "Lua azul")
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": ident})
        motivo = "Sem cota para escrever. Tente mais tarde."
        with (
            patch.object(outras, "_pedido", return_value={"acao": "preparar", "id": ident}),
            patch.object(rascunho_ideia, "_pedir", side_effect=rascunho_ideia.AvisoDoEscritor(motivo)),
        ):
            status, dados = outras._caixa(Pagina(), self.pasta, True)
        self.assertEqual(status, 409)
        (falha,) = self.ler()["falhas"]
        self.assertEqual(dados, {"falha": falha})
        self.assertEqual(falha["motivo"], motivo)
        self.assertTrue(falha["tentativa"])

    def test_com_um_escritor_ocupado_resta_uma_vaga(self):
        def conferir_vagas(*_):
            vagas = rascunho_ideia.ESCRITAS
            self.assertTrue(vagas.acquire(blocking=False))
            try:
                extra = vagas.acquire(blocking=False)
                if extra:
                    vagas.release()
                self.assertFalse(extra)
            finally:
                vagas.release()
            return "Moon"

        ident = ideias.anotar(self.pasta, "Lua")
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": ident})
        with patch.object(rascunho_ideia, "_pedir", side_effect=conferir_vagas) as pedir:
            rascunho_ideia.preparar(self.pasta, ident)
        pedir.assert_called_once()

    def test_falha_identifica_a_ideia_e_so_repete_com_o_token_atual(self):
        ident = ideias.anotar(self.pasta, "Lua azul")
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": ident})

        def tentar(repetir=None):
            return outras._despachar(self.pasta, {"acao": "preparar", "id": ident, "repetir": repetir})

        with patch.object(rascunho_ideia, "_pedir", side_effect=[OSError(), "", "Blue moon"]) as escrever:
            anterior = None
            for n in (1, 2):
                with self.assertRaises(rascunho_ideia.FalhaPreparo):
                    tentar(anterior)
                (erro,) = self.ler()["falhas"]
                self.assertEqual((erro["id"], erro["titulo"]), (ident, "Lua azul"))
                self.assertEqual(erro["motivo"], "Falha ao preparar rascunho.")
                self.assertEqual(self.ler()["preparar"], [])
                with self.assertRaises(rascunho_ideia.FalhaPreparo):
                    tentar(anterior)
                self.assertEqual(escrever.call_count, n)
                anterior = erro["tentativa"]
            tentar(anterior)
            self.assertEqual(self.ler()["falhas"], [])
            self.assertEqual(len(revisar.ler(self.pasta)["posts"]), 1)

    def test_recupera_resposta_sem_chamar_escritor_de_novo(self):
        ident = ideias.anotar(self.pasta, "Lua branca")
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": ident})
        for erro in (SystemExit, OSError):
            with self.subTest(erro=erro), patch.object(rascunho_ideia, "_pedir", return_value="First moon") as escrever:
                with patch.object(revisar, "gravar", side_effect=erro), self.assertRaises(erro):
                    rascunho_ideia.preparar(self.pasta, ident)
                if erro is SystemExit:
                    self.assertEqual(self.ler()["preparar"], [ident])
                    escrever.assert_called_once()
                else:
                    escrever.assert_not_called()
                    (falha,) = self.ler()["falhas"]
                    rascunho_ideia.preparar(self.pasta, ident, falha["tentativa"])
                    escrever.assert_not_called()
        (post,) = revisar.ler(self.pasta)["posts"]
        self.assertEqual(post["versoes"][0]["texto"], "First moon")

    def test_preparo_exige_aceite_e_preserva_cada_origem(self):
        for ident in ("b", "a", "c"):
            self.ideia(ident, "Céu")
        ideias._gravar(self.pasta, self.caixa)
        with patch.object(rascunho_ideia, "_pedir", side_effect=["Moon", "Sun", "Star"]) as escrever:
            for ident in (None, "ausente", "b"):
                with self.assertRaises(ValueError):
                    rascunho_ideia.preparar(self.pasta, ident)
            escrever.assert_not_called()
            for ident in self.caixa:
                ideias.decidir(self.pasta, {"acao": "aprovar", "id": ident})
                rascunho_ideia.preparar(self.pasta, ident)
                rascunho_ideia.preparar(self.pasta, ident)
        posts = revisar.ler(self.pasta)["posts"]
        self.assertEqual([(p["id"], p["ideia_id"]) for p in posts], [(i, i) for i in self.caixa])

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
