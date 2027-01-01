import unittest
from unittest import mock

from scripts.fabrica import entrada, paradas, passo
from scripts.fabrica.simulador import Interrompido, Simulador
from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.test_cartao_da_pr import CARTAO

REPO = "itsfromvinicius/fabrica-teste"
RAMO = "agent/issue-7-99"
VELHO, HEAD = "a" * 40, "b" * 40
CORPO = (
    CARTAO.replace("parada real.", "nada").partition("## Summary")[0]
    + f"""## Summary

**Muda o produto:** não

**Categoria:** conserto

Closes https://github.com/{REPO}/issues/7

Built unattended by [this run](https://github.com/{REPO}/actions/runs/99).
"""
)
SEM_PROVA = CORPO
CORPO += f"""
## Prova real

PROVADO 100% REAL
Head: {HEAD}

Reproduzi a mudança em uma cópia isolada e conferi o resultado esperado.
"""
PROVA_DEPOIS = (
    f"\n## Prova real\n\nProva depois de entrar\nHead: {HEAD}\n\n"
    "Provado agora: testes locais.\nPrimeiro caso real: próxima PR ALTA.\nComo desfazer: reverter.\n"
)
ACHADO = "- Achado 1: scripts/x.py:3 | nada chama a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio"


def registro(head, risco="BAIXA", achado=""):
    linhas = [f"Veredito: {'FINDINGS' if achado else 'CLEAN'}", f"Head: {head}", "Autor: agent-implement"]
    linhas += [
        "Revisor: agent-review (execução 1)",
        f"Risco: {risco}",
        "Muda o produto: não",
        "Exige pessoa: não",
        f"Achados: {1 if achado else 0}",
        "",
        achado,
    ]
    return {"body": "\n".join(linhas), "author_association": "OWNER", "submitted_at": "2027-01-01T00:00:00Z"}


def check(nome, conclusao="success", quando="2", execucao=1):
    url = f"https://github.com/{REPO}/actions/runs/{execucao}/job/5"
    return {"name": nome, "status": "completed", "conclusion": conclusao, "started_at": quando, "details_url": url}


class GitHub:
    repositorio = REPO

    def __init__(self):
        self.pr = {
            "number": 12,
            "state": "open",
            "body": CORPO,
            "labels": [],
            "mergeable": True,
            "draft": False,
            "auto_merge": None,
            "user": {"login": "dono"},
            "created_at": "2027-01-01T00:00:00Z",
            "head": {"sha": HEAD, "ref": RAMO, "repo": {"full_name": REPO}},
            "base": {"ref": "main", "repo": {"default_branch": "main"}},
        }
        self.eventos = [{"event": "labeled", "label": {"name": "agent:review"}, "actor": {"login": "dono", "id": 1}}]
        self.revisoes = [registro(HEAD)]
        self.arquivos = [{"filename": "scripts/x.py"}]
        self.checks = [check("Freios"), check("Auditoria de dependências"), check("Registro da PR")]
        self.execucoes = {"agent-review.yml": ["success", "skipped"], "agent-implement-pr.yml": []}
        self.tentativa = 1
        self.refeitas = []

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "POST":
            return self.refeitas.append(caminho)
        if caminho.startswith("pulls?"):
            return [self.pr] if f"itsfromvinicius:{self.pr['head']['ref']}&" in caminho else []
        if caminho.startswith("actions/workflows/"):
            inicio = (int(caminho.rsplit("=", 1)[1]) - 1) * 100
            todas = self.execucoes[caminho.split("/")[2]]
            head = getattr(self, "revisado", None)
            runs = [
                dict(conclusion=fim, head_sha=head, status="completed" if fim else "in_progress")
                for fim in todas[inicio : inicio + 100]
            ]
            return dict(total_count=len(todas), workflow_runs=runs)
        if caminho.startswith("actions/runs/"):
            implementacao = {"path": ".github/workflows/agent-implement.yml", "event": "issues"}
            return implementacao if caminho == "actions/runs/99" else {"run_attempt": self.tentativa}
        if caminho.startswith("contents/"):
            raise ErroDoGitHub(f"o GitHub respondeu 404 a {caminho}")
        if caminho.startswith("git/trees/"):
            return {"truncated": getattr(self, "cortada", False), "tree": getattr(self, "arvore", [])}
        if caminho.startswith(f"commits/{self.pr['head']['sha']}/"):
            return {"check_runs": self.checks}
        return {"pulls/12": self.pr}[caminho]

    def todas(self, caminho):
        if caminho == "issues/12/events":
            return self.eventos
        return {"pulls/12/reviews": self.revisoes, "pulls/12/files": self.arquivos, "issues/12/comments": []}[caminho]


class Passo(unittest.TestCase):
    def setUp(self):
        self.api = GitHub()
        self.api.arquivos = [{"filename": "scripts/logins.py"}]
        self.chamar = self.enterContext(mock.patch.object(passo, "exigir"))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))

    def rodar(self, fluxo="agent-review.yml"):
        self.chamar.reset_mock()
        passo.continuar(self.api, RAMO, fluxo)
        return self.chamar.call_args_list[0].args[-1] if self.chamar.called else None

    def test_comum_pede_revisao(self):
        self.api.arquivos = [{"filename": "docs/x.md"}]
        self.api.revisoes = []
        self.assertEqual("agent:review", self.rodar())

    def test_dois_consertos_uma_conferencia_ou_bloqueio(self):
        self.api.revisoes = [dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)]
        self.assertEqual(self.rodar(), "agent:implement")
        self.api.execucoes["agent-implement-pr.yml"] = ["success"] * 2
        self.assertEqual(self.rodar("agent-implement-pr.yml"), "agent:blocked")
        self.api.revisoes = [registro(VELHO, achado=ACHADO)]
        self.assertEqual(self.rodar("agent-implement-pr.yml"), "agent:review")
        self.api.execucoes["agent-review.yml"].append("success")
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.assertEqual(self.rodar(), HEAD)
        self.api.revisoes = [dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)]
        self.assertEqual(self.rodar(), "agent:blocked")
        self.api.revisoes = []
        self.assertEqual(self.rodar(), "agent:blocked")

    def test_bloqueios_e_evento_nao_autorizado(self):
        self.api.revisoes = []
        for etiqueta in ("agent:blocked", "needs-a-human", "agent:in-progress"):
            self.api.pr["labels"] = [{"name": etiqueta}]
            self.assertIsNone(self.rodar())
        self.api.pr["labels"] = []
        self.api.eventos = []
        self.assertIsNone(self.rodar())

    def test_quatro_revisoes_nao_admitem_quinta(self):
        self.api.execucoes["agent-review.yml"] = ["success"] * 4
        self.assertTrue(entrada.teto_da_pr(self.api, self.api.pr, "agent:review", "5"))


DECIDIU = "pulls/12/files"
FUSAO = ("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)
MUDANCAS = {
    "autorização retirada": lambda r: r["pulls/12"].update(labels=[{"name": "needs-a-human"}]),
    "corpo alterado": lambda r: r["pulls/12"].update(body="outro corpo"),
    "SHA novo": lambda r: r["pulls/12"]["head"].update(sha=VELHO),
}


def simulado(revisoes=None, comentarios=()):
    return Simulador(
        REPO,
        {
            "pulls/12": GitHub().pr,
            "pulls/12/reviews": [dict(registro(HEAD), commit_id=HEAD)] if revisoes is None else revisoes,
            "pulls/12/files": [{"filename": "scripts/logins.py"}],
            "issues/12/comments": list(comentarios),
            f"commits/{HEAD}/check-runs?per_page=100": dict(check_runs=GitHub().checks),
            f"git/trees/{HEAD}?recursive=1": {"truncated": False, "tree": []},
        },
    )


class Ensaios:
    def test_resposta_trocada_nao_grava(self):
        for nome, mudanca in MUDANCAS.items():
            with self.subTest(nome):
                github = simulado()
                github.trocar_depois(DECIDIU, mudanca)
                self.operar(github)
                self.assertEqual([], github.efeitos)

    def test_erro_entre_decidir_e_gravar_nao_grava(self):
        github = simulado()
        github.trocar_depois(DECIDIU, OSError("GitHub fora"))
        with self.assertRaisesRegex(OSError, "GitHub fora"):
            self.operar(github)
        self.assertEqual([], github.efeitos)

    def cortar_e_repetir(self, github):
        github.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            self.operar(github)
        self.operar(github)


class EnsaioDaMescla(Ensaios, unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(mock.patch.object(entrada, "teto_da_pr", return_value=None))

    def operar(self, github):
        with mock.patch.object(passo, "exigir", github.gh):
            passo.automatico(github, 12, "synchronize", HEAD)

    def test_correcao_do_registro_da_1227_impede_mescla(self):
        for sha, libera in ((HEAD[:8], False), (HEAD, False), (VELHO[:8], True)):
            texto = f"Correção do registro das 08:57:56Z em `{sha}`: há um achado aberto."
            github = simulado(comentarios=[dict(id=4, body=texto, author_association="OWNER")])
            self.operar(github)
            self.assertEqual(libera, FUSAO in github.efeitos)
            if not libera:
                self.assertIn("correção", github.efeitos[-1][-1]["body"])

    def test_numero_da_revisao_nao_esconde_correcao_do_dono(self):
        for linha in (f"da revisão 123456789 em {HEAD}", f"em {HEAD} da revisão 123456789"):
            with self.subTest(linha=linha):
                texto = f"Correção do registro {linha}: achado aberto."
                github = simulado(comentarios=[dict(id=4, body=texto, author_association="OWNER")])
                self.operar(github)
                self.assertNotIn(FUSAO, github.efeitos)
                self.assertIn("correção", github.efeitos[-1][-1]["body"])

    def test_freios_na_fila_nao_e_verde(self):
        for indice in (0, 3):
            with self.subTest(indice=indice):
                github = simulado()
                runs = github.recursos[f"commits/{HEAD}/check-runs?per_page=100"]["check_runs"]
                runs.insert(indice, dict(check("Freios", None, None), status="queued"))
                self.operar(github)
                self.assertNotIn(FUSAO, github.efeitos)

    def test_achado_de_outro_commit_nao_gasta_conserto(self):
        for sha in (VELHO, "c" * 40, None, HEAD):
            with self.subTest(sha=sha):
                github = simulado([dict(registro(HEAD, achado=ACHADO), commit_id=sha)])
                self.operar(github)
                esperado = "agent:implement" if sha == HEAD else "agent:blocked"
                self.assertEqual([dict(name=esperado)], github.recursos["pulls/12"]["labels"])
                self.assertNotIn(FUSAO, github.efeitos)

    def test_revisao_sem_campo_commit_nao_passa_por_comentario(self):
        github = simulado([registro(HEAD, achado=ACHADO)])
        self.operar(github)
        self.assertEqual([dict(name="agent:blocked")], github.recursos["pulls/12"]["labels"])
        self.assertNotIn(FUSAO, github.efeitos)

    def test_achado_coerente_nao_esconde_o_divergente(self):
        certo = dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)
        errado = dict(certo, commit_id=VELHO)
        for revisoes in ([certo, errado], [errado, certo]):
            github = simulado(revisoes)
            self.operar(github)
            self.assertEqual([dict(name="agent:blocked")], github.recursos["pulls/12"]["labels"])

    def test_commit_do_parecer_de_colaborador_tambem_e_revalidado(self):
        parecer = dict(registro(HEAD, achado=ACHADO), author_association="MEMBER", commit_id=HEAD)
        github = simulado([parecer])
        github.trocar_depois(DECIDIU, lambda r: r["pulls/12/reviews"][0].update(commit_id=VELHO))
        self.operar(github)
        self.assertEqual([], github.efeitos)

    def test_comentario_sem_commit_nao_e_review_divergente(self):
        nota = dict(id=4, body=f"Veredito: FINDINGS\nHead: {HEAD}\nTeste: caso vazio", author_association="OWNER")
        github = simulado([], comentarios=[nota])
        self.operar(github)
        self.assertEqual([dict(name="agent:implement")], github.recursos["pulls/12"]["labels"])

    def test_incerteza_bloqueia_e_clean_nao_apaga_achado_em_nenhuma_ordem(self):
        achado = dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)
        for valor, esperado in (("INCERTO", "agent:blocked"), ("CLEAN", "agent:implement")):
            outro = dict(registro(HEAD), commit_id=HEAD)
            outro["body"] = outro["body"].replace("CLEAN", valor)
            for revisoes in ([achado, outro], [outro, achado]):
                with self.subTest(valor=valor, primeiro=revisoes[0]["body"].splitlines()[0]):
                    github = simulado(revisoes)
                    self.operar(github)
                    self.assertEqual([dict(name=esperado)], github.recursos["pulls/12"]["labels"])
                    self.assertNotIn(FUSAO, github.efeitos)

    def test_1250_recusa_do_gh_ao_desarmar_mantem_o_motivo_da_pr_fechada(self):
        github = simulado()

        def gh(*args):
            if args == FUSAO:
                github.recursos["pulls/12"].update(state="closed", merged=False)
                return 0, ""
            self.assertEqual(("pr", "merge", "12", "--disable-auto"), args)
            return 1, "desarme recusado"

        env = dict(ACAO="ready_for_review", PR=12, HEAD_SHA=HEAD, LIGADA="true")
        with mock.patch.object(passo, "Cliente", return_value=github), mock.patch.object(passo, "gh", gh):
            with self.assertRaises(SystemExit) as erro:
                passo.main(env)
        self.assertIn(f"fechada sem mescla confirmada de {HEAD}", str(erro.exception))
        self.assertIn("o gh recusou pr merge: desarme recusado", str(erro.exception))

    def test_1190_so_arma_com_prova_e_checks_da_ponta(self):
        github = simulado()
        pr = github.recursos["pulls/12"]
        pr["body"] = SEM_PROVA
        self.operar(github)
        self.assertNotIn(FUSAO, github.efeitos)
        self.assertEqual([dict(name="agent:implement")], pr["labels"])
        pr.update(body=CORPO, labels=[])
        checks = github.recursos[f"commits/{HEAD}/check-runs?per_page=100"]
        for um in checks["check_runs"]:
            um.update(conclusion="failure")
            self.operar(github)
            self.assertNotIn(FUSAO, github.efeitos)
            um.update(conclusion="success")
        self.operar(github)
        self.assertIn(FUSAO, github.efeitos)

    def test_1172_sem_sim_nao_mescla_nem_devolve_ao_agente(self):
        for achado in ("", ACHADO):
            github = simulado([dict(registro(HEAD, achado=achado), commit_id=HEAD)])
            github.recursos["pulls/12"]["body"] = CORPO.replace("two-way", "one-way")
            self.operar(github)
            self.assertEqual([dict(name="needs-a-human")], github.recursos["pulls/12"]["labels"])
            self.assertNotIn(FUSAO, github.efeitos)

    def test_conserto_nao_sai_se_a_autorizacao_mudar(self):
        def pedir_sim(recursos):
            recursos["pulls/12/reviews"][0]["body"] += "\nExige pessoa: sim"

        def apagar_corpo(recursos):
            recursos["pulls/12"]["body"] = None

        for mudar in (pedir_sim, apagar_corpo, *MUDANCAS.values()):
            github = simulado([dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)])
            github.trocar_depois(DECIDIU, mudar)
            self.operar(github)
            self.assertEqual([], github.efeitos)

    def test_veredito_desconhecido_bloqueia_em_vez_de_pedir_conserto(self):
        for veredito in ("ERRO", "PENDENTE"):
            parecer = dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)
            parecer["body"] = parecer["body"].replace("FINDINGS", veredito)
            github = simulado([parecer])
            self.operar(github)
            self.assertEqual([dict(name="agent:blocked")], github.recursos["pulls/12"]["labels"])

    def test_nao_pede_revisao_se_o_parecer_chega_durante_a_decisao(self):
        github = simulado(revisoes=[])
        github.trocar_depois(DECIDIU, lambda r: r["pulls/12/reviews"].append(dict(registro(HEAD), commit_id=HEAD)))
        self.operar(github)
        self.assertEqual([], github.efeitos)

    def test_conserto_na_mesma_pr_e_conferencia_sem_herdar_clean(self):
        github = simulado([dict(registro(VELHO, achado=ACHADO), commit_id=VELHO)])
        pr = github.recursos["pulls/12"]
        pr["head"]["sha"] = VELHO
        with mock.patch.object(passo, "exigir", github.gh):
            passo.automatico(github, 12, "synchronize", VELHO)
        self.assertEqual([("pr", "edit", "12", "--add-label", "agent:implement")], github.efeitos)
        self.assertEqual(RAMO, pr["head"]["ref"])
        pr["labels"] = []
        pr["head"]["sha"] = HEAD
        revisoes = github.recursos["pulls/12/reviews"]
        revisoes.append(dict(registro(VELHO), commit_id=VELHO))
        self.operar(github)
        self.assertEqual(("pr", "edit", "12", "--add-label", "agent:review"), github.efeitos[-1])
        pr["labels"] = []
        revisoes.append(dict(registro(HEAD), commit_id=HEAD))
        self.operar(github)
        self.assertEqual(FUSAO, github.efeitos[-1])

    def test_mescla_armada_uma_vez_apesar_do_corte(self):
        github = simulado()
        self.cortar_e_repetir(github)
        self.assertEqual([FUSAO], github.efeitos)
        self.assertTrue(github.pedir("GET", "pulls/12")["auto_merge"])

    def test_revisao_pedida_uma_vez_apesar_do_corte(self):
        github = simulado(revisoes=[])
        self.cortar_e_repetir(github)
        self.assertEqual([("pr", "edit", "12", "--add-label", "agent:review")], github.efeitos)
        self.assertEqual([{"name": "agent:review"}], github.pedir("GET", "pulls/12")["labels"])

    def test_revisao_nao_e_pedida_com_a_resposta_trocada(self):
        for nome in ("autorização retirada", "SHA novo"):
            with self.subTest(nome):
                github = simulado(revisoes=[])
                github.trocar_depois(DECIDIU, MUDANCAS[nome])
                self.operar(github)
                self.assertEqual([], github.efeitos)


class EnsaioDoAvisoDeParada(Ensaios, unittest.TestCase):
    def operar(self, github):
        alvo = paradas.Alvo(github, 12, HEAD, github.gh)
        paradas.explicar(alvo, github.pedir("GET", "pulls/12"), True)

    def test_um_comentario_na_pr_certa_apesar_do_corte(self):
        github = simulado()
        self.cortar_e_repetir(github)
        ((verbo, destino, corpo),) = github.efeitos
        self.assertEqual(("POST", "issues/12/comments"), (verbo, destino))
        self.assertEqual([corpo["body"]], [um["body"] for um in github.todas("issues/12/comments")])

    def test_aviso_antigo_e_editado_no_lugar(self):
        antigo = {"id": 5, "body": f"{paradas.MARCA}\nvelho", "user": {"login": "github-actions[bot]"}}
        github = simulado(comentarios=[antigo])
        self.cortar_e_repetir(github)
        ((verbo, destino, corpo),) = github.efeitos
        self.assertEqual(("PATCH", "issues/comments/5"), (verbo, destino))
        self.assertEqual([dict(antigo, body=corpo["body"])], github.todas("issues/12/comments"))

    def test_editar_o_comentario_de_uma_pr_nao_toca_no_da_outra(self):
        github = simulado()
        github.recursos["issues/13/comments"] = []
        for numero in (12, 13):
            github.pedir("POST", f"issues/{numero}/comments", {"body": f"PR {numero}"})
        (da_outra,) = github.todas("issues/13/comments")
        github.pedir("PATCH", f"issues/comments/{da_outra['id']}", {"body": "editado"})
        self.assertEqual(["PR 12"], [um["body"] for um in github.todas("issues/12/comments")])
        self.assertEqual(["editado"], [um["body"] for um in github.todas("issues/13/comments")])
