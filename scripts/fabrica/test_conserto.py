import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import conserto
from scripts.fabrica.entrega import git
from scripts.fabrica.test_passo import registro
from scripts.freios.github_api import corpos_em_ordem

INICIAL, PONTA, OUTRO = "a" * 40, "b" * 40, "c" * 40
TESTE = "scripts.test_conta.Conta.test_dobro"
FECHO = f"- Achado 1: fechado | Commit: {PONTA[:9]} | Teste: {TESTE}"
CASO = "import unittest\nfrom scripts.conta import dobrar\n\n\nclass Conta(unittest.TestCase):\n    def test_dobro(self):\n        self.assertEqual(6, dobrar(3))\n"


def achado(numero=1, perigo=3, repeticao=5, onde="scripts/x.py:3"):
    nota = perigo * repeticao
    return (
        f"- Achado {numero}: {onde} | defeito | Repetição: {repeticao} | Perigo: {perigo} | Nota: {nota} | Prova: rodei"
    )


def parecer(*achados, head=INICIAL, extra=""):
    dados = registro(head, achado="\n".join(achados))
    corpo = dados["body"].replace("Achados: 1", f"Achados: {len(achados)}") + extra
    return corpos_em_ordem([dict(dados, body=corpo, commit_id=head)])[0]


class Resposta(unittest.TestCase):
    def falta(self, texto, resposta=FECHO, **feito):
        dados = {"commits": (PONTA,), **feito}
        return conserto.falta(texto, conserto.Conserto(conserto.ler_resposta(resposta), **dados))

    def test_achado_comum_com_commit_deste_conserto_dispensa_revisao(self):
        self.assertIsNone(self.falta(parecer(achado())))
        com_prova = FECHO.replace(f"Teste: {TESTE}", "Prova: rodei o comando e saiu 0")
        self.assertIsNone(self.falta(parecer(achado()), com_prova))
        self.assertIsNone(self.falta(parecer(achado()), FECHO.replace(PONTA[:9], f"`{PONTA}`")))

    def test_achado_sem_resposta_valida_pede_revisao(self):
        respostas = {
            "vazia": "",
            "recusado": "- Achado 1: recusado | precisa do dono",
            "sem prova": f"- Achado 1: fechado | Commit: {PONTA[:9]} | Prova: ",
            "de outro commit": FECHO.replace(PONTA[:9], OUTRO[:9]),
            "de outro achado": FECHO.replace("Achado 1", "Achado 2"),
            "repetida": f"{FECHO}\n{FECHO}",
            "contraditória": f"{FECHO}\n- Achado 1: recusado | mudei de ideia",
        }
        for nome, resposta in respostas.items():
            with self.subTest(nome):
                self.assertIn("achado 1 foi recusado ou ficou sem resposta", self.falta(parecer(achado()), resposta))
        self.assertIn("achado 1", self.falta(parecer(achado()), commits=()))
        self.assertIn("achado 1", self.falta(parecer(achado()), commits=(PONTA, PONTA[:9] + "c" * 31)))

    def test_todos_os_achados_que_seguram_precisam_de_resposta(self):
        dois = parecer(achado(1), achado(2))
        self.assertIn("achado 2", self.falta(dois))
        self.assertIsNone(self.falta(dois, f"{FECHO}\n{FECHO.replace('Achado 1', 'Achado 2')}"))
        self.assertIsNone(self.falta(parecer(achado(1), achado(2, perigo=2, repeticao=2))))

    def test_perigo_5_sempre_pede_a_segunda(self):
        self.assertIn("Perigo 5", self.falta(parecer(achado(perigo=5, repeticao=0)), medidos=[TESTE]))

    def test_perigo_5_na_segunda_so_fecha_com_teste_medido(self):
        grave, so_prova = parecer(achado(perigo=5)), FECHO.replace("Teste:", "Prova:")
        self.assertIsNone(self.falta(grave, medidos=[TESTE], segunda=True))
        for resposta, medidos in ((FECHO, []), (FECHO, [f"{TESTE}_outro"]), (so_prova, [TESTE]), ("", [TESTE])):
            with self.subTest(resposta=resposta, medidos=medidos):
                self.assertIn("achado 1", self.falta(grave, resposta, medidos=medidos, segunda=True))
        self.assertIn("achado 1", self.falta(grave, commits=(OUTRO,), medidos=[TESTE], segunda=True))

    def test_perigo_4_so_fecha_com_teste_medido(self):
        grave = parecer(achado(perigo=4))
        self.assertIsNone(self.falta(grave, medidos=[TESTE]))
        self.assertIn("Perigo 4", self.falta(grave))
        so_prova = FECHO.replace("Teste:", "Prova:")
        self.assertIn("Perigo 4", self.falta(grave, so_prova, medidos=[TESTE]))

    def test_registro_ilegivel_pede_revisao(self):
        for troca in (("Achados: 1", "Achados: 2"), ("Achados: 1", "Achados: 0"), ("Nota: 15", "Nota: 14")):
            with self.subTest(troca):
                self.assertIn("não consegui ler", self.falta(parecer(achado()).replace(*troca)))
        self.assertIsNone(self.falta(parecer(), ""))

    def test_linha_ilegivel_com_contagem_so_das_legiveis_pede_revisao(self):
        dois = parecer(achado(1), achado(2).replace("Nota: 15", "Nota: 14"))
        for contados in ("Achados: 1", "Achados: 2"):
            with self.subTest(contados):
                self.assertIn("não consegui ler", self.falta(dois.replace("Achados: 2", contados)))

    def test_so_teste_do_repositorio_e_ate_dez_sao_medidos(self):
        estranhos = ("os.system.X.test_y", "scripts.conta.Conta.test_dobro", f"{TESTE}; ls")
        linhas = [f"- Achado {n}: fechado | Commit: {PONTA} | Teste: {t}" for n, t in enumerate((*estranhos, TESTE), 1)]
        self.assertEqual([TESTE], conserto.testes_citados(conserto.ler_resposta("\n".join(linhas))))
        muitos = [f"- Achado {n}: fechado | Commit: {PONTA} | Teste: {TESTE}{n}" for n in range(12)]
        self.assertEqual(10, len(conserto.testes_citados(conserto.ler_resposta("\n".join(muitos)))))


class Parecer(unittest.TestCase):
    def test_vale_o_unico_parecer_do_commit_recebido(self):
        limpo, ruim, velho = parecer(), parecer(achado()), parecer(achado(), head=OUTRO)
        self.assertEqual(ruim, conserto.parecer_de([velho, limpo, ruim], INICIAL))
        self.assertEqual(limpo, conserto.parecer_de([velho, limpo], INICIAL))
        self.assertIsNone(conserto.parecer_de([ruim, parecer(achado(perigo=4))], INICIAL))
        self.assertIsNone(conserto.parecer_de([velho], INICIAL))
        self.assertIsNone(conserto.parecer_de([str(ruim)], INICIAL))

    def test_achado_em_comentario_traz_o_revisor_de_volta(self):
        limpo, comentario = parecer(), str(parecer(achado(perigo=5)))
        for registros in ([limpo, comentario], [comentario, limpo], [parecer(achado()), comentario]):
            self.assertIsNone(conserto.parecer_de(registros, INICIAL))
        self.assertEqual(limpo, conserto.parecer_de([parecer(), limpo, str(parecer())], INICIAL))


class HeadComTexto(unittest.TestCase):
    def test_achado_em_comentario_com_texto_depois_do_sha_impede_a_dispensa(self):
        comentario = str(parecer(achado(perigo=5))).replace(INICIAL, f"{INICIAL} (ponta revisada)")
        self.assertIsNone(conserto.parecer_de([parecer(), comentario], INICIAL))

    def test_achado_em_comentario_com_segunda_linha_head_impede_a_dispensa(self):
        for linhas in ((OUTRO, INICIAL), (INICIAL, OUTRO)):
            with self.subTest(linhas):
                duas = "\n".join(f"Head: {sha}" for sha in linhas)
                comentario = str(parecer(achado(perigo=5))).replace(f"Head: {INICIAL}", duas)
                self.assertEqual(2, comentario.count("Head: "))
                self.assertIsNone(conserto.parecer_de([parecer(), comentario], INICIAL))


class Resultado(unittest.TestCase):
    def test_so_falha_por_assercao_antes_e_verde_depois_vale(self):
        estados = ("asserção", "erro", "passou")
        for antes in estados:
            for depois in estados:
                with (
                    self.subTest(antes=antes, depois=depois),
                    patch.object(conserto, "executar", side_effect=[(None, antes), (None, depois)]),
                ):
                    vale = conserto.falhava_e_passa(TESTE, INICIAL, PONTA)
                    self.assertIs((antes, depois) == ("asserção", "passou"), vale)


class Medida(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.raiz)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "teste")
        git("config", "user.email", "teste@example.com")
        Path("scripts").mkdir()
        self.inicial = self.commit("scripts/conta.py", "def dobrar(n): return n\n")
        self.commit("scripts/test_conta.py", CASO)
        self.ponta = self.commit("scripts/conta.py", "def dobrar(n): return n * 2\n")

    def commit(self, nome, texto):
        Path(nome).write_text(texto, encoding="utf-8")
        git("add", nome)
        git("commit", "-qm", "exemplo")
        return git("rev-parse", "HEAD").strip()

    def test_so_vale_o_teste_que_falhava_antes_e_passa_agora(self):
        self.assertTrue(conserto.falhava_e_passa(TESTE, self.inicial, self.ponta))
        self.assertFalse(conserto.falhava_e_passa(TESTE, self.ponta, self.ponta))
        self.assertFalse(conserto.falhava_e_passa(TESTE, self.inicial, self.inicial))
        self.assertFalse(conserto.falhava_e_passa(f"{TESTE}_sumido", self.inicial, self.ponta))
        ruim = self.commit("scripts/conta.py", "def dobrar(n): return n * 3\n")
        self.assertFalse(conserto.falhava_e_passa(TESTE, self.inicial, ruim))

    def test_medir_grava_so_os_testes_bons(self):
        resposta = self.raiz / "resposta.md"
        outro = f"- Achado 2: fechado | Commit: {self.ponta} | Teste: {TESTE}_sumido"
        resposta.write_text(f"{FECHO}\n{outro}\n", encoding="utf-8")
        ambiente = {"HEAD_SHA": self.inicial, "LEFT_SHA": self.ponta, "GITHUB_OUTPUT": "saida"}
        with patch.object(conserto, "ENTREGA", resposta):
            conserto.medir(ambiente)
        self.assertEqual(f'medidos=["{TESTE}"]\n', Path("saida").read_text(encoding="utf-8"))

    def test_commit_da_main_nao_conta_como_conserto(self):
        git("switch", "-qc", "principal", self.inicial)
        da_main = self.commit("scripts/outro.py", "x = 1\n")
        git("update-ref", "refs/remotes/origin/main", da_main)
        git("switch", "-q", "main")
        git("merge", "-q", "--no-edit", da_main)
        ditos = conserto.commits_do_conserto(self.inicial, git("rev-parse", "HEAD").strip())
        self.assertEqual(2, len(ditos))
        self.assertEqual(self.ponta, ditos[0])
