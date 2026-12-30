import os
import unittest
from unittest.mock import patch

from scripts.fabrica import atualiza_pr, paradas, passo
from scripts.fabrica.test_passo import HEAD, VELHO, GitHub, registro, SEM_PROVA


class Plataforma(GitHub):
    def __init__(self):
        super().__init__()
        self.comentarios = []
        self.escritas = []
        self.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.rotular(paradas.BLOQUEIO)

    def rotular(self, nome):
        self.pr["labels"] = [dict(name=nome)]
        self.eventos.append(dict(id=len(self.eventos) + 1, event="labeled", label=dict(name=nome)))

    def todas(self, caminho):
        if caminho == "issues/12/comments":
            return self.comentarios
        return super().todas(caminho)

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "GET":
            return super().pedir(metodo, caminho, corpo)
        self.escritas.append((metodo, caminho))
        if metodo == "POST" and caminho == "issues/12/comments":
            self.comentarios.append(dict(corpo, id=44, user={"login": "github-actions[bot]"}))
        elif metodo == "PATCH" and caminho == "issues/comments/44":
            self.comentarios[-1].update(corpo)
        else:
            raise AssertionError(caminho)


class Desbloqueio(unittest.TestCase):
    def setUp(self):
        self.api = Plataforma()
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch.object(passo, "nova", return_value=True, create=True))

    def rodar(self, acao="labeled"):
        self.gh.reset_mock()
        passo.automatico(self.api, 12, acao, HEAD)
        return [v for c in self.gh.call_args_list for v in c.args]

    def conferir(self, motivo, quem):
        texto = self.api.comentarios[-1]["body"]
        self.assertIn(motivo, texto)
        self.assertIn("Quem resolve: " + quem, texto)
        self.assertIn("Próxima ação:", texto)

    def test_um_comentario_para_check_conflito_e_resolucao(self):
        self.api.checks[0]["conclusion"] = "failure"
        self.assertFalse(self.rodar())
        self.conferir("check vermelho: Freios", "chief")
        self.rodar()
        self.api.checks[0]["conclusion"] = "success"
        self.api.pr["mergeable"] = False
        self.assertFalse(self.rodar("edited"))
        self.conferir("conflito", "chief")
        self.api.pr["mergeable"] = True
        self.assertIn("--remove-label", self.rodar("edited"))
        self.conferir("resolvido", "Fábrica")
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")] + [("PATCH", "issues/comments/44")] * 2)

    def test_ci_de_pr_sem_parada_nao_inicia_trabalho(self):
        self.api.pr["labels"] = []
        self.api.revisoes = []
        for resultado in ("success", "failure"):
            passo.continuar(
                self.api, self.api.pr["head"]["ref"], "freios.yml", dict(HEAD_SHA=HEAD, CONCLUSAO=resultado)
            )
        self.gh.assert_not_called()

    def test_pat_so_para_mutacoes(self):
        with (
            patch.dict(os.environ, GITHUB_TOKEN="leitura", MUTACAO_PAT="etiquetas"),
            patch.object(passo.subprocess, "run") as run,
        ):
            passo.gh("pr", "edit", "12", "--remove-label", "agent:blocked")
            self.assertEqual(run.call_args.kwargs["env"]["GH_TOKEN"], "etiquetas")
            self.assertNotIn("GH_TOKEN", {k: v for k, v in os.environ.items() if v == "etiquetas"})

    def test_decisao_e_etiqueta_sem_motivo(self):
        self.api.rotular(paradas.PESSOA)
        self.api.pr["body"] = "Door: one-way"
        self.assertFalse(self.rodar())
        self.conferir("espera decisão", "dono")
        self.api.pr["body"] = "Door: two-way"
        self.assertIn("--remove-label", self.rodar("edited"))
        self.api.pr["labels"] = []
        self.assertIn("--auto", self.rodar("unlabeled"))

    def test_revisor_na_vps_ate_clean(self):
        self.api.arquivos = [dict(filename=".github/workflows/teste.yml")]
        self.api.pr["body"] = self.api.pr["body"].replace("BAIXA", "ALTA")
        self.api.revisoes = []
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")
        self.assertIn("VPS", self.api.comentarios[0]["body"])
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.assertIn("--remove-label", self.rodar("agent-review.yml"))

    def test_revisao_automatica_nao_e_parada(self):
        self.api.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        self.assertIn("--remove-label", self.rodar())
        self.conferir("falta revisão", "Fábrica")
        self.api.pr["labels"] = []
        self.assertIn("agent:review", self.rodar("unlabeled"))

    def test_falta_prova_e_conserto_em_curso(self):
        self.api.arquivos = [dict(filename="scripts/freios/graves.py")]
        self.api.pr["body"] = SEM_PROVA
        self.assertFalse(self.rodar())
        self.conferir("falta prova", "chief")
        self.api.pr["labels"].append(dict(name="agent:implement"))
        self.assertFalse(self.rodar())
        self.conferir("conserto em curso", "Fábrica")

    def test_marca_de_terceiro_nao_recebe_patch(self):
        self.api.comentarios.append(dict(id=9, user={"login": "outro"}, body=paradas.MARCA))
        self.assertIn("--remove-label", self.rodar())
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])

    def test_sem_evento_ou_leitura_incompleta_nao_libera(self):
        self.api.eventos = []
        self.assertNotIn("--remove-label", self.rodar())
        self.api.rotular(paradas.BLOQUEIO)
        self.api.checks = []
        self.assertNotIn("--remove-label", self.rodar())

    def test_evento_de_check_verde_reavalia_parada(self):
        self.api.checks[0]["conclusion"] = "failure"
        self.rodar()
        self.api.checks[0]["conclusion"] = "success"
        passo.continuar(self.api, self.api.pr["head"]["ref"], "freios.yml", dict(HEAD_SHA=HEAD, CONCLUSAO="success"))
        self.gh.assert_called_once_with("pr", "edit", "12", "--remove-label", "agent:blocked")

    def test_entrada_por_falha_nao_se_apaga_ao_receber_a_etiqueta(self):
        self.api.pr["labels"] = []
        self.api.revisoes = []
        self.assertIn("agent:blocked", self.rodar("falha"))
        self.conferir("execução falhou", "chief")
        self.api.rotular(paradas.BLOQUEIO)
        self.assertFalse(self.rodar())
        self.conferir("execução falhou", "chief")
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.assertIn("--remove-label", self.rodar("edited"))

    def test_decisao_de_produto_nao_vira_tecnica(self):
        parecer = dict(registro(HEAD), commit_id=HEAD)
        parecer["body"] = parecer["body"].replace("pessoa: não", "pessoa: sim").replace("produto: não", "produto: sim")
        self.api.revisoes = [parecer]
        self.assertIn("needs-a-human", self.rodar())
        self.conferir("espera decisão", "dono")

    def test_conflito_do_atualizador_mantem_recibo_sem_empilhar(self):
        with patch.object(atualiza_pr, "Cliente", return_value=self.api), patch.object(atualiza_pr, "gh") as gh:
            atualiza_pr.bloquear(12, HEAD, VELHO)
            gh.assert_called_once_with("pr", "edit", "12", "--add-label", "agent:blocked")
        self.api.pr["mergeable"] = False
        self.rodar()
        self.assertEqual(len(self.api.comentarios), 1)
        self.assertIn(atualiza_pr.marca(HEAD, VELHO), self.api.comentarios[0]["body"])
        self.conferir("conflito", "chief")

    def test_comentar_muda_data_da_pr_sem_impedir_retirada(self):
        pedir = self.api.pedir

        def mudar(metodo, rota, corpo=None):
            resposta = pedir(metodo, rota, corpo)
            if metodo == "POST":
                self.api.pr = dict(self.api.pr, updated_at="agora", comments=1)
            return resposta

        with patch.object(self.api, "pedir", side_effect=mudar):
            self.assertIn("--remove-label", self.rodar())

    def test_push_durante_comentario(self):
        pedir = self.api.pedir

        def mudar(metodo, rota, corpo=None):
            resposta = pedir(metodo, rota, corpo)
            if metodo == "POST":
                self.api.pr["head"]["sha"] = VELHO
            return resposta

        with patch.object(self.api, "pedir", side_effect=mudar):
            self.assertNotIn("--remove-label", self.rodar())

    def test_reaplicacao_nao_perde_etiqueta(self):
        pedir = self.api.pedir

        def mudar(metodo, rota, corpo=None):
            resposta = pedir(metodo, rota, corpo)
            if metodo == "POST":
                self.api.rotular(paradas.BLOQUEIO)
            return resposta

        with patch.object(self.api, "pedir", side_effect=mudar):
            self.assertNotIn("--remove-label", self.rodar())
