import json
import os
import types
import unittest

from scripts import crew
from scripts.test_crew_uma_revisao import HEAD, REMOTE, Base, argumentos

ANTIGA = "conta-velha/test#5"
ATUAL = "dono/test#5"


def passo(etapa, worker):
    return {"etapa": etapa, "worker": worker, "antes": None, "at": "t", "achou": None}


def revisada(worker="t-antes", etapa="review"):
    return {
        "etapa": etapa,
        "worker": worker,
        "head": HEAD,
        "at": "2026-12-20T10:00:00+00:00",
        "historico": [passo(etapa, worker)],
    }


class NomesAntigos(Base):
    def setUp(self):
        super().setUp()
        repo = dict(path=self.repo, remote=REMOTE, nomes_antigos=["Conta-Velha/Test"], short="t")
        repo.update(branch="pi/{task}", default_branch="main")
        sem_github = {"remote": "none", "nomes_antigos": ["x/y"]}
        self.crew.write_text(os.environ["CREW_REPOS"], json.dumps({"Test": repo, "SemGithub": sem_github}))

    def guardar(self, livro):
        self.mod.gravar_livro({"tarefa:t-job": {"triagem": {"rota": "fazer"}}, **livro})

    def etapa(self, alvo, **campos):
        a = types.SimpleNamespace(**{"alvo": alvo, "marcar": None, "achou": None, "limpa": False, **campos})
        return self.crew.module("crew_etapas").comando(a)

    def test_a_etapa_guardada_no_nome_antigo_aparece_por_qualquer_nome(self):
        self.guardar({ANTIGA: revisada(etapa="prova")})
        for alvo in ("Test#5", "dono/Test#5", "Conta-Velha/Test#5"):
            with self.subTest(alvo):
                dito = self.etapa(alvo)
                self.assertEqual((dito["pr"], dito["etapa"], len(dito["historico"])), (ATUAL, "prova", 1))
        self.assertEqual(self.gh.chamadas, [])

    def test_o_passo_seguinte_grava_so_no_nome_atual_e_guarda_o_resto(self):
        self.guardar({ANTIGA: revisada(), "conta-velha/outro#5": revisada()})
        self.etapa("Test#5", marcar="prova", limpa=True)
        livro = self.livro()
        self.assertEqual(sorted(livro), ["conta-velha/outro#5", ATUAL, "tarefa:t-job"])
        self.assertEqual([item["etapa"] for item in livro[ATUAL]["historico"]], ["review", "prova"])
        self.assertEqual(livro["tarefa:t-job"], {"triagem": {"rota": "fazer"}})

    def test_a_segunda_revisao_e_recusada_mesmo_com_a_primeira_no_nome_antigo(self):
        self.guardar({ANTIGA: revisada()})
        with self.assertRaises(self.crew.Fail) as pego:
            self.revisar("rev-2", 5)
        self.assertIn("t-antes", str(pego.exception))

    def test_o_link_com_o_nome_antigo_e_a_mesma_pr(self):
        link = "https://github.com/Conta-Velha/Test/pull/5"
        self.assertEqual([alvo.chave for alvo in self.mod.do_texto("Test", "PR #5, " + link)], [ATUAL])

    def test_a_reserva_feita_no_nome_antigo_e_solta(self):
        self.guardar({ANTIGA: revisada("t-rev")})
        self.mod.liberar(argumentos(reserva_de_revisao=[ANTIGA]), "t-rev")
        self.assertEqual(list(self.livro()), ["tarefa:t-job"])

    def test_cancelar_por_qualquer_nome_remove_os_dois_pedidos_so_da_pr(self):
        mesclar = self.crew.module("crew_mesclar")
        os.makedirs(mesclar.pasta(), exist_ok=True)
        for alvo in (ANTIGA, ATUAL):
            with self.subTest(alvo=alvo):
                for arquivo in ("conta-velha_test-5", "dono_test-5", "conta-velha_test-6", "outro_test-5"):
                    mesclar.gravar(os.path.join(mesclar.pasta(), arquivo + ".json"), {})
                self.assertTrue(mesclar.comando(types.SimpleNamespace(alvo=alvo, cancelar=True))["cancelado"])
                self.assertEqual(
                    [os.path.basename(p) for p in mesclar.pedidos()], ["conta-velha_test-6.json", "outro_test-5.json"]
                )
        self.assertEqual(self.gh.chamadas, [])

    def test_cancelar_pelo_nome_antigo_quando_so_existe_o_pedido_antigo(self):
        mesclar = self.crew.module("crew_mesclar")
        os.makedirs(mesclar.pasta(), exist_ok=True)
        mesclar.gravar(os.path.join(mesclar.pasta(), "conta-velha_test-5.json"), {})
        mesclar.comando(types.SimpleNamespace(alvo=ANTIGA, cancelar=True))
        self.assertEqual(mesclar.pedidos(), [])

    def test_soltar_a_primeira_review_no_nome_novo_restaura_a_etapa_antiga(self):
        historico = [passo("implement", "t-autor")]
        self.guardar({ANTIGA: {"etapa": "implement", "historico": historico}, ATUAL: revisada("t-rev")})
        self.mod.liberar(argumentos(reserva_de_revisao=[ATUAL]), "t-rev")
        livro = self.livro()
        self.assertNotIn(ANTIGA, livro)
        self.assertEqual(livro[ATUAL]["etapa"], "implement")
        self.assertEqual(livro[ATUAL]["historico"], historico)
        self.assertIsNone(livro[ATUAL].get("worker"))

    def test_soltar_nao_pula_a_etapa_que_ja_existia_no_nome_novo(self):
        nova = revisada("t-rev")
        nova["historico"][0]["antes"] = "fix"
        nova["historico"].insert(0, passo("fix", "t-autor"))
        self.guardar({ANTIGA: {"etapa": "implement"}, ATUAL: nova})
        self.mod.liberar(argumentos(reserva_de_revisao=[ATUAL]), "t-rev")
        entrada = self.livro()[ATUAL]
        self.assertEqual(entrada["etapa"], "fix")
        self.assertEqual(entrada["historico"], [{**passo("fix", "t-autor"), "antes": "implement"}])

    def test_pr_nos_dois_nomes_junta_o_historico_e_vale_o_mais_novo(self):
        nova = {**revisada("t-nova", "fix"), "antes": [{"worker": "t-meio"}], "autorizadas": [{"worker": "t-nova"}]}
        antiga = {**revisada(), "antes": [{"worker": "t-primeira"}], "autorizadas": [{"worker": "t-antes"}]}
        self.guardar({ANTIGA: antiga, ATUAL: nova})
        junta = self.mod.ler_livro()[ATUAL]
        self.assertEqual((junta["etapa"], junta["worker"]), ("fix", "t-nova"))
        self.assertEqual([item["etapa"] for item in junta["historico"]], ["review", "fix"])
        self.assertEqual([item["worker"] for item in junta["antes"]], ["t-primeira", "t-antes", "t-meio"])
        self.assertEqual(junta["antes"][1], {campo: antiga[campo] for campo in ("worker", "head", "at")})
        self.assertEqual([item["worker"] for item in junta["autorizadas"]], ["t-antes", "t-nova"])

    def test_registro_atual_sem_revisor_nao_apaga_o_antigo(self):
        self.guardar({ANTIGA: revisada(), ATUAL: {"etapa": "prova", "worker": None, "head": None, "at": None}})
        junta = self.mod.ler_livro()[ATUAL]
        self.assertEqual((junta["etapa"], junta["worker"], junta["head"]), ("prova", "t-antes", HEAD))
        self.assertNotIn("antes", junta)

    def test_registro_antigo_sem_revisor_nao_inventa_revisao_anterior(self):
        self.guardar({ANTIGA: {"etapa": "implement", "worker": None}, ATUAL: revisada()})
        self.assertNotIn("antes", self.mod.ler_livro()[ATUAL])

    def test_a_mesma_revisao_nos_dois_nomes_nao_vira_anterior(self):
        self.guardar({ANTIGA: revisada(), ATUAL: revisada()})
        self.assertNotIn("antes", self.mod.ler_livro()[ATUAL])


class ReposDeVerdade(unittest.TestCase):
    def test_todo_repo_do_dono_conhece_o_nome_de_antes_da_troca_da_conta(self):
        with open(os.path.join(crew.ROOT, "repos.json"), encoding="utf-8") as f:
            repos = json.load(f)
        for nome, repo in repos.items():
            with self.subTest(nome):
                antigo = repo["remote"].replace("https://github.com/{dono}", "vinicius928e8r84")
                self.assertEqual(repo["nomes_antigos"], [antigo])


if __name__ == "__main__":
    unittest.main()
