import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import estado, juncao
from scripts.fabrica import test_depois_das_revisoes as base
from scripts.fabrica.test_depois_das_revisoes import ARMA, PESSOA, ROBO, Caso, DuasGastas
from scripts.fabrica.test_passo import HEAD, VELHO, registro
from scripts.freios import sim_no_pedido
from scripts.freios.github_api import ler_pr
from scripts.freios.registro_da_pr import COMPLETA

MAPA = "docs/fabrica-mapa.md"


TESTE_DO_RAMO = "scripts/test_y.py"
NOMES = {"mapa": MAPA, "x": "scripts/x.py", "y": "scripts/y.py", "teste": TESTE_DO_RAMO}


def git(*args, check=True):
    quem = ["-c", "user.name=a", "-c", "user.email=a@b.c"]
    return subprocess.run(["git", *quem, *args], check=check, capture_output=True, text=True).stdout.strip()


def commit(**arquivos):
    for chave, texto in arquivos.items():
        caminho = Path(NOMES[chave])
        caminho.parent.mkdir(exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "c")
    return git("rev-parse", "HEAD")


class Repositorio(DuasGastas):
    def __init__(self, reais, quem):
        super().__init__("scripts/x.py", MAPA, quem=quem)
        self.reais = reais

    def linhas_da_pr(self, ponta):
        faixa = f"main...{self.reais[ponta]}"
        nomes = git("diff", "--name-only", faixa).splitlines()
        return [{"filename": nome, "patch": git("diff", faixa, "--", nome)} for nome in nomes]

    def commits_da_pr(self, ponta):
        pessoa = {"author": self.quem, "committer": self.quem, "message": "junta a main"}
        falsos = {real: falso for falso, real in self.reais.items()}
        lidos = git("rev-list", "--reverse", f"main..{self.reais[ponta]}").splitlines()
        return [{"sha": falsos.get(real, real), "commit": pessoa} for real in lidos]


class ComGit(Caso):
    def repositorio(self, **inicial):
        anterior = os.getcwd()
        os.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(os.chdir, anterior)
        git("init", "-q", "-b", "main")
        commit(**inicial)
        git("switch", "-qc", "ramo")

    def na_main(self, **arquivos):
        git("switch", "-q", "main")
        commit(**arquivos)
        git("switch", "-q", "ramo")


class ConflitoNoMapa(ComGit):
    def juntar_a_mao(self, **resolucao):
        self.repositorio(mapa="regra\n", x="a = 1\n")
        revisado = commit(mapa="regra da PR\n", x="a = 2\n")
        self.na_main(mapa="regra da main\n", y="b = 1\n")
        git("merge", "-q", "main", check=False)
        juncao = commit(mapa="regra da PR\nregra da main\n", **resolucao)
        self.preparar(Repositorio({VELHO: revisado, HEAD: juncao}, PESSOA))

    def test_junta_feita_a_mao_sem_codigo_novo_segue_com_os_checks_verdes(self):
        self.juntar_a_mao()
        for _ in range(2):
            chamadas = self.rodar()
            self.assertEqual([], self.etiquetas(chamadas))
        self.assertIn(f"Commit revisado: {VELHO}", self.api.revisoes[-1]["body"])

    def test_junta_feita_a_mao_sem_codigo_novo_arma_a_mescla(self):
        self.juntar_a_mao()
        self.assertIn(ARMA, self.rodar())

    def test_junta_com_codigo_novo_pede_o_teste_que_prova(self):
        self.juntar_a_mao(x="a = 3\n")
        chamadas = self.rodar()
        self.assertEqual(["agent:implement"], self.etiquetas(chamadas))
        self.assertNotIn(ARMA, chamadas)


class ConsertoQueSomeNaMain(ComGit):
    def setUp(self):
        self.repositorio(x="a = 1\n", teste="espera 1\n")
        revisado = commit(x="a = 2\n")
        self.na_main(y="b = 1\n", teste="quebrado\n")
        git("merge", "-q", "main")
        commit(teste="espera 2\n")
        self.na_main(teste="espera 2\n")
        git("merge", "-q", "main")
        self.preparar(Repositorio({VELHO: revisado, HEAD: git("rev-parse", "HEAD")}, ROBO))

    def test_linhas_iguais_as_aprovadas_seguem_sozinhas(self):
        chamadas = self.rodar()
        self.assertIn(ARMA, chamadas)
        self.assertEqual([], self.etiquetas(chamadas))
        self.assertIn("nenhuma linha que a PR muda contra a main", self.api.revisoes[-1]["body"])

    def test_a_juncao_da_fabrica_nao_pergunta_ao_dono(self):
        self.api.revisoes.insert(0, dict(registro("e" * 40), commit_id="e" * 40))
        dados = ler_pr(self.api, 12)
        with patch.object(estado, "gh") as gh, patch.object(estado, "na_pr") as etiqueta:
            with contextlib.redirect_stdout(io.StringIO()):
                juncao.sem_terceira_revisao(self.api, 12, dados)
        gh.assert_not_called()
        etiqueta.assert_not_called()


class PedidoAutorizado(Caso):
    decidir = base.Conferencia.decidir

    def test_trava_com_volta_entra_depois_do_teste_sem_perguntar_ao_dono(self):
        api = DuasGastas("scripts/freios/graves.py")
        api.arquivos = [dict(api.arquivos[0], patch="+x = 1")]
        porta = "Door: two-way\nBlast Radius: pequeno"
        lido = registro(VELHO)
        lido["body"] = lido["body"].replace("Exige pessoa: não", f"Exige pessoa: não\n{porta}")
        api.revisoes = [dict(lido, commit_id=VELHO)]
        api.pr["body"] += f"\n{porta}\nDesfazer: reverter\n"
        self.enterContext(patch.object(sim_no_pedido, "pedido_autorizado", return_value=True))
        self.decidir(api, "asserção", "passou")
        self.assertIn("Door: two-way", api.revisoes[-1]["body"])
        with patch("scripts.freios.github_api.ler_prova", return_value=COMPLETA):
            chamadas = self.rodar()
        self.assertIn(ARMA, chamadas)
        self.assertEqual([], self.etiquetas(chamadas))


if __name__ == "__main__":
    unittest.main()
