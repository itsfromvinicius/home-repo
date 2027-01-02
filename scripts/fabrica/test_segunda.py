import unittest
from unittest import mock

from scripts.fabrica import entrada, laco

LIDO, NOVO = "a" * 40, "b" * 40
ROBO = {"login": "github-actions[bot]"}
SEM_TERCEIRA = "não há terceira revisão"


def parecer(head):
    return {"body": f"## Standards: PASS\n<!-- factory:reviewed {head} -->", "author_association": "OWNER"}


def guardada(head, execucao=56):
    marca = f"<!-- fabrica:fluxo-espera-sim {head} {LIDO} {execucao} -->"
    return {"body": f"{marca}\nO robô quer mudar um fluxo protegido", "user": ROBO}


def arquivo(nome, patch):
    return {"filename": nome, "status": "modified", "patch": patch}


class GitHub:
    repositorio = "dono/repo"

    def __init__(self, head, comentarios, diffs=None, revisoes=()):
        self.pr = {"number": 7, "head": {"sha": head, "ref": "ramo"}, "base": {"ref": "main"}}
        self.comentarios, self.diffs = comentarios, diffs or {}
        self.listas = {"issues/7/comments": comentarios, "pulls/7/reviews": list(revisoes)}

    def todas(self, rota):
        return self.listas.get(rota, [])

    def pedir(self, metodo, rota, corpo=None):
        return {"files": self.diffs[rota.rpartition("...")[2]]}


def teto(api, *heads, atual=""):
    runs = [dict(id=55 + n, conclusion="success", head_sha=head) for n, head in enumerate(heads)]
    runs_guardadas = [um | {"conclusion": "failure"} if um["id"] == 56 else um for um in runs]
    with (
        mock.patch.object(entrada.rodadas, "todas", lambda c, fluxo, pr: runs_guardadas if "review" in fluxo else []),
        mock.patch.object(entrada, "contou", return_value=True),
        mock.patch.object(entrada.laco, "publicou", return_value=True),
    ):
        return entrada.teto_da_pr(api, api.pr, "agent:review", atual)


class Teto(unittest.TestCase):
    def test_1598_revisao_guardada_a_espera_do_sim_conta_no_teto(self):
        api = GitHub(NOVO, [parecer(LIDO), guardada(NOVO)])
        for atual in ("", None, "99"):
            with self.subTest(atual=atual):
                self.assertIn(SEM_TERCEIRA, str(teto(api, LIDO, LIDO, atual=atual)))

    def test_destrava_nao_desconta_a_propria_execucao_que_entregou_parecer(self):
        pedida = {"body": f"<!-- fabrica:segunda {NOVO} -->", "user": ROBO}
        api = GitHub(NOVO, [parecer(LIDO), pedida, parecer(NOVO)])
        self.assertIn(SEM_TERCEIRA, str(teto(api, LIDO, NOVO, atual="56")))

    def test_execucao_que_caiu_sem_parecer_continua_perdoada(self):
        marca = f"<!-- fabrica:tentativa head={LIDO} causa=x chave=y travada=nao execucao=55:1 -->"
        api = GitHub(NOVO, [{"body": marca, "user": ROBO}])
        runs = [dict(id=55, conclusion="failure", head_sha=LIDO)]
        with (
            mock.patch.object(entrada.laco, "publicou", return_value=False),
            mock.patch.object(entrada, "contou", return_value=True),
            mock.patch.object(entrada.rodadas, "todas", lambda *a: runs),
            mock.patch.object(laco, "SEM_PARECER", 1),
        ):
            self.assertIsNone(entrada.teto_da_pr(api, api.pr, "agent:review", ""))


class Recusa(unittest.TestCase):
    def test_a_entrada_pergunta_a_recusa_a_segunda(self):
        api = GitHub(NOVO, [])
        for atual, manual in ((None, True), ("", False), ("99", False)):
            with (
                self.subTest(atual=atual),
                mock.patch.object(entrada.segunda, "recusa", create=True, return_value="recusada") as recusa,
            ):
                self.assertEqual("recusada", teto(api, LIDO, atual=atual))
                recusa.assert_called_once_with(api, api.pr, [laco.Rodada(LIDO, True)], manual=manual)

    def test_cada_recusa_diz_o_motivo_dela(self):
        api = GitHub(NOVO, [parecer(LIDO)], {LIDO: [], NOVO: []})
        lida, caida, no_head = laco.Rodada(LIDO, True), laco.Rodada(LIDO, False), laco.Rodada(NOVO, False)
        for revisoes, manual, dito in (
            ([no_head], True, entrada.REPETIDA),
            ([no_head], False, None),
            ([], True, None),
            ([caida], False, None),
            ([lida], False, entrada.segunda.SEM_MOTIVO),
            ([lida, lida], False, f"teto de rodadas da PR atingido: {laco.SEM_TERCEIRA}"),
        ):
            with self.subTest(revisoes=revisoes, manual=manual):
                self.assertEqual(dito, entrada.segunda.recusa(api, api.pr, revisoes, manual))


class Parecer(unittest.TestCase):
    def test_so_a_revisao_encerrada_e_publicada_entregou_parecer(self):
        fim = {"id": 1, "conclusion": "success"}
        self.assertTrue(laco.deu_parecer(fim, "agent-review.yml", None))
        self.assertFalse(laco.deu_parecer(fim | {"conclusion": None}, "agent-review.yml", None))
        for outro in ("agent-implement-pr.yml", "agent-tickets.yml"):
            self.assertFalse(laco.deu_parecer(fim, outro, None))


class Segunda(unittest.TestCase):
    def depois_da_primeira(self, antes, depois, *comentarios):
        api = GitHub(NOVO, [parecer(LIDO), *comentarios], {LIDO: antes, NOVO: depois})
        return teto(api, LIDO)

    def test_juntar_a_main_texto_e_teste_nao_sao_motivo(self):
        antes = [arquivo("scripts/x.py", "@@ -1 +1 @@\n-a\n+b")]
        juntada = [arquivo("scripts/x.py", "@@ -9 +9 @@\n vizinha que a main mudou\n-a\n+b")]
        prova = [*juntada, arquivo("docs/a.md", "+x"), arquivo("scripts/test_x.py", "+y")]
        de_tela = [*juntada, arquivo("scripts/a/b.test.mjs", "+z")]
        for depois in (antes, juntada, prova, de_tela):
            with self.subTest(depois=depois):
                self.assertIn("sem motivo", str(self.depois_da_primeira(antes, depois)))

    def test_codigo_novo_e_motivo(self):
        antes = [arquivo("scripts/x.py", "@@ -1 +1 @@\n+b")]
        self.assertIsNone(self.depois_da_primeira(antes, [arquivo("scripts/x.py", "@@ -1 +1 @@\n+c")]))

    def test_conserto_serio_pedido_pela_primeira_e_motivo(self):
        pedida = {"body": f"Conserto sério\n<!-- fabrica:segunda {NOVO} -->", "user": ROBO}
        self.assertIsNone(self.depois_da_primeira([], [], pedida))

    def test_conserto_serio_segue_motivo_depois_da_juncao_e_do_conserto_so_de_teste(self):
        codigo, junto = [arquivo("scripts/x.py", "+b")], "c" * 40
        teste = [*codigo, arquivo("scripts/test_x.py", "+y")]
        pedida = {"body": f"Conserto sério\n<!-- fabrica:segunda {NOVO} -->", "user": ROBO}
        registro = {"body": "Nota\n- Pede segunda revisão: achado de Perigo 5", "author_association": "OWNER"}
        for nome, comentarios, revisoes, depois in (
            ("junção", [pedida], [], codigo),
            ("conserto", [], [registro], teste),
        ):
            with self.subTest(nome):
                api = GitHub(junto, [parecer(NOVO), *comentarios], {NOVO: codigo, junto: depois}, revisoes)
                self.assertIsNone(teto(api, LIDO))
                self.assertIn(SEM_TERCEIRA, teto(api, LIDO, NOVO))

    def test_so_a_guardada_que_veio_de_revisao_vale_como_lida(self):
        codigo = {LIDO: [], NOVO: [arquivo("scripts/x.py", "+c")]}
        conserto = GitHub(NOVO, [parecer(LIDO), guardada(NOVO)], codigo)
        self.assertIsNone(teto(conserto, LIDO))
        da_revisao = parecer(LIDO)
        da_revisao["body"] += "\n[logs](https://github.com/dono/repo/actions/runs/56)"
        revisao = GitHub(NOVO, [da_revisao, guardada(NOVO)], codigo)
        self.assertIn("sem motivo", str(teto(revisao, LIDO)))

    def test_pedido_de_segunda_de_quem_nao_escreve_no_repo_nao_vale(self):
        alheio = {"body": f"<!-- fabrica:segunda {NOVO} -->", "author_association": "NONE"}
        for comentarios, revisoes in (([alheio], []), ([], [alheio])):
            with self.subTest(revisoes=revisoes):
                api = GitHub(NOVO, [parecer(LIDO), *comentarios], {LIDO: [], NOVO: []}, revisoes)
                self.assertIn("sem motivo", str(teto(api, LIDO)))

    def test_admissao_escreve_o_motivo_em_uma_linha(self):
        api = GitHub(NOVO, [parecer(LIDO)], {LIDO: [], NOVO: [arquivo("scripts/x.py", "+c")]})
        escritas = []
        api.pedir = lambda metodo, rota, corpo=None: (
            escritas.append(corpo["body"]) if corpo else {"files": api.diffs[rota.rpartition("...")[2]]}
        )
        entrada.segunda.anunciar(api, api.pr)
        self.assertEqual(
            ["Segunda e última revisão. Motivo: código novo sem prova depois da primeira, em scripts/x.py."], escritas
        )


if __name__ == "__main__":
    unittest.main()
