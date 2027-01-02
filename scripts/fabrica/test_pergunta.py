import json
import os
import re
import runpy
import sys
import unittest
import warnings
from pathlib import Path
from unittest import mock

from scripts.fabrica import estado, fila, laudo, pergunta
from scripts.freios import github_api
from scripts.freios.github_api import ErroDoGitHub

RELATO = "Parei antes de construir.\n\nPergunta ao dono: O aviso vai por e-mail?\nRecomendação: Não, só na issue."
HORA = "2027-01-02T10:00:00+00:00"
DEPOIS = "2027-01-02T11:00:00+00:00"
DONO = {"id": 1, "login": "dono", "type": "User"}
BOT = {"id": 2, "login": "github-actions[bot]", "type": "Bot"}


def comentario(corpo, usuario=DONO, hora=DEPOIS):
    return {"body": corpo, "user": usuario, "created_at": hora}


def da_fabrica(hora=HORA):
    return comentario(pergunta.texto([("O aviso vai por e-mail?", "Não.")], "url", "ligada"), BOT, hora)


def posta(hora=HORA):
    return {"event": "labeled", "label": {"name": "needs-a-human"}, "created_at": hora}


class GitHub:
    repositorio = "dono/repo"

    def __init__(self, marcas=("agent:in-progress",), conversa=(), eventos=(), **issue):
        dados = {"number": 7, "state": "open", "body": "Pedido", "labels": [{"name": m} for m in marcas]}
        self.issue = dados | issue
        self.conversa, self.eventos, self.escritas = list(conversa), list(eventos), []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo != "GET":
            self.escritas.append((metodo, caminho, corpo))
            return None
        if caminho.startswith("issues?"):
            return [self.issue]
        return self.issue if caminho == "issues/7" else {}

    def todas(self, caminho):
        return self.conversa if caminho.endswith("comments") else self.eventos


def ambiente(relato=RELATO, status="failure", fila_="ligada"):
    return {
        "RELATO": json.dumps(relato) if relato else "",
        "JOB_STATUS": status,
        "ISSUE_NUMBER": "7",
        "RUN_URL": "https://github.com/dono/repo/actions/runs/9",
        "FABRICA_FILA": fila_,
    }


class Levar(unittest.TestCase):
    def test_pergunta_vai_ao_dono_com_a_recomendacao(self):
        cliente, escrita = GitHub(("agent:in-progress", "fabrica:conserto")), GitHub()
        self.assertTrue(pergunta.levar(cliente, escrita, ambiente()))
        ((_, rota, corpo),) = cliente.escritas
        self.assertEqual("issues/7/comments", rota)
        self.assertIn("O aviso vai por e-mail?", corpo["body"])
        self.assertIn("**Recomendação:** Não, só na issue.", corpo["body"])
        self.assertTrue(corpo["body"].startswith(pergunta.MARCA))
        self.assertEqual(
            [
                ("POST", "issues/7/labels", {"labels": ["needs-a-human"]}),
                ("DELETE", "issues/7/labels/agent:in-progress", None),
            ],
            escrita.escritas,
        )

    def test_o_resto_segue_como_falha(self):
        fatia = "x\n<!-- tarefa-da-spec:3:" + "a" * 64 + ":1 -->"
        casos = {
            "sem relato": (GitHub(), ambiente("")),
            "relato comum": (GitHub(), ambiente("Não consegui rodar.")),
            "sem recomendação": (GitHub(), ambiente("Pergunta ao dono: Vai?")),
            "sem interrogação": (GitHub(), ambiente("Pergunta ao dono: Vai.\nRecomendação: sim")),
            "cancelada": (GitHub(), ambiente(status="cancelled")),
            "fechada": (GitHub(state="closed"), ambiente()),
            "tarefa de spec": (GitHub(body=fatia), ambiente()),
        }
        for nome, (cliente, env) in casos.items():
            with self.subTest(nome):
                self.assertFalse(pergunta.levar(cliente, cliente, env))
                self.assertEqual([], cliente.escritas)

    def test_varias_perguntas_vao_no_mesmo_comentario(self):
        dito = "Pergunta ao dono: A?\nRecomendação: um\nPergunta ao dono: B?\nRecomendação: dois"
        self.assertEqual([("A?", "um"), ("B?", "dois")], pergunta.declaracao(dito))

    def test_sem_fila_o_comentario_pede_a_etiqueta(self):
        self.assertIn("agent:implement", pergunta.texto([("A?", "um")], "url", ""))
        self.assertNotIn("agent:implement", pergunta.texto([("A?", "um")], "url", "ligada"))

    def test_seguir_a_instrucao_sem_fila_reserva_a_tarefa(self):
        dito = pergunta.texto([("A?", "um")], "url", "")
        ficou = {"agent:implement"} | ({"needs-a-human"} - set(re.findall(r"tire `([^`]+)`", dito)))
        self.assertEqual("agent:in-progress", estado.trocar(ficou, estado.ATIVA, lambda *_: None))

    def test_saida_do_comando_avisa_o_fluxo(self):
        for levou, codigo in ((True, 0), (False, 1)):
            with (
                self.subTest(levou),
                mock.patch.object(pergunta, "Cliente"),
                mock.patch.object(pergunta, "levar", return_value=levou),
                mock.patch.object(Path, "open", mock.mock_open()) as aberto,
            ):
                env = {"GITHUB_OUTPUT": "saida", "BOT_TOKEN": "b", "GH_TOKEN": "p"}
                self.assertEqual(codigo, pergunta.main(env))
                self.assertEqual(levou, mock.call("levada=sim\n") in aberto().write.call_args_list)


class Bordas(unittest.TestCase):
    def test_perguntas_e_recomendacoes_tem_de_casar(self):
        for dito in (
            "Pergunta ao dono: A?\nPergunta ao dono: B?\nRecomendação: um",
            "Pergunta ao dono: A?\nRecomendação: um\nRecomendação: dois",
        ):
            with self.subTest(dito):
                self.assertEqual([], pergunta.declaracao(dito))

    def test_so_o_valor_exato_conta(self):
        self.assertIn("agent:implement", pergunta.texto([("A?", "um")], "url", "zzz"))
        for status in ("success", "cancelled"):
            self.assertFalse(pergunta.levar(GitHub(), GitHub(), ambiente(status=status)))
        outro = comentario(da_fabrica()["body"], {"login": "zoe"})
        self.assertIsNone(pergunta.ultima([outro]))
        self.assertEqual(da_fabrica(), pergunta.ultima([da_fabrica(), comentario("outro aviso", BOT)]))
        app = comentario("ok", {"login": "dono", "type": "App"})
        self.assertTrue(pergunta.de_pessoa(app, lambda pessoa: True))

    def test_so_a_etiqueta_posta_junto_da_pergunta_conta(self):
        feita = da_fabrica()
        outros = [
            {"event": acao, "label": {"name": nome}, "created_at": DEPOIS}
            for acao, nome in (("unlabeled", "needs-a-human"), ("closed", "needs-a-human"))
        ] + [{"event": "labeled", "label": {"name": nome}, "created_at": DEPOIS} for nome in ("a", "zzz")]
        self.assertTrue(pergunta.posta_com_a_pergunta([posta(), *outros], feita))
        for hora, vale in (
            ("2027-01-02T10:02:00+00:00", True),
            ("2027-01-02T09:58:00+00:00", True),
            ("2027-01-02T10:02:01+00:00", False),
            ("2027-01-02T09:57:59+00:00", False),
        ):
            with self.subTest(hora):
                self.assertEqual(vale, pergunta.posta_com_a_pergunta([posta(hora)], feita))

    def test_issue_sem_resposta_nao_segura_as_seguintes(self):
        cliente = GitHub()
        with (
            mock.patch.object(pergunta, "paradas_com_o_dono", return_value=[{"number": 1}, {"number": 2}]),
            mock.patch.object(pergunta, "respondida", side_effect=[False, True]),
            mock.patch.object(fila, "criar_etiqueta"),
            mock.patch("builtins.print"),
        ):
            pergunta.soltar(cliente, cliente, None)
        self.assertEqual("issues/2/labels", cliente.escritas[0][1])

    def test_linha_de_comando(self):
        def rodar(*argumentos, **env):
            with (
                mock.patch.object(sys, "argv", ["pergunta", *argumentos]),
                mock.patch.dict(os.environ, env),
                mock.patch.object(github_api, "Cliente"),
                warnings.catch_warnings(),
                self.assertRaises(SystemExit) as saida,
            ):
                warnings.simplefilter("ignore", RuntimeWarning)
                runpy.run_module("scripts.fabrica.pergunta", run_name="__main__")
            return saida.exception.code

        for argumentos in ((), ("outro",), ("levar", "mais")):
            with self.subTest(argumentos):
                self.assertIn("uso:", rodar(*argumentos))
        self.assertEqual(1, rodar("levar", BOT_TOKEN="b", GH_TOKEN="p", JOB_STATUS="success"))


class Soltar(unittest.TestCase):
    def soltar(self, cliente):
        escrita = GitHub()
        with mock.patch.object(fila, "criar_etiqueta"):
            pergunta.soltar(cliente, escrita, lambda pessoa: pessoa["login"] == "dono")
        return escrita.escritas

    def parada(self, *conversa, marcas=("needs-a-human",), eventos=None):
        return GitHub(marcas, conversa=conversa, eventos=[posta()] if eventos is None else eventos)

    def test_resposta_do_dono_devolve_a_tarefa_a_fila(self):
        escritas = self.soltar(self.parada(da_fabrica(), comentario("Não manda e-mail.")))
        self.assertEqual(
            [
                ("POST", "issues/7/labels", {"labels": ["agent:queued"]}),
                ("DELETE", "issues/7/labels/needs-a-human", None),
            ],
            escritas,
        )

    def test_soltura_que_parou_no_meio_termina_na_volta_seguinte(self):
        cliente = self.parada(da_fabrica(), comentario("ok"), marcas=("needs-a-human", "agent:queued"))
        self.assertIn(("DELETE", "issues/7/labels/needs-a-human", None), self.soltar(cliente))

    def test_fica_parada_sem_resposta_que_valha(self):
        resposta = comentario("ok")
        meio = ("needs-a-human", "agent:queued")
        casos = {
            "na fila, sem resposta": self.parada(da_fabrica(), marcas=meio),
            "na fila, outra parada": self.parada(da_fabrica(), resposta, marcas=meio, eventos=(posta(DEPOIS),)),
            "já sem a etiqueta": self.parada(da_fabrica(), resposta, marcas=("agent:queued",)),
            "ninguém respondeu": self.parada(da_fabrica()),
            "de fora": self.parada(da_fabrica(), comentario("ok", {"id": 3, "login": "outro", "type": "User"})),
            "robô": self.parada(da_fabrica(), comentario("ok", BOT)),
            "aviso da Fábrica": self.parada(da_fabrica(), comentario("x <!-- factory:status -->")),
            "marca da Fábrica": self.parada(da_fabrica(), comentario("<!-- fabrica:x -->\nx")),
            "antes da pergunta": self.parada(comentario("ok", hora="2027-01-01T00:00:00+00:00"), da_fabrica()),
            "pergunta forjada": self.parada(comentario(da_fabrica()["body"], hora=HORA), resposta),
            "parada posterior": self.parada(da_fabrica(), resposta, eventos=(posta(), posta(DEPOIS))),
            "sem evento": self.parada(da_fabrica(), resposta, eventos=()),
            "outro estado": self.parada(da_fabrica(), resposta, marcas=("needs-a-human", "agent:blocked")),
            "com o chief": self.parada(da_fabrica(), resposta, marcas=("needs-a-human", "agent:chief")),
        }
        for nome, cliente in casos.items():
            with self.subTest(nome):
                self.assertEqual([], self.soltar(cliente))

    def test_comando_de_soltar_escreve_pela_conta_da_fila(self):
        ambiente_ = {"GH_TOKEN": "leitura", "FILA_PAT": "escrita"}
        with (
            mock.patch.object(pergunta, "Cliente") as cliente,
            mock.patch.object(pergunta, "soltar") as soltou,
        ):
            self.assertEqual(0, pergunta.soltar_do_ambiente(ambiente_))
        self.assertEqual("escrita", cliente.call_args.args[0]["GITHUB_TOKEN"])
        soltou.assert_called_once()

    def test_falha_numa_issue_nao_derruba_a_fila(self):
        cliente = self.parada(da_fabrica())
        with mock.patch.object(cliente, "todas", side_effect=ErroDoGitHub("fora")), mock.patch("builtins.print"):
            self.assertEqual([], self.soltar(cliente))

    def test_a_proxima_execucao_recebe_a_pergunta_junto_do_pedido(self):
        cliente = GitHub(conversa=(da_fabrica(), comentario("Não.")))
        with mock.patch.object(Path, "open", mock.mock_open()) as aberto:
            laudo.anexar(cliente, "7", "", Path("/tmp/x"))
        escrito = "".join(um.args[0] for um in aberto().write.call_args_list)
        self.assertIn("## Pergunta já feita ao dono", escrito)
        self.assertIn("O aviso vai por e-mail?", escrito)
        self.assertEqual("", pergunta.para_o_pedido([comentario("nada")]))


if __name__ == "__main__":
    unittest.main()
