import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import github_api, sim_herdado
from scripts.freios.github_api import corpos_em_ordem, ler_pr
from scripts.freios.graves import correcao_do_registro
from scripts.freios.registro_da_pr import (
    Pr,
    com_veredito,
    falta_da_prova_no_head,
    falta_da_revisao,
    sim_registrado,
    veredito_que_reprova,
)

BUSCAR = sim_herdado.buscar


def registro(head, quem="OWNER", sim="Sim do dono: pode\n"):
    corpo = (
        f"Registro de revisão independente\n\nVeredito: CLEAN\nHead: {head}\nAutor: a\nRevisor: b\nRisco: BAIXA\n"
        f"Exige pessoa: sim\n{sim}Achados: 0"
    )
    campo = "submitted_at" if quem == "OWNER" else "created_at"
    return {"body": corpo, "author_association": quem, campo: "2027-01-01T00:00:00Z", "commit_id": head}


class Repositorio(unittest.TestCase):
    def setUp(self):
        self.pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.git("init", "-q", "-b", "main")
        self.commit("base", "base.txt")
        self.git("switch", "-q", "-c", "ramo")
        self.assinado = self.commit("proposta", "proposta.txt")
        self.git("switch", "-q", "main")
        self.commit("outra", "outra.txt")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")
        self.enterContext(mock.patch.object(sim_herdado, "buscar"))

    def git(self, *args):
        comando = ["git", "-C", self.pasta, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        return subprocess.run([*comando, *args], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, texto, arquivo):
        Path(self.pasta, arquivo).write_text(texto, encoding="utf-8")
        self.git("add", arquivo)
        self.git("commit", "-q", "-m", texto)
        return self.git("rev-parse", "HEAD")

    def juntar(self):
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        return self.git("rev-parse", "HEAD")

    def herdar(self, head, *registros, base="main"):
        dados = {"head": head, "base": base, "registros": corpos_em_ordem(registros or [registro(self.assinado)])}
        return sim_herdado.herdar(self.pasta, 7, dados)

    def vale(self, dados):
        return any(sim_registrado(r, dados["head"]) for r in dados["registros"])

    def test_juncao_da_main_sem_conflito_mantem_sim_e_parecer(self):
        head = self.juntar()
        dados = self.herdar(head)
        self.assertTrue(self.vale(dados))
        self.assertIsNone(falta_da_revisao(dados["registros"], head, "dono"))
        self.assertEqual(self.assinado, dados["herdado"])

    def juntar_com_conflito(self):
        self.git("switch", "-q", "main")
        self.commit("import da main", "proposta.txt")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")
        with self.assertRaises(subprocess.CalledProcessError):
            self.juntar()

    def da_fabrica(self, head):
        juncao = registro(head, sim="")
        return dict(juncao, body=juncao["body"].replace("Revisor: b", "Revisor: junção da Fábrica (execução 9)"))

    def test_clean_da_juncao_nao_leva_o_sim_a_codigo_novo_fora_do_conflito(self):
        self.juntar_com_conflito()
        Path(self.pasta, "outra.txt").write_text("código que ninguém pediu", encoding="utf-8")
        self.git("add", "outra.txt")
        head = self.commit("os dois lados", "proposta.txt")
        self.assertFalse(self.vale(self.herdar(head, registro(self.assinado), self.da_fabrica(head))))

    def test_conflito_so_mantem_o_sim_com_o_clean_da_juncao_da_fabrica(self):
        self.juntar_com_conflito()
        head = self.commit("os dois lados", "proposta.txt")
        sim, juncao = registro(self.assinado), self.da_fabrica(head)
        self.assertTrue(self.vale(self.herdar(head, sim, juncao)))
        self.assertFalse(self.vale(self.herdar(head, sim, registro(head, sim=""))))
        de_fora = dict(juncao, author_association="COLLABORATOR")
        self.assertFalse(self.vale(self.herdar(head, sim, de_fora)))

    def test_busca_a_ponta_e_a_main_que_faltam_no_checkout(self):
        vazio = self.enterContext(tempfile.TemporaryDirectory())
        head = self.juntar()
        self.git("update-ref", "refs/pull/7/head", head)
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "ramo")
        subprocess.run(["git", "init", "-q", vazio], check=True)
        subprocess.run(["git", "-C", vazio, "remote", "add", "origin", self.pasta], check=True)
        self.pasta = vazio
        self.assertFalse(self.vale(self.herdar(head)))
        with mock.patch.object(sim_herdado, "buscar", BUSCAR):
            self.assertTrue(self.vale(self.herdar(head)))

    def juntar_de_novo(self):
        self.git("switch", "-q", "main")
        self.commit("mais", "mais.txt")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")
        return self.juntar()

    def test_duas_juncoes_seguidas_mantem(self):
        self.juntar()
        self.assertTrue(self.vale(self.herdar(self.juntar_de_novo())))

    def test_recusas_do_commit_assinado_e_do_meio_seguem_na_ponta(self):
        meio = self.juntar()
        head = self.juntar_de_novo()
        for sha in (self.assinado, meio):
            for corpo in (f"Correção do registro {sha}: x", f"Correção do registro {sha[:7]}: x"):
                with self.subTest(corpo):
                    self.assertIsNotNone(correcao_do_registro(self.com_recado(head, corpo), head))
            with self.subTest(sha):
                lidos = self.com_recado(head, f"Veredito: FINDINGS\nHead: `{sha.upper()}`")
                self.assertEqual("FINDINGS", veredito_que_reprova(com_veredito(lidos), head))
                aberta = self.com_recado(head, f"<!-- fabrica:seguranca-sem-conserto {sha} -->")
                self.assertIn(f"<!-- fabrica:seguranca-sem-conserto {head} -->", aberta)

    def test_recusa_de_outro_commit_nao_passa_para_a_ponta(self):
        head = self.juntar()
        outro = self.git("rev-parse", "main")
        corpos = (f"Correção do registro {outro}: x", f"Correção do registro {self.assinado[:6]}: x")
        for corpo in corpos:
            lidos = self.com_recado(head, corpo)
            self.assertIsNone(correcao_do_registro(lidos, head))
            self.assertEqual(3, len(lidos))
            self.assertEqual(sorted(um.quando for um in lidos), [um.quando for um in lidos])

    def com_recado(self, head, corpo):
        recado = {"body": corpo, "author_association": "OWNER", "created_at": "2027-01-01T01:00:00Z"}
        return self.herdar(head, registro(self.assinado), recado)["registros"]

    def test_commit_com_conteudo_nao_herda(self):
        for head in (self.commit("novo", "novo.txt"), self.juntar()):
            dados = self.herdar(head)
            self.assertFalse(self.vale(dados))
            self.assertNotIn("herdado", dados)

    def test_juncao_que_mudou_conteudo_nao_herda(self):
        self.git("merge", "-q", "--no-ff", "--no-commit", "main")
        Path(self.pasta, "proposta.txt").write_text("trocado na junção", encoding="utf-8")
        self.git("commit", "-q", "-am", "junção")
        self.assertFalse(self.vale(self.herdar(self.git("rev-parse", "HEAD"))))

    def test_juncao_de_ramo_que_nao_e_a_main_nao_herda(self):
        self.git("switch", "-q", "-c", "outro", "main")
        self.commit("intruso", "intruso.txt")
        self.git("switch", "-q", "ramo")
        self.git("merge", "-q", "--no-ff", "--no-edit", "outro")
        self.assertFalse(self.vale(self.herdar(self.git("rev-parse", "HEAD"))))

    def test_comentario_solto_sem_sim_ou_outra_base_nao_herdam(self):
        head = self.juntar()
        for um in (registro(self.assinado, "MEMBER"), registro(self.assinado, sim="")):
            self.assertNotIn("herdado", self.herdar(head, um))
        self.assertFalse(self.vale(self.herdar(head, base="outra")))

    def test_commit_desconhecido_nao_herda(self):
        self.assertFalse(self.vale(self.herdar("f" * 40)))

    def test_leitura_da_pr_herda_e_a_prova_do_commit_assinado_segue_valendo(self):
        head = self.juntar()
        pr = {"head": {"sha": head}, "base": {"ref": "main"}, "body": "", "changed_files": 0}
        cliente = mock.Mock()
        cliente.pedir.return_value = pr
        cliente.todas.side_effect = lambda rota: [registro(self.assinado)] if rota.endswith("reviews") else []
        with mock.patch.dict("os.environ", GITHUB_WORKSPACE=self.pasta):
            dados = ler_pr(cliente, 7)
        self.assertTrue(self.vale(dados))
        prova = f"## Prova real\n\nHead: {self.assinado}\n\nRodei o comando numa cópia e a saída foi a esperada.\n"
        self.assertIsNone(falta_da_prova_no_head(Pr(prova, head, herdado=dados["herdado"])))
        self.assertIsNotNone(falta_da_prova_no_head(Pr(prova, head)))
        de_outro = prova.replace(self.assinado, "c" * 40)
        self.assertIsNotNone(falta_da_prova_no_head(Pr(de_outro, head, herdado=dados["herdado"])))
        da_revisao = {self.assinado: "completa"}
        ler = mock.Mock(side_effect=lambda _, numero, lidos: da_revisao.get(lidos["head"]))
        with (
            mock.patch.dict("os.environ", GITHUB_WORKSPACE=self.pasta),
            mock.patch.object(github_api, "ler_prova", ler),
        ):
            self.assertEqual("completa", ler_pr(cliente, 7)["prova"])


if __name__ == "__main__":
    unittest.main()
