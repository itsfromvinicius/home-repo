import json
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import fila, laudo, pergunta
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

    def test_fica_parada_sem_resposta_que_valha(self):
        resposta = comentario("ok")
        casos = {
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
