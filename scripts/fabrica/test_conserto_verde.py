import unittest
from unittest.mock import patch, Mock

from scripts.fabrica import passo, puro, entrada
from scripts.fabrica.test_passo import HEAD, REPO, RAMO, VELHO, GitHub, registro, ACHADO, SEM_PROVA, PROVA_DEPOIS
from scripts.freios import registro_da_pr as regra
from scripts.freios.github_api import ErroDoGitHub, registro_datado


class Grave(unittest.TestCase):
    def setUp(self):
        self.pr = regra.Pr(
            SEM_PROVA,
            HEAD,
            registros=[registro(HEAD)["body"]],
            arquivos=["scripts/logins.py"],
            autor="itsfromvinicius",
            repositorio=REPO,
            criada="2026-01-01",
            cartao_desde="2025-01-01",
        )

    def test_baixa_sem_prova(self):
        self.assertFalse(regra.decidir(self.pr)[0])

    def test_adiamento_so_com_sim_no_head(self):
        self.pr.corpo = (SEM_PROVA + PROVA_DEPOIS).replace("BAIXA", "ALTA")
        self.pr.arquivos = ["scripts/fabrica/passo.py"]
        self.assertFalse(regra.decidir(self.pr)[0])
        corpo = "Registro de revisão independente\n\n" + registro(HEAD)["body"].replace(
            "pessoa: não", "pessoa: sim\nSim do dono: aceito adiar"
        )
        for head in (VELHO, HEAD):
            self.pr.registros = [
                registro_datado(dict(body=corpo, commit_id=head, author_association="OWNER", submitted_at="agora"))
            ]
            self.assertEqual(head == HEAD, regra.decidir(self.pr)[0])


class Ciclo(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))
        self.api = GitHub()
        self.api.pr["user"] = dict(login="itsfromvinicius", id=1)
        self.api.pr["base"]["sha"] = VELHO
        self.api.revisoes = []
        self.api.execucoes["agent-review.yml"] = []
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(entrada, "permissao_por_id", return_value="write"))

    def agir(self, acao):
        self.gh.reset_mock()
        if acao.endswith(".yml"):
            passo.continuar(self.api, RAMO, acao)
        else:
            passo.automatico(self.api, 12, acao, self.api.pr["head"]["sha"])
        return [v for c in self.gh.call_args_list for v in c.args]

    def parecer(self, achado=""):
        head = self.api.pr["head"]["sha"]
        self.api.revisoes.append(dict(registro(head, achado=achado), commit_id=head))
        self.api.execucoes["agent-review.yml"].append("success")
        return self.agir("agent-review.yml")

    def test_comum_abre_revisa_libera(self):
        self.assertIn("agent:review", self.agir("opened"))
        self.assertIn("--auto", self.parecer())
        for etiqueta in ("needs-a-human", "agent:blocked"):
            self.api.pr.update(auto_merge=True, labels=[dict(name=etiqueta)])
            self.assertIn("--disable-auto", self.agir("labeled"))
            self.api.pr.update(auto_merge=None, labels=[])
            self.assertIn(HEAD, self.agir("unlabeled"))

    def test_achados_conserto_conferencia(self):
        self.assertIn("agent:implement", self.parecer(ACHADO))
        self.api.pr["head"]["sha"] = "c" * 40
        self.api.execucoes["agent-implement-pr.yml"].append("success")
        self.assertIn("agent:review", self.agir("agent-implement-pr.yml"))
        self.assertIn("c" * 40, self.parecer())

    def test_push_apos_clean(self):
        self.parecer()
        self.api.pr["auto_merge"] = True
        self.api.pr["head"]["sha"] = "c" * 40
        chamadas = self.agir("synchronize")
        self.assertIn("--disable-auto", chamadas)
        self.assertIn("agent:review", chamadas)
        self.assertNotIn("--auto", chamadas)

    def test_falha_na_revisao(self):
        self.api.execucoes["agent-review.yml"] = ["failure"]
        evento = dict(CONCLUSAO="failure", HEAD_SHA=HEAD)
        passo.continuar(self.api, RAMO, "agent-review.yml", evento)
        self.assertIn("agent:blocked", self.gh.call_args_list[0].args)
        self.gh.reset_mock()
        evento["HEAD_SHA"] = VELHO
        passo.continuar(self.api, RAMO, "agent-review.yml", evento)
        self.gh.assert_not_called()

    def test_merge_puro_confere_pais_e_arvore(self):
        for pais, arvore, esperado in [
            (f"{HEAD} {VELHO}", "igual", True),
            (f"{HEAD} {VELHO}", "outra", False),
            (HEAD, "igual", False),
        ]:
            saidas = [Mock(stdout=s) for s in ("", pais, "igual", arvore)]
            with patch.object(puro.subprocess, "run", side_effect=saidas):
                self.assertEqual(esperado, passo.merge_puro(self.api.pr, HEAD))

    def sincronizar_merge_puro(self):
        self.api.pr["auto_merge"] = True
        self.gh.side_effect = self.desligar_auto
        env = dict(ACAO="synchronize", PR="12", ATOR="dono", ATOR_ID="1", ANTES="c" * 40, HEAD_SHA=HEAD, LIGADA="true")
        with patch.object(passo, "Cliente", return_value=self.api), patch.object(puro, "subprocess") as git:
            git.run.side_effect = [Mock(stdout=s) for s in ("", f"{env['ANTES']} {VELHO}", "igual", "igual")]
            passo.main(env)

    def desligar_auto(self, *args):
        if args[-1] == "--disable-auto":
            self.api.pr["auto_merge"] = None

    def conferir_falha_de_leitura(self, motivo):
        for travada in (False, True):
            with self.subTest(travada=travada):
                self.api.pr["labels"] = [{"name": "needs-a-human"}] if travada else []
                self.gh.reset_mock()
                with self.assertRaisesRegex(ErroDoGitHub, motivo):
                    self.sincronizar_merge_puro()
                self.gh.assert_called_once_with("pr", "merge", "12", "--disable-auto")

    def test_merge_puro_desarma_antes_da_lista_incompleta(self):
        self.api.pr["changed_files"] = len(self.api.arquivos) + 1
        self.conferir_falha_de_leitura("lista de arquivos incompleta")

    def test_merge_puro_desarma_antes_do_erro_503(self):
        with patch.object(self.api, "todas", side_effect=ErroDoGitHub("503")):
            self.conferir_falha_de_leitura("503")

    def test_merge_puro_preserva_espera_so_com_clean_anterior(self):
        anterior = "c" * 40
        self.api.revisoes = [dict(registro(anterior), commit_id=anterior)]
        self.api.pr["labels"] = []
        self.api.revisado = anterior
        self.api.execucoes["agent-review.yml"] = ["success"]
        self.sincronizar_merge_puro()
        with (
            patch.object(passo, "Cliente", return_value=self.api),
            patch.object(passo, "merge_puro", return_value=True),
        ):
            passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.gh.assert_called_once_with("pr", "merge", "12", "--disable-auto")

    def test_merge_puro_sem_clean_anterior_pede_revisao(self):
        anterior = "c" * 40
        for registros in (
            [],
            [registro(anterior)],
            [dict(registro(VELHO), commit_id=VELHO)],
        ):
            with self.subTest(registros=registros):
                self.gh.reset_mock()
                self.api.revisoes = registros
                self.sincronizar_merge_puro()
                self.gh.assert_any_call("pr", "merge", "12", "--disable-auto")
                self.gh.assert_any_call("pr", "edit", "12", "--add-label", "agent:review")
                self.assertEqual(self.gh.call_count, 2)

    def test_push_rapido_antes_da_abertura(self):
        passo.automatico(self.api, 12, "opened", VELHO)
        self.gh.assert_not_called()
        self.assertIn("agent:review", self.agir("synchronize"))

    def test_nao_arma_com_parecer_solto_ou_sem_escrita(self):
        self.api.revisoes = [registro(HEAD)]
        self.assertNotIn("--auto", self.agir("unlabeled"))
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        with patch.object(entrada, "permissao_por_id", return_value="read"):
            self.assertFalse(self.agir("unlabeled"))

    def test_nao_arma_com_parecer_de_outro_commit(self):
        self.api.revisoes = [dict(registro(HEAD), commit_id=VELHO)]
        self.assertNotIn("--auto", self.agir("ready_for_review"))
