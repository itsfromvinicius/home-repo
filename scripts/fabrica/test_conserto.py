import json
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from scripts.fabrica import conserto, paradas, registro_do_revisor, travas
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
    def falta(self, texto, resposta=FECHO, commits=(PONTA,), medidos=()):
        return conserto.falta(texto, conserto.ler_resposta(resposta), commits, medidos)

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


class Decisao(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.raiz / "resposta.md").write_text(FECHO, encoding="utf-8")
        self.enterContext(patch.object(conserto, "ENTREGA", self.raiz / "resposta.md"))
        self.enterContext(patch.object(conserto, "commits_do_conserto", return_value=[PONTA]))
        self.mexidos = self.enterContext(patch.object(conserto, "mexidos_no_conserto", return_value=["scripts/x.py"]))
        self.arquivos = ["scripts/x.py"]
        self.cliente = Mock()
        self.enterContext(patch.object(conserto, "Cliente", return_value=self.cliente))
        self.vigia = self.enterContext(patch.object(conserto.reserva_pr, "main"))
        feito = CompletedProcess([], 1, stdout="Publicado; o GitHub roda o check\n")
        self.run = self.enterContext(patch.object(conserto.subprocess, "run", return_value=feito))
        self.ambiente = {
            "PR_NUMBER": "12",
            "HEAD_SHA": INICIAL,
            "LEFT_SHA": PONTA,
            "GITHUB_RUN_ID": "88",
            "GITHUB_OUTPUT": str(self.raiz / "saida"),
            "MEDIDOS": "[]",
        }

    def test_achado_de_seguranca_leve_fecha_como_os_outros(self):
        for conta in ("Repetição: 5 | Perigo: 3 | Nota: 15", "Repetição: 1 | Perigo: 2 | Nota: 2"):
            with self.subTest(conta):
                reservado = f"- Achado 1: segurança | {conta}"
                self.assertIn("liberado=", self.decidir(parecer(reservado)))
                (self.raiz / "saida").unlink()
        self.cliente.pedir.assert_not_called()

    def test_achado_de_seguranca_sem_fecho_para_no_chefe(self):
        for conta in ("Repetição: 5 | Perigo: 3 | Nota: 15", "Repetição: 1 | Perigo: 2 | Nota: 2"):
            with self.subTest(conta):
                self.cliente.reset_mock()
                self.assertEqual("", self.decidir(parecer(achado(), f"- Achado 2: segurança | {conta}")))
                self.assertTrue(self.comentario().startswith(travas.SEGURANCA_ABERTA.format(PONTA)))
                self.assertNotIn("Achado 2", self.comentario())

    def test_fecho_de_outro_achado_nao_cobre_a_seguranca(self):
        aberto = "- Achado 1: segurança | Repetição: 1 | Perigo: 2 | Nota: 2"
        resposta = conserto.ler_resposta(FECHO.replace("Achado 1", "Achado 2"))
        self.assertTrue(conserto.seguranca_sem_fecho(parecer(aberto, achado(2)), resposta, (PONTA,), ()))

    def test_falha_com_achado_de_seguranca_nao_publica_detalhe(self):
        reservado = parecer("- Achado 1: segurança | Repetição: 1 | Perigo: 2 | Nota: 2")
        for registro_lido, aviso in ((reservado, paradas.FALHA_RESERVADA), (parecer(achado()), paradas.FALHA)):
            self.assertIs(aviso, paradas.falha_da_execucao({"head": INICIAL, "registros": [registro_lido]}))

    def test_seguranca_perigo_5_pede_a_segunda_revisao(self):
        self.assertEqual("", self.decidir(parecer("- Achado 1: segurança | Repetição: 1 | Perigo: 5 | Nota: 5")))
        self.assertIn("Perigo 5", self.comentario())
        self.assertNotIn("seguranca-sem-conserto", self.comentario())

    def dados(self, head, registros):
        return {"head": head, "registros": registros, "arquivos": self.arquivos}

    def decidir(self, *registros, head=PONTA):
        with patch.object(conserto, "ler_pr", return_value=self.dados(head, registros)):
            conserto.decidir(self.ambiente)
        saida = self.raiz / "saida"
        return saida.read_text(encoding="utf-8") if saida.exists() else ""

    def comentario(self):
        return self.cliente.pedir.call_args.args[2]["body"]

    def test_conserto_completo_registra_e_libera_esta_ponta(self):
        self.assertEqual(f"liberado={PONTA}\n", self.decidir(parecer(achado())))
        comando = self.run.call_args.args[0]
        pares = dict(zip(comando, comando[1:]))
        self.assertEqual(PONTA, pares["--head"])
        self.assertEqual("12", pares["--pr"])
        self.assertEqual("conserto conferido (execução 88)", pares["--revisor"])
        self.assertEqual("não", pares["--exige-pessoa"])
        self.assertIn("--publicar", comando)
        self.vigia.assert_called_once_with(dict(self.ambiente, PONTA=PONTA), ["vigiar"])
        self.cliente.pedir.assert_not_called()

    def test_prova_que_so_cabe_depois_continua_pedindo_o_dono(self):
        self.decidir(parecer(achado(), extra="\n- Só depois do merge: ver a primeira execução\n"))
        comando = self.run.call_args.args[0]
        self.assertEqual("sim", comando[comando.index("--exige-pessoa") + 1])

    def test_push_de_outra_pessoa_nao_herda_a_liberacao(self):
        for outro in (OUTRO, "0" * 40):
            self.assertEqual("", self.decidir(parecer(achado()), head=outro))
        self.run.assert_not_called()
        self.cliente.pedir.assert_not_called()

    def test_quando_nao_libera_a_pr_diz_por_que(self):
        for registros, motivo in (
            ([parecer(achado(perigo=5))], "Perigo 5"),
            ([parecer(achado(perigo=4))], "Perigo 4"),
            ([], "não há parecer único"),
        ):
            with self.subTest(motivo):
                self.assertEqual("", self.decidir(*registros))
                self.assertIn(motivo, self.comentario())
        self.run.assert_not_called()

    def test_pr_que_muda_os_freios_volta_sempre_ao_revisor(self):
        self.arquivos = ["docs/x.md", "scripts/Freios/x.py"]
        self.assertEqual("", self.decidir(parecer(achado())))
        self.assertIn("freios do próprio ramo", self.comentario())

    def test_conserto_na_config_dos_agentes_volta_ao_revisor(self):
        for nome in (".pi/x", ".mcp.json", ".sandcastle/x"):
            with self.subTest(nome):
                self.mexidos.return_value = ["scripts/x.py", nome]
                self.assertEqual("", self.decidir(parecer(achado())))
                self.assertIn("configuração dos agentes", self.comentario())
        self.mexidos.assert_called_with(INICIAL, PONTA)

    def test_conserto_em_trava_comum_nao_volta_ao_revisor(self):
        self.mexidos.return_value = self.arquivos = [".githooks/x", "scripts/fabrica/passo.py", "AGENTS.md"]
        self.assertIn("liberado=", self.decidir(parecer(achado())))

    def avisar(self, *nomes, resposta=FECHO):
        self.cliente.reset_mock()
        conserto.ENTREGA.write_text(resposta, encoding="utf-8")
        self.mexidos.return_value = list(nomes)
        conserto.avisar(self.ambiente)
        return self.comentario() if self.cliente.pedir.called else ""

    def test_conserto_em_trava_ou_instrucao_avisa_que_pede_o_sim(self):
        for nome, instrucao in (("scripts/freios/x.py", "nao"), (".claude/x", "nao"), ("docs/AGENTS.md", "sim")):
            with self.subTest(nome):
                texto = self.avisar("scripts/x.py", nome, resposta=f"{FECHO}\n- Trava: aperta: recusa `x` <b>\n")
                marca = travas.MARCA.match(texto)
                self.assertEqual((instrucao, "aperta: recusa x b"), marca.groups())
        self.cliente.pedir.assert_called_once()
        self.assertEqual(("POST", "issues/12/comments"), self.cliente.pedir.call_args.args[:2])
        self.assertEqual("", self.avisar("scripts/x.py", ".pi/x", ".mcp.json"))

    def test_aviso_usa_a_ultima_frase_sobre_a_trava(self):
        texto = self.avisar("AGENTS.md", resposta="- Trava: aperta: velha\n- Trava: afrouxa: nova\n")
        self.assertEqual("afrouxa: nova", travas.MARCA.match(texto)[2])

    def test_aviso_sem_frase_manda_ler_o_diff_e_frase_longa_e_cortada(self):
        self.assertIn("O que muda: o robô não disse", self.avisar("AGENTS.md"))
        longa = travas.MARCA.match(self.avisar("AGENTS.md", resposta="- Trava: afrouxa: " + "a" * 400))
        self.assertEqual(200, len(longa[2]))
        conserto.ENTREGA.unlink()
        self.mexidos.return_value = ["AGENTS.md"]
        conserto.avisar(self.ambiente)
        self.assertIn("o robô não disse", self.comentario())

    def publicar(self, aviso):
        fluxo = (Path(__file__).parents[2] / ".github/workflows/agent-implement-pr.yml").read_text(encoding="utf-8")
        passo = fluxo[fluxo.index("name: Push the fixes") :]
        passo = textwrap.dedent(passo[passo.index("run: |\n") + 7 : passo.index("\n\n      - name:")])
        falsos = 'python3() { echo "$*"; [ "$3" != avisar ] || return "$AVISO"; }\ngit() { echo "git $*"; }\n'
        ambiente = dict(os.environ, AVISO=aviso, HEAD_SHA=INICIAL, LEFT_SHA=PONTA, GH_TOKEN="x", GH_REPO="o/r")
        ambiente |= {"BRANCH": "b", "GITHUB_ENV": "/dev/null", "GITHUB_OUTPUT": "/dev/null"}
        feito = subprocess.Popen(["bash", "-ec", falsos + passo], env=ambiente, stdout=subprocess.PIPE, text=True)
        return feito.communicate()[0], feito.returncode

    def test_aviso_que_falha_impede_o_push(self):
        (certo, saiu), (falho, caiu) = self.publicar("0"), self.publicar("1")
        self.assertEqual((0, 1), (saiu, caiu))
        self.assertLess(certo.index("conserto avisar"), certo.index("push https"))
        self.assertIn("conserto avisar", falho)
        self.assertNotIn("push https", falho)

    def test_teste_medido_fecha_perigo_4(self):
        self.ambiente["MEDIDOS"] = json.dumps([TESTE])
        self.assertIn("liberado=", self.decidir(parecer(achado(perigo=4))))

    def test_sem_confirmacao_do_registro_nada_e_liberado(self):
        self.run.return_value = CompletedProcess([], 1, stdout="Nada foi publicado")
        with self.assertRaises(registro_do_revisor.Recusa):
            self.decidir(parecer(achado()))
        self.assertFalse((self.raiz / "saida").exists())
