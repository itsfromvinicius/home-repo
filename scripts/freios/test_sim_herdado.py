import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import sim_herdado
from scripts.freios.github_api import corpos_em_ordem, ler_pr
from scripts.freios.registro_da_pr import Pr, falta_da_prova_no_head, falta_da_revisao, sim_registrado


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

    def test_duas_juncoes_seguidas_mantem(self):
        self.juntar()
        self.git("switch", "-q", "main")
        self.commit("mais", "mais.txt")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "ramo")
        self.assertTrue(self.vale(self.herdar(self.juntar())))

    def test_commit_com_conteudo_nao_herda(self):
        self.assertFalse(self.vale(self.herdar(self.commit("novo", "novo.txt"))))
        self.assertFalse(self.vale(self.herdar(self.juntar())))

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
            self.assertFalse(self.vale(self.herdar(head, um)))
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


if __name__ == "__main__":
    unittest.main()
