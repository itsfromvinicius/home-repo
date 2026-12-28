import contextlib
import io
import unittest
from unittest import mock

from scripts.fabrica import passo
from scripts.freios.github_api import registro_datado
from scripts.freios.registro_da_pr import conferir, pr_lida

REPO = "itsfromvinicius/fabrica-teste"
RAMO = "agent/issue-7-99"
VELHO, HEAD = "a" * 40, "b" * 40
CORPO = f"""## Summary

**Door:** two-way

**Atenção:** BAIXA

**Muda o produto:** não

## Prova real

PROVADO 100% REAL
Head: {HEAD}

Reproduzi a mudança em uma cópia isolada e conferi o resultado esperado.

**Categoria:** conserto

Closes https://github.com/{REPO}/issues/7

Built unattended by [this run](https://github.com/{REPO}/actions/runs/99).
"""
ACHADO = "- Achado 1: scripts/x.py:3 | nada chama a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio"


def registro(head, risco="BAIXA", achado=""):
    linhas = [f"Veredito: {'FINDINGS' if achado else 'CLEAN'}", f"Head: {head}", "Autor: agent-implement"]
    linhas += [
        "Revisor: agent-review (execução 1)",
        f"Risco: {risco}",
        "Muda o produto: não",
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

    def rodar(self, merge="ligada", ramo=RAMO):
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
            passo.main({"BRANCH": ramo, "FABRICA_MERGE": merge})
        return dito.getvalue()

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
        self.feitos = []
        self.github.pr["body"] = CORPO.replace("two-way", "one-way")
        self.github.revisoes = [registro(HEAD)]
        self.rodar()
        self.assertEqual(desarme, self.feitos[0])
        self.assertEqual("agent:blocked", self.feitos[1][-1])
        self.github.pr["body"] = CORPO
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

    def test_todo_risco_com_prova_e_duas_negativas_pode_juntar(self):
        for risco in ("BAIXA", "MÉDIA", "ALTA"):
            self.github.pr["body"] = CORPO.replace("BAIXA", risco)
            self.github.revisoes = [registro(HEAD, risco)]
            self.assertIn(": juntar ", self.rodar())

    def test_desarma_com_chave_desligada_bloqueio_ou_novo_commit_em_teste(self):
        self.github.pr["auto_merge"] = {"merge_method": "merge"}
        for chave, rotulos in (("desligada", []), ("ligada", [{"name": "agent:blocked"}]), ("ligada", [])):
            self.feitos, self.github.pr["labels"] = ([], [*rotulos, {"name": "agent:loop"}])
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

    def test_rele_produto_e_prova_antes_de_juntar_e_desarma_se_mudaram(self):
        ler = passo.ler_estado
        self.github.pr["auto_merge"] = {"merge_method": "merge"}

        def trocar(*args):
            resultado = ler(*args)
            self.github.pr["body"] = CORPO.replace("PROVADO 100% REAL", "Prova depois de entrar")
            return resultado

        with mock.patch.object(passo, "ler_estado", trocar):
            self.rodar()
        self.assertEqual(("pr", "merge", "12", "--disable-auto"), self.feitos[0])
        self.assertEqual("agent:blocked", self.feitos[1][-1])

    def test_sem_prova_concluida_deste_head_ate_baixa_para(self):
        for marca in (
            "",
            "Prova depois de entrar",
            "PROVADO 100% REAL\nProva depois de entrar",
            "PROVADO 100% REAL\nNÃO COBERTO",
            "PROVADO 100% REAL\nProva depois de entrar:",
            "PROVADO 100% REAL\n## Prova real",
        ):
            self.github.pr["body"] = CORPO.replace("PROVADO 100% REAL", marca)
            self.assertIn(": pessoa ", self.rodar())
        self.github.pr["body"] = CORPO.replace(HEAD, VELHO)
        self.assertIn(": pessoa ", self.rodar())

    def test_alta_com_campos_de_prova_adiada_mesmo_sem_marca_visivel(self):
        for marca in ("", "<!-- Prova depois de entrar -->", "> Prova depois de entrar"):
            for campo in ("Primeiro caso real", "Provado agora"):
                with self.subTest(marca=marca, campo=campo):
                    self.github.pr["body"] = (
                        CORPO.replace("BAIXA", "ALTA") + f"\n{marca}\n**{campo}:** conferir na main"
                    )
                    self.assertIn(": pessoa ", self.rodar())

    def test_produto_exige_nao_explicito_do_autor_e_de_cada_revisor_independente(self):
        for resposta in ("", "sim", "talvez", "não sei", "não\nMuda o produto: sim"):
            self.github.pr["body"] = CORPO.replace("**Muda o produto:** não", f"Muda o produto: {resposta}")
            self.assertIn(": pessoa ", self.rodar())
            self.github.pr["body"] = CORPO
            outra = registro(HEAD)
            outra["body"] = outra["body"].replace("Muda o produto: não", f"Muda o produto: {resposta}")
            self.github.revisoes = [registro(HEAD), outra]
            self.assertIn(": pessoa ", self.rodar())
            self.github.revisoes = [registro(HEAD)]

    def test_registro_antigo_continua_valido_mas_nao_automatico(self):
        antigo = registro(HEAD)
        antigo["body"] = antigo["body"].replace("Muda o produto: não", "")
        self.github.pr["body"] = CORPO.replace("**Muda o produto:** não", "")
        self.github.revisoes = [antigo]
        with mock.patch.object(passo, "fazer") as fazer:
            self.rodar()
        vez, acao = fazer.call_args.args
        self.assertIsNone(vez.estado.falta_no_registro)
        self.assertEqual(passo.laco.PESSOA, acao.acao)

    def test_nao_herda_confirmacao_de_outro_head_ou_do_autor(self):
        atual = registro(HEAD)
        atual["body"] = atual["body"].replace("Muda o produto: não", "")
        self.github.revisoes = [registro(VELHO), atual]
        self.assertIn(": pessoa ", self.rodar())
        atual["body"] = registro(HEAD)["body"].replace("agent-review (execução 1)", "dono")
        self.assertIn(": pessoa ", self.rodar())

    def test_veto_por_caminho_inclusive_renomeado(self):
        for nome in (
            "scripts/apagar_teste.py",
            "scripts/chave_pagina.py",
            "scripts/robo_facebook/postar.py",
            "scripts/coletor/pessoa.py",
            "scripts/posts_x/gasto.py",
            "scripts/pods/api.py",
            "scripts/video/publicar/envio.py",
            "scripts/coletor/segredo.py",
            "scripts/crew_chefes_portao.py",
            "scripts/fabrica/passo.py",
            "scripts/fabrica/porta.py",
            "scripts/fabrica/porta_crew.py",
            "scripts/fabrica/laco.py",
            "scripts/freios/registro_da_pr.py",
            "scripts/crew_mesclar.py",
            "scripts/crew_porta.py",
            ".github/workflows/agent-loop.yml",
        ):
            with self.subTest(nome=nome):
                self.github.arquivos = [{"filename": "scripts/x.py", "previous_filename": nome}]
                self.assertIn(": pessoa ", self.rodar())

    def test_porta_sem_volta_e_registro_que_o_check_nao_aceita_ficam_para_uma_pessoa(self):
        self.github.pr["body"] = CORPO.replace("two-way", "one-way")
        self.rodar()
        self.parou("sem volta")
        self.feitos, self.github.pr["body"] = ([], CORPO.replace("**Categoria:** conserto", ""))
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
