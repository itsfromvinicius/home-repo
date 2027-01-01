import unittest
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_passo import HEAD, REPO, GitHub, registro
from scripts.freios import registro_da_pr as regra
from scripts.freios.github_api import registro_datado


class Verde(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))
        self.pr = regra.Pr("Door: two-way", HEAD, arquivos=["docs/x.md"])
        self.api = GitHub()
        self.api.pr["user"]["login"] = REPO.split("/")[0]
        self.api.pr["labels"] = []
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))

    def conferir(self, esperado, motivo=""):
        ok, texto = regra.decidir(self.pr)
        self.assertEqual(esperado, ok, texto)
        self.assertIn(motivo, texto)

    def test_check_passa_sem_parecer_no_comum(self):
        env = dict(GITHUB_REPOSITORY=REPO, PR="12", HEAD=HEAD)
        with patch.object(regra, "ler_da_api", return_value=self.pr):
            self.assertEqual(0, regra.main(env))

    def test_comum_sem_revisao_nem_formulario(self):
        self.conferir(True, "aviso")
        self.pr.corpo += "\nAtenção: ALTA\nFalta provar: CI"
        self.conferir(True)

    def test_vetos(self):
        for nome in ("needs-a-human", "agent:blocked"):
            self.pr.etiquetas = {nome}
            self.conferir(False, nome)
        self.pr.etiquetas = set()
        for porta in ("", "Door: outra", "Door: two-way\nDoor: one-way"):
            self.pr.corpo = porta
            self.conferir(False, "Door")

    def test_door_do_cartao_repetida_no_merge_danger_da_1185(self):
        self.pr.corpo = "## Para decidir\n- **Door:** two-way\n\n## Merge Danger\n\n**Door:** two-way"
        self.conferir(True)
        for outra in ("", "one-way", "talvez", "TWO-WAY"):
            with self.subTest(outra=outra):
                self.pr.corpo = f"- **Door:** two-way\n**Door:** {outra}"
                self.conferir(False, "Door")

    def test_one_way_so_com_sim_oficial_do_head(self):
        self.pr.corpo = "Door: one-way\n**Door:** one-way"
        motivo = "one-way: falta o Sim do dono neste head"
        pedido = registro(HEAD)["body"].replace("pessoa: não", "pessoa: sim\nSim do dono: autorizo")
        oficial = "Registro de revisão independente\n\n" + pedido
        for caso, registros in (
            ("sem sim", []),
            ("comentário", [oficial]),
            ("fora do registro", [registro_datado(dict(registro(HEAD), body=pedido, commit_id=HEAD))]),
            ("head antigo", [registro_datado(dict(registro(HEAD), body=oficial, commit_id="c" * 40))]),
        ):
            with self.subTest(caso=caso):
                self.pr.registros = registros
                self.assertEqual(regra.decidir(self.pr), (False, motivo))
        revisao = dict(registro(HEAD), body=oficial, commit_id=HEAD)
        self.pr.registros = [registro_datado(revisao)]
        self.conferir(True)
        self.api.pr["body"] = self.api.pr["body"].replace("Door:** two-way", "Door:** one-way") + "\nDoor: one-way"
        antigo = "c" * 40
        anterior = dict(revisao, commit_id=antigo, body=oficial.replace(HEAD, antigo))
        achado = dict(registro(HEAD, achado="x"), commit_id=HEAD, submitted_at="2027-01-02T00:00:00Z")
        for caso, pareceres in (
            ("sem sim", self.api.revisoes),
            ("sim antigo", [anterior]),
            ("FINDINGS posterior", [revisao, achado]),
            ("CLEAN posterior sem sim", [revisao, *self.api.revisoes]),
        ):
            with self.subTest(caso=caso):
                self.api.revisoes = pareceres
                self.assertEqual(self.auto(), ("pr", "edit", "12", "--add-label", "needs-a-human"))
        self.api.revisoes = [revisao, anterior]
        self.assertIn("--auto", self.auto())
        for nome in ("needs-a-human", "agent:blocked"):
            self.pr.etiquetas = {nome}
            self.conferir(False, nome)
        self.pr.etiquetas = set()
        for corpo in ("", "Door: one-way\nDoor:", "Door: one-way\nDoor: two-way"):
            self.pr.corpo = corpo
            self.conferir(False, "Door")

    def test_grave_e_a_propria_lista(self):
        for nome in ("scripts/freios/graves.py", ".github/workflows/registro-da-pr.yml", "scripts/posts_x/api.py"):
            self.pr.arquivos = [nome]
            self.conferir(False, "CLEAN")

    def test_achado_so_no_head(self):
        self.pr.registros = [registro(HEAD, achado="x")["body"], registro(HEAD)["body"]]
        self.conferir(False, "FINDINGS")
        self.pr.head = "f" * 40
        self.conferir(True)

    def test_sim_so_em_revisao_oficial_do_head(self):
        pedido = registro(HEAD)["body"].replace("pessoa: não", "pessoa: sim")
        self.pr.corpo += "\nSim do dono: autorizo"
        oficial = "Registro de revisão independente\n\n" + pedido.replace(
            "Achados:", "Sim do dono: aceito isso\nAchados:"
        )
        self.pr.registros = [pedido, oficial]
        self.conferir(False, "Sim do dono")
        for sha, ok in (("c" * 40, False), (HEAD, True)):
            self.pr.registros = [
                pedido,
                registro_datado(dict(body=oficial, commit_id=sha, author_association="OWNER", submitted_at="agora")),
            ]
            self.conferir(ok)

    def auto(self, acao="opened", head=HEAD, escrita=True):
        with patch.object(passo, "exigir") as exigir:
            passo.automatico(self.api, 12, acao if escrita else "sem-escrita", head)
            if exigir.called and exigir.call_args.args[1] == "comment":
                self.assertIn("Parada ·", exigir.call_args.args[-1])
                return exigir.call_args_list[-2].args
            return exigir.call_args.args if exigir.called else ()

    def test_arma_no_sha_com_clean_e_sem_fork(self):
        for acao in ("opened", "ready_for_review"):
            self.assertIn(HEAD, self.auto(acao))
        self.assertIn(HEAD, self.auto("edited"))
        self.assertFalse(self.auto(head="x"))
        self.api.pr["draft"] = True
        self.assertFalse(self.auto())
        self.api.pr["draft"] = False
        self.api.pr["head"]["repo"]["full_name"] = "fork/outro"
        with patch.object(passo, "ler_pr", wraps=passo.ler_pr) as ler:
            self.assertFalse(self.auto())
            ler.assert_not_called()

    def test_freios_vermelho_em_rascunho_nao_pede_conserto_nem_na_fabrica(self):
        self.api.checks[0].update(name="Freios", conclusion="failure")
        self.api.pr["draft"] = True
        with patch.object(passo, "aplicar") as aplicar:
            for ramo in (self.api.pr["head"]["ref"], "pi/externa"):
                self.api.pr["head"]["ref"] = ramo
                for acao in ("opened", "agent-review.yml", "falha"):
                    self.assertFalse(self.auto(acao))
                    aplicar.assert_not_called()
            self.api.pr["draft"] = False
            self.auto("ready_for_review")
            aplicar.assert_called_once()

    def test_so_arma_com_o_corpo_usado_na_decisao(self):
        pedir = self.api.pedir
        original = self.api.pr
        editada = dict(original, body=original["body"] + "\nTexto atualizado.")

        def ler(metodo, caminho, corpo=None):
            if caminho == "pulls/12":
                return next(leituras)
            return pedir(metodo, caminho, corpo)

        with patch.object(self.api, "pedir", side_effect=ler):
            leituras = iter([original, editada, original, original])
            self.assertFalse(self.auto())
            leituras = iter([original, editada, editada, editada])
            self.assertIn("--auto", self.auto())

    def test_antiga_com_clean_atual_arma(self):
        self.api.pr["created_at"] = "2024-01-01T00:00:00Z"
        self.api.arquivos = [{"filename": "scripts/logins.py"}]
        self.assertEqual(("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD), self.auto("edited"))

    def test_antiga_com_clean_vencido_pede_revisao(self):
        self.api.pr["created_at"] = "2024-01-01T00:00:00Z"
        anterior = "f" * 40
        self.api.revisoes = [dict(registro(anterior), commit_id=anterior)]
        self.api.execucoes["agent-review.yml"] = ["success"]
        self.assertIn("agent:review", self.auto("ready_for_review"))

    def test_antiga_de_fork_nao_entra(self):
        self.api.pr["created_at"] = "2024-01-01T00:00:00Z"
        self.api.pr["head"]["repo"]["full_name"] = "fork/outro"
        self.assertFalse(self.auto("edited"))

    def test_unico_clean_independente_e_prova_no_head_grave(self):
        self.pr.arquivos = ["scripts/freios/graves.py"]
        self.pr.corpo = self.api.pr["body"].replace("BAIXA", "ALTA")
        self.pr.registros = [registro(HEAD)["body"]]
        self.conferir(True)
        self.pr.registros = [registro(HEAD)["body"].replace("agent-implement", "agent-review (execução 1)")]
        self.conferir(False, "próprio autor")

    def test_bloqueio_e_push_sem_escrita_desarmam(self):
        self.api.pr["auto_merge"] = {"enabled": True}
        self.assertIn("--disable-auto", self.auto("synchronize", escrita=False))
        self.api.pr["labels"] = [{"name": "needs-a-human"}]
        self.assertIn("--disable-auto", self.auto("labeled"))
