import contextlib
import io
import unittest
from unittest import mock

from scripts.fabrica import passo
from scripts.freios.github_api import registro_datado
from scripts.freios.registro_da_pr import conferir, pr_lida
from scripts.freios.test_cartao_da_pr import CARTAO

REPO = "itsfromvinicius/fabrica-teste"
RAMO = "agent/issue-7-99"
VELHO, HEAD = "a" * 40, "b" * 40
CORPO = (
    CARTAO.partition("## Summary")[0]
    + f"""## Summary

**Categoria:** conserto

Closes https://github.com/{REPO}/issues/7

Built unattended by [this run](https://github.com/{REPO}/actions/runs/99).
"""
)
PROVA_DEPOIS = (
    f"\n## Prova real\n\nProva depois de entrar\nHead: {HEAD}\n\n"
    "Provado agora: testes locais.\nPrimeiro caso real: próxima PR ALTA.\nComo desfazer: reverter.\n"
)
ACHADO = "- Achado 1: scripts/x.py:3 | nada chama a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio"


def registro(head, risco="BAIXA", achado=""):
    linhas = [f"Veredito: {'FINDINGS' if achado else 'CLEAN'}", f"Head: {head}", "Autor: agent-implement"]
    linhas += ["Revisor: agent-review (execução 1)", f"Risco: {risco}", f"Achados: {1 if achado else 0}", "", achado]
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
            "labels": [{"name": "agent:loop"}],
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
            lote = self.execucoes[caminho.split("/")[2]][inicio : inicio + 100]
            return {"workflow_runs": [{"conclusion": fim} for fim in lote]}
        if caminho == "actions/runs/99":
            return {"path": ".github/workflows/agent-implement.yml", "event": "issues"}
        if caminho.startswith("actions/runs/"):
            return {"run_attempt": self.tentativa}
        if caminho.startswith(f"commits/{self.pr['head']['sha']}/"):
            return {"check_runs": self.checks}
        return {"pulls/12": self.pr}[caminho]

    def todas(self, caminho):
        if caminho == "issues/12/events":
            return self.eventos
        return {"pulls/12/reviews": self.revisoes, "pulls/12/files": self.arquivos, "issues/12/comments": []}[caminho]


class Passo(unittest.TestCase):
    def setUp(self):
        self.github = GitHub()
        self.recusa = (0, "")
        self.modo = "100644"
        self.feitos = []

    def gh(self, *args):
        self.feitos.append(args)
        return self.recusa if args[1] == "merge" else (0, "")

    def diff(self, comando, **_):
        self.assertIn(f"origin/main...{HEAD}", comando)
        caminho = self.github.arquivos[0]["filename"]
        return mock.Mock(stdout=f":000000 {self.modo} 0000000 abcd123 A\0{caminho}\0".encode())

    def rodar(self, merge="ligada", ramo=RAMO, **evento):
        with (
            mock.patch.object(passo, "Cliente", return_value=self.github),
            mock.patch.object(passo, "gh", side_effect=self.gh),
            mock.patch.object(passo, "subprocess", mock.Mock(run=self.diff)),
            mock.patch.object(passo.time, "sleep"),
            mock.patch(
                "scripts.fabrica.entrada.permissao_por_id",
                side_effect=lambda _, p: "write" if p["login"] == "dono" else "triage",
            ),
            contextlib.redirect_stdout(io.StringIO()) as dito,
        ):
            passo.main({"BRANCH": ramo, "FABRICA_MERGE": merge, **evento})
        return dito.getvalue()

    def rodar_com_edicao_tardia(self, leitura, **mudancas):
        pedir = self.github.pedir
        leituras = 0

        def pedir_e_editar(metodo, caminho, corpo=None):
            nonlocal leituras
            if (metodo, caminho) == ("GET", "pulls/12"):
                leituras += 1
                if leituras == leitura:
                    self.github.pr.update(body=CORPO + PROVA_DEPOIS, **mudancas)
            return pedir(metodo, caminho, corpo)

        with mock.patch.object(self.github, "pedir", side_effect=pedir_e_editar):
            return self.rodar()

    def etiquetou(self, etiqueta):
        self.assertEqual(("pr", "edit", "12", "--add-label", etiqueta), self.feitos[0])
        self.assertFalse([feito for feito in self.feitos if feito[1] == "merge"])

    def parou(self, trecho):
        self.etiquetou("agent:blocked")
        self.assertIn(trecho, self.feitos[1][-1])
        self.assertEqual(2, len(self.feitos))

    def test_aprovada_entra_pelo_merge_automatico_so_naquele_head(self):
        self.rodar()
        esperado = ("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)
        self.assertEqual([esperado], self.feitos)

    def test_com_o_merge_desligado_nada_acontece(self):
        for desligada in ("desligada", "", None):
            self.assertIn("juntar", self.rodar(merge=desligada))
            self.assertEqual([], self.feitos)

    def test_commit_novo_depois_do_clean_nao_entra_com_o_registro_antigo(self):
        self.github.revisoes = [registro(VELHO)]
        self.rodar()
        self.etiquetou("agent:review")

    def test_commit_novo_com_o_check_do_registro_verde_por_engano_tambem_nao_entra(self):
        self.github.revisoes = [registro(VELHO), {**registro(VELHO), "body": f"Head: {HEAD}\nVeredito:"}]
        self.rodar()
        self.etiquetou("agent:review")

    def test_registro_de_quem_nao_e_da_casa_nao_conta(self):
        self.github.revisoes = [{**registro(HEAD), "author_association": "NONE"}]
        self.rodar()
        self.etiquetou("agent:review")

    def test_o_check_obrigatorio_reprova_o_head_novo_com_o_registro_antigo(self):
        for head, passa in ((VELHO, True), (HEAD, False)):
            lida = {"corpo": CORPO, "registros": [registro_datado(registro(VELHO))], "head": head}
            pr = pr_lida({**lida, "arquivos": ["scripts/x.py"], "autor": "dono"}, REPO, ".")
            self.assertEqual(passa, conferir(pr)[0])

    def test_commit_novo_desarma_o_merge_que_ja_estava_marcado(self):
        self.github.pr["auto_merge"] = {"merge_method": "merge"}
        desarme = ("pr", "merge", "12", "--disable-auto")
        self.github.revisoes = [registro(VELHO)]
        self.rodar()
        self.assertEqual([desarme, ("pr", "edit", "12", "--add-label", "agent:review")], self.feitos)
        self.feitos, self.github.revisoes = [], [registro(HEAD, risco="ALTA")]
        self.rodar()
        self.assertEqual(desarme, self.feitos[0])
        self.assertEqual("agent:blocked", self.feitos[1][-1])
        self.feitos, self.github.revisoes = [], [registro(HEAD)]
        self.rodar()
        self.assertEqual([], self.feitos)

    def test_o_head_que_muda_durante_a_leitura_nao_recebe_passo(self):
        lida = {"corpo": CORPO, "registros": [], "head": VELHO, "arquivos": []}
        with mock.patch.object(passo, "ler_pr", return_value=lida):
            self.assertIn("esperar", self.rodar())
        self.assertEqual([], self.feitos)

    def test_mudancas_pedidas_e_ci_vermelho_voltam(self):
        self.github.revisoes = [registro(HEAD, achado=ACHADO)]
        self.rodar()
        self.etiquetou("agent:implement")
        self.feitos, self.github.revisoes = [], [registro(HEAD)]
        self.github.checks[0] = check("Freios", "failure")
        self.rodar()
        self.etiquetou("agent:implement")

    def test_na_quarta_volta_para_e_diz_o_motivo_em_uma_frase(self):
        self.github.revisoes = [registro(HEAD, achado=ACHADO)]
        self.github.execucoes["agent-review.yml"] = ["success"] * 4 + ["skipped"] * 9
        self.rodar()
        self.parou("o teto de 3 voltas acabou, e ainda falta resolver: a revisão pediu mudanças.")

    def test_conflito_e_arquivo_da_fabrica_ficam_para_uma_pessoa(self):
        self.github.pr["mergeable"] = False
        self.rodar()
        self.parou("conflito")
        self.github.pr["mergeable"] = True
        for arquivo in (".github/a.yml", ".sandcastle/a.ts", "scripts/fabrica/a.py", "scripts/freios/a.py"):
            self.feitos, self.github.arquivos = [], [{"filename": arquivo}]
            self.rodar()
            self.parou("própria Fábrica")

    def test_vetos_da_porta_e_regras_do_revisor(self):
        for arquivo in (
            "scripts/crew_x.py",
            "CODING_STANDARDS.md",
            "sub/CLAUDE.md",
            ".gitattributes",
            "scripts/posts_x/api.py",
        ):
            self.feitos, self.github.arquivos = [], [{"filename": arquivo}]
            self.rodar()
            self.parou("manual")
        self.feitos, self.github.arquivos = [], [{"filename": "teste.txt"}]
        self.modo = "120000"
        self.rodar()
        self.parou("Porta")

    def test_base_errada_e_conflito_indeterminado(self):
        self.github.pr["mergeable"] = None
        self.rodar()
        self.parou("verificar conflitos")
        self.feitos, self.github.pr["base"]["ref"] = [], "outra"
        self.rodar()
        self.assertEqual([], self.feitos)

    def test_alta_com_prova_valida_ainda_pede_uma_pessoa(self):
        corpo = CORPO.replace("BAIXA", "ALTA")
        corpo += f"\n## Prova real\n\nPROVADO 100% REAL\nHead: {HEAD}\n\nExemplo de teste com texto suficiente para o conferidor aceitar a seção.\n"
        self.github.pr["body"] = corpo
        self.rodar()
        self.parou("risco é ALTA")

    def test_prova_depois_valida_e_do_dono_mesmo_com_checks_verdes(self):
        for atencao in ("ALTA", "BAIXA"):
            self.feitos = []
            self.github.pr["body"] = CORPO.replace("BAIXA", atencao) + PROVA_DEPOIS
            self.rodar()
            self.parou("esse merge é do dono")

    def test_prova_depois_no_mesmo_head_desarma_o_merge_que_ja_estava_marcado(self):
        self.github.pr["body"] = CORPO + PROVA_DEPOIS
        self.github.pr["auto_merge"] = {"merge_method": "merge"}
        self.rodar()
        self.assertEqual(("pr", "merge", "12", "--disable-auto"), self.feitos.pop(0))
        self.parou("esse merge é do dono")

    def test_prova_depois_nao_pula_check_em_andamento(self):
        self.github.pr["body"] = CORPO + PROVA_DEPOIS
        self.github.checks[0]["status"] = "in_progress"
        self.assertIn("esperar", self.rodar())
        self.assertEqual([], self.feitos)

    def test_rele_prova_depois_que_chegou_sem_mudar_o_head(self):
        ler = passo.ler_estado

        def ler_e_editar(*args):
            estado = ler(*args)
            self.github.pr["body"] += PROVA_DEPOIS
            return estado

        with mock.patch.object(passo, "ler_estado", ler_e_editar):
            self.rodar()
        self.parou("esse merge é do dono")

    def test_marca_de_prova_depois_com_dois_pontos_veta_o_merge(self):
        self.github.pr["body"] = CORPO + PROVA_DEPOIS.replace("Prova depois de entrar\n", "Prova depois de entrar:\n")
        self.rodar()
        self.parou("esse merge é do dono")

    def test_ultimo_get_antes_de_juntar_veta_prova_depois(self):
        self.github.pr["draft"] = False
        self.rodar_com_edicao_tardia(4)
        self.parou("esse merge é do dono")

    def test_releitura_desarma_merge_armado_depois_de_ler_o_estado(self):
        self.rodar_com_edicao_tardia(3, auto_merge={"merge_method": "merge"})
        self.assertEqual(("pr", "merge", "12", "--disable-auto"), self.feitos.pop(0))
        self.parou("esse merge é do dono")

    def test_desarma_com_chave_desligada_bloqueio_ou_novo_commit_em_teste(self):
        self.github.pr["auto_merge"] = {"merge_method": "merge"}
        for chave, rotulos in (("desligada", []), ("ligada", [{"name": "agent:blocked"}]), ("ligada", [])):
            self.feitos, self.github.pr["labels"] = [], [*rotulos, {"name": "agent:loop"}]
            if chave == "ligada" and not rotulos:
                self.github.revisoes = [registro(VELHO)]
                self.github.checks = []
            self.rodar(merge=chave)
            self.assertEqual([("pr", "merge", "12", "--disable-auto")], self.feitos)

    def test_puladas_nao_gastam_nem_zeram_o_teto(self):
        self.github.execucoes["agent-review.yml"] = ["skipped"] * 103 + ["success"] * 3
        self.github.revisoes = [registro(HEAD, achado=ACHADO)]
        self.rodar()
        self.etiquetou("agent:implement")
        self.feitos = []
        self.github.execucoes["agent-review.yml"].append("success")
        self.rodar()
        self.parou("teto")

    def test_rele_antes_de_agir(self):
        head, estado = passo.ler_estado, self.github.pr["head"]

        def ler(*args):
            resultado = head(*args)
            estado["sha"] = VELHO
            return resultado

        with mock.patch.object(passo, "ler_estado", ler):
            self.rodar()
        self.assertEqual([], self.feitos)

    def test_risco_alto_de_qualquer_lado_fica_para_uma_pessoa(self):
        self.github.revisoes = [registro(HEAD, risco="ALTA")]
        self.rodar()
        self.parou("ALTA")
        self.feitos, self.github.revisoes = [], [registro(HEAD, risco="MÉDIA")]
        self.rodar()
        self.assertEqual("merge", self.feitos[0][1])
        self.feitos, self.github.pr["body"] = [], CORPO.replace("BAIXA", "ALTA")
        self.rodar()
        self.parou("ALTA")

    def test_porta_sem_volta_e_registro_que_o_check_nao_aceita_ficam_para_uma_pessoa(self):
        self.github.pr["body"] = CORPO.replace("two-way", "one-way")
        self.rodar()
        self.parou("sem volta")
        self.feitos, self.github.pr["body"] = [], CORPO.replace("**Categoria:** conserto", "")
        self.rodar()
        self.parou("categoria")

    def test_registro_vermelho_antigo_roda_de_novo_e_tem_fim(self):
        self.github.checks.append(check("Registro da PR", "failure", quando="1", execucao=44))
        self.rodar()
        self.assertEqual(["actions/runs/44/rerun"], self.github.refeitas)
        self.assertEqual([], self.feitos)
        self.feitos = []
        self.rodar(merge="desligada")
        self.assertEqual([], self.feitos)
        self.github.tentativa = 3
        self.rodar()
        self.parou("continua vermelho")

    def test_merge_recusado_pelo_github_nao_fica_calado(self):
        self.recusa = (1, "GraphQL: Pull request Auto merge is not allowed for this repository")
        self.rodar()
        self.assertEqual("agent:blocked", self.feitos[1][-1])
        self.assertIn("Auto merge is not allowed", self.feitos[2][-1])

    def test_ramo_pi_depois_da_troca_de_etiquetas(self):
        self.github.pr["head"]["ref"] = "pi/outra"
        self.github.pr["body"] = CORPO.split("Built unattended")[0]
        self.github.eventos[0]["label"]["name"] = "agent:implement"
        self.rodar(ramo="pi/outra")
        self.assertEqual([("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)], self.feitos)

    def test_retirar_a_marca_desarma_sem_iniciar_trabalho(self):
        self.github.pr.update(auto_merge={"merge_method": "merge"}, labels=[])
        self.github.revisoes = []
        self.rodar()
        self.assertEqual([], self.feitos)
        self.rodar(SAIDA="12")
        self.assertEqual([("pr", "merge", "12", "--disable-auto")], self.feitos)

    def test_saida_atrasada_nao_desarma_se_ja_voltou_ou_mudou_de_ramo(self):
        self.github.pr["auto_merge"] = {"merge_method": "merge"}
        self.rodar(SAIDA="12")
        self.github.pr["labels"] = []
        self.rodar(ramo="pi/outro", SAIDA="12")
        self.github.pr["head"]["repo"]["full_name"] = "outro/repo"
        self.rodar(SAIDA="12")
        self.assertEqual([], self.feitos)

    def test_outra_etiqueta_nao_autoriza_nem_anula_um_pedido(self):
        outro = {"event": "labeled", "actor": {"login": "triagem"}, "label": {"name": "bug"}}
        self.github.eventos.append(outro)
        self.rodar()
        self.assertEqual("--auto", self.feitos[0][3])
        self.feitos.clear()
        self.github.eventos = [{**outro, "actor": {"login": "dono"}}]
        self.rodar()
        self.github.pr["labels"] = [{"name": "agent:in-progress"}]
        self.assertFalse(passo.porteiro.no_laco(self.github.pr, REPO))
        self.assertEqual([], self.feitos)

    def test_perdeu_autorizacao_durante_a_leitura_so_desarma_se_aberta(self):
        for estado in ("closed", "open"):
            atual = {**self.github.pr, "state": estado, "labels": [], "auto_merge": {"merge_method": "merge"}}
            with (
                mock.patch.object(passo, "ler_estado", return_value=(HEAD, passo.laco.Estado(frozenset(), {}))),
                mock.patch.object(passo.laco, "decidir", return_value=passo.laco.Passo(passo.laco.JUNTAR, "ok")),
                mock.patch.object(self.github, "pedir", side_effect=[[self.github.pr], atual]),
            ):
                self.rodar()
        self.assertEqual([("pr", "merge", "12", "--disable-auto")], self.feitos)

    def test_saida_durante_a_decisao_nao_mescla(self):
        for mudanca in ({"labels": []}, {"draft": True}, {"head": {**self.github.pr["head"], "ref": "pi/novo"}}):
            with (
                mock.patch.object(passo, "ler_estado", return_value=(HEAD, passo.laco.Estado(frozenset(), {}))),
                mock.patch.object(passo.laco, "decidir", return_value=passo.laco.Passo(passo.laco.JUNTAR, "ok")),
                mock.patch.object(self.github, "pedir", side_effect=[[self.github.pr], {**self.github.pr, **mudanca}]),
            ):
                self.rodar()
        self.assertEqual([], self.feitos)

    def test_nome_e_corpo_nao_autorizam_o_laco(self):
        self.github.pr["labels"] = []
        self.rodar()
        self.github.pr["labels"] = [{"name": "agent:loop"}]
        evento = self.github.eventos.pop()
        self.rodar()
        self.github.eventos = [{**evento, "event": "unlabeled"}]
        self.rodar()
        self.github.eventos = [{**evento, "actor": {"login": "triagem"}}]
        self.rodar()
        self.assertEqual([], self.feitos)

    def test_o_pedido_mais_recente_e_o_autor_exigem_escrita(self):
        self.github.eventos.append({**self.github.eventos[0], "actor": {"login": "triagem"}})
        self.rodar()
        self.github.eventos.pop()
        self.github.pr["user"]["login"] = "triagem"
        self.rodar()
        self.assertEqual([], self.feitos)

    def test_fork_e_rascunho_nao_entram(self):
        self.github.pr["draft"] = True
        self.rodar()
        self.github.pr["draft"] = False
        self.github.pr["head"]["repo"] = {"full_name": "fora/repo"}
        self.rodar()
        self.assertEqual([], self.feitos)


if __name__ == "__main__":
    unittest.main()
