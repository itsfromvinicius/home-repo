from pathlib import Path
import contextlib
import io
import unittest
import unittest.mock

from scripts.freios import reexecutar_registro
from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.test_registro_da_pr import HEAD, OUTRO, REPO


class ClienteFalso:
    def __init__(self, head=HEAD, execucoes=None):
        self.repositorio = REPO
        self.head = head
        self.execucoes = list(execucoes if execucoes is not None else [{"id": 91, "status": "completed"}])
        self.pedidos = []

    def pedir(self, metodo, caminho, corpo=None):
        self.pedidos.append((metodo, caminho))
        if metodo == "POST":
            return None
        if caminho.startswith("pulls/"):
            return {"head": {"sha": self.head}}
        atual = self.execucoes[0] if len(self.execucoes) == 1 else self.execucoes.pop(0)
        return {"workflow_runs": [atual] if atual else []}

    def reexecucoes(self):
        return [pedido for pedido in self.pedidos if pedido[0] == "POST"]


def rodar(cliente, pr="7"):
    esperas = []
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        codigo = reexecutar_registro.reexecutar(cliente, pr, esperas.append)
    return codigo, saida.getvalue(), esperas


class Reexecutar(unittest.TestCase):
    def test_reexecuta_o_run_do_head_atual_da_pr(self):
        cliente = ClienteFalso()
        codigo, saida, esperas = rodar(cliente)
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(cliente.reexecucoes(), [("POST", "actions/runs/91/rerun")])
        self.assertEqual(esperas, [])

    def test_procura_o_run_pelo_head_lido_da_pr_e_so_o_da_pull_request(self):
        cliente = ClienteFalso(head=OUTRO)
        rodar(cliente)
        busca = cliente.pedidos[1][1]
        self.assertIn("actions/workflows/registro-da-pr.yml/runs", busca)
        self.assertIn(f"head_sha={OUTRO}", busca)
        self.assertIn("event=pull_request", busca)

    def test_espera_o_run_em_andamento_terminar_antes_de_reexecutar(self):
        andamento = {"id": 91, "status": "in_progress"}
        cliente = ClienteFalso(execucoes=[andamento, andamento, {"id": 91, "status": "completed"}])
        codigo, saida, esperas = rodar(cliente)
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(len(esperas), 2)
        self.assertEqual(len(cliente.reexecucoes()), 1)

    def test_run_que_nao_termina_nao_e_reexecutado(self):
        cliente = ClienteFalso(execucoes=[{"id": 91, "status": "in_progress"}])
        codigo, saida, esperas = rodar(cliente)
        self.assertEqual(codigo, 1)
        self.assertIn("não terminou", saida)
        self.assertEqual(cliente.reexecucoes(), [])
        self.assertEqual(len(esperas), reexecutar_registro.TENTATIVAS)

    def test_sem_run_para_o_head_nao_ha_o_que_reexecutar(self):
        cliente = ClienteFalso(execucoes=[None])
        codigo, saida, _ = rodar(cliente)
        self.assertEqual(codigo, 0)
        self.assertIn("nenhum run", saida)
        self.assertEqual(cliente.reexecucoes(), [])

    def test_verde_da_segunda_tentativa_acorda_e_a_terceira_para(self):
        texto = (Path(__file__).parents[2] / ".github/workflows/reexecutar-registro-da-pr.yml").read_text()
        self.assertNotIn("run_attempt == 1", texto)
        cliente = ClienteFalso(execucoes=[dict(id=11, status="completed", run_attempt=3)])
        self.assertIn("teto", rodar(cliente)[1])
        self.assertFalse(cliente.reexecucoes())

    def test_verde_mais_novo_refaz_so_o_vermelho_anterior_do_mesmo_head(self):
        def run(numero, resultado, head=HEAD):
            return dict(
                id=numero, run_number=numero, head_sha=head, conclusion=resultado, run_attempt=1, event="pull_request"
            )

        cliente = ClienteFalso()
        runs = [run(1, "failure"), run(2, "failure", OUTRO), run(3, "success"), run(4, "failure")]
        runs.append(dict(run(0, "failure"), run_attempt=3))
        with unittest.mock.patch.object(cliente, "pedir", return_value={"workflow_runs": runs}) as pedir:
            reexecutar_registro.antigos(cliente, HEAD, 3)
            self.assertEqual([x.args[1] for x in pedir.call_args_list if x.args[0] == "POST"], ["actions/runs/1/rerun"])


class Linha(unittest.TestCase):
    def test_main_sem_pr_ou_repositorio_sai_com_2(self):
        for env in ({}, {"PR": "7"}, {"GITHUB_REPOSITORY": REPO}, {"GITHUB_REPOSITORY": REPO, "PR": "sete"}):
            with self.subTest(env=env), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(reexecutar_registro.main(env), 2)

    def test_reexecuta_no_repo_de_trabalho_e_sem_ele_no_proprio(self):
        for pedido, esperado in (({"REPO_DE_TRABALHO": "a/b"}, "a/b"), ({"REPO_DE_TRABALHO": ""}, REPO), ({}, REPO)):
            for alvo in ({"PR": "7"}, {"VERDE": "3", "HEAD": HEAD}):
                with (
                    self.subTest(pedido=pedido, alvo=alvo),
                    contextlib.redirect_stdout(io.StringIO()),
                    unittest.mock.patch.object(reexecutar_registro, "Cliente") as cliente,
                ):
                    cliente.return_value = ClienteFalso(execucoes=[None])
                    self.assertEqual(reexecutar_registro.main({"GITHUB_REPOSITORY": REPO, **pedido, **alvo}), 0)
                    self.assertEqual(cliente.call_args.args[0]["GITHUB_REPOSITORY"], esperado)

    def test_erro_do_github_sai_com_2(self):
        class Quebrado:
            repositorio = REPO

            def pedir(self, metodo, caminho, corpo=None):
                raise ErroDoGitHub("o GitHub respondeu 403 a actions/runs/91/rerun")

        saida = io.StringIO()
        original = reexecutar_registro.Cliente
        reexecutar_registro.Cliente = lambda env: Quebrado()
        try:
            with contextlib.redirect_stdout(saida):
                codigo = reexecutar_registro.main({"GITHUB_REPOSITORY": REPO, "PR": "7"})
        finally:
            reexecutar_registro.Cliente = original
        self.assertEqual(codigo, 2)
        self.assertIn("403", saida.getvalue())


if __name__ == "__main__":
    unittest.main()
