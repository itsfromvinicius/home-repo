import json
import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from scripts.fabrica import (
    conserto,
    passo,
    prova_do_revisor,
    prova_pedida,
    registro_do_revisor,
    retorno,
    rigor,
    ultima_revisao,
)
from scripts.fabrica.entrega import git
from scripts.fabrica.test_conserto import CASO, INICIAL, PONTA, TESTE, achado, parecer
from scripts.fabrica.test_passo import HEAD, SEM_PROVA, GitHub, registro
from scripts.freios.github_api import corpos_em_ordem
from scripts.freios.registro_da_pr import grave

GRAVE = "scripts/freios/graves.py"


def revisao_de_recusa(origem, head, motivo="o teste passa mesmo sem a mudança"):
    corpo = prova_pedida.recusa(origem, motivo, {})
    return {"body": corpo, "commit_id": head, "author_association": "OWNER", "submitted_at": "2027-01-02T00:00:00Z"}


def com_checks(*checks):
    cliente = Mock()
    cliente.pedir.return_value = {"check_runs": list(checks)}
    return cliente


def check(nome, conclusao="failure"):
    return {"name": nome, "status": "completed", "conclusion": conclusao}


def recusado(origem, head):
    return corpos_em_ordem([revisao_de_recusa(origem, head)])[0]


class Passo(unittest.TestCase):
    def setUp(self):
        self.api = GitHub()
        self.api.arquivos = [{"filename": GRAVE}]
        self.api.pr["body"] = SEM_PROVA
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))

    def rodar(self):
        self.gh.reset_mock()
        passo.automatico(self.api, 12, "agent-review.yml", HEAD)
        return [parte for chamada in self.gh.call_args_list for parte in chamada.args]

    def test_falta_de_prova_vai_ao_implementador_sem_chamar_o_chief(self):
        for revisoes in (["success"], ["success", "success"]):
            with self.subTest(revisoes=len(revisoes)):
                self.api.execucoes["agent-review.yml"] = revisoes
                chamadas = self.rodar()
                self.assertIn("agent:implement", chamadas)
                self.assertNotIn("agent:review", chamadas)
                self.assertNotIn("agent:blocked", chamadas)

    def test_tentativa_que_falhou_volta_ao_implementador_e_nao_a_review(self):
        self.api.revisoes = [revisao_de_recusa("a" * 40, HEAD)]
        chamadas = self.rodar()
        self.assertIn("agent:implement", chamadas)
        self.assertNotIn("agent:review", chamadas)

    def test_duas_tentativas_gastas_param_com_o_motivo(self):
        self.api.revisoes = [revisao_de_recusa("a" * 40, HEAD)]
        self.api.execucoes["agent-implement-pr.yml"] = ["success", "success"]
        chamadas = " ".join(self.rodar())
        self.assertIn("agent:blocked", chamadas)
        self.assertNotIn("--add-label agent:implement", chamadas)
        self.assertIn("a prova deste commit não saiu: o teste passa mesmo sem a mudança", chamadas)
        dados = {"registros": [recusado("a" * 40, HEAD)], "head": HEAD}
        motivo = prova_pedida.desistencia(dados, "teto de rodadas da PR atingido")
        self.assertIn("prove à mão no ramo", passo.paradas.acao_de(motivo))


class Protecao(unittest.TestCase):
    def test_mudar_a_regra_da_prova_pede_prova_e_o_sim_do_dono(self):
        regra = "scripts/fabrica/prova_pedida.py"
        self.assertTrue(grave([regra]))
        self.assertTrue(rigor.trava_da_fabrica(regra))
        self.assertFalse(grave(["scripts/fabrica/test_prova_pedida.py"]))


class Marca(unittest.TestCase):
    def test_so_a_marca_do_dono_neste_commit_vale(self):
        alvo = "5" * 40
        for outro in ("1" * 40, "9" * 40):
            with self.subTest(outro=outro):
                self.assertIsNone(prova_pedida.anterior([recusado(INICIAL, outro)], alvo))
        comentario = dict(revisao_de_recusa(INICIAL, alvo), author_association="MEMBER")
        self.assertIsNone(prova_pedida.anterior(corpos_em_ordem([comentario]), alvo))
        self.assertEqual(INICIAL, prova_pedida.anterior([recusado(INICIAL, alvo)], alvo).origem)

    def test_prova_herdada_da_juncao_vale_so_para_a_ponta(self):
        antigo, ponta = "5" * 40, "6" * 40
        corpo = f"## Prova real\n\nHead: {antigo}\n\nRodei o comando isolado e vi o resultado esperado na tela.\n"
        dados = {"head": ponta, "herdado": antigo, "arquivos": [GRAVE], "corpo": corpo}
        self.assertFalse(prova_pedida.falta_no_commit(dados, ponta, None))
        for outro in ("1" * 40, "9" * 40):
            self.assertTrue(prova_pedida.falta_no_commit(dados, outro, None))

    def test_saida_publica_guarda_so_o_fim(self):
        texto = "x" * prova_pedida.LETRAS + "`fim`"
        self.assertEqual("x" * (prova_pedida.LETRAS - 5) + "'fim'", prova_pedida.saida_publica(texto))

    def test_pedido_so_sai_para_o_commit_lido(self):
        head = "5" * 40
        for lido in ("1" * 40, "9" * 40):
            dados = {"head": lido, "registros": [recusado(INICIAL, lido)], "arquivos": [GRAVE]}
            with patch.object(prova_pedida, "ler_pr", return_value=dados):
                self.assertEqual("", prova_pedida.pedido_ao_implementador(com_checks(), "12", head))


class Conserto(unittest.TestCase):
    def setUp(self):
        raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.saida = raiz / "saida"
        resposta = raiz / "resposta.md"
        resposta.write_text(f"- Prova: Teste: {TESTE}\n", encoding="utf-8")
        self.enterContext(patch.object(conserto, "ENTREGA", resposta))
        self.enterContext(patch.object(conserto, "commits_do_conserto", return_value=[PONTA]))
        self.cliente = com_checks()
        self.enterContext(patch.object(conserto, "Cliente", return_value=self.cliente))
        self.enterContext(patch.object(conserto.reserva_pr, "main"))
        self.enterContext(patch.object(prova_pedida, "ler_prova", return_value=None))
        feito = CompletedProcess([], 0, stdout="Publicado; ok\n")
        self.run = self.enterContext(patch.object(conserto.subprocess, "run", return_value=feito))
        self.notas = []
        self.ambiente = {
            "PR_NUMBER": "12",
            "HEAD_SHA": INICIAL,
            "LEFT_SHA": PONTA,
            "GITHUB_RUN_ID": "88",
            "GITHUB_OUTPUT": str(self.saida),
        }

    def decidir(self, provas, *registros):
        dados = {"head": PONTA, "registros": list(registros), "arquivos": [GRAVE], "corpo": SEM_PROVA}
        self.ambiente["MEDIDOS"] = json.dumps({"fechos": [], "provas": provas})
        with patch.object(conserto, "ler_pr", return_value=dados):
            conserto.decidir(self.ambiente)

    def medida(self, antes, depois):
        return {TESTE: {"antes": antes, "depois": depois, "saida": "AssertionError: 6 != 3"}}

    def publicado(self):
        metodo, caminho, corpo = self.cliente.pedir.call_args.args
        self.assertEqual(
            ("POST", "pulls/12/reviews", PONTA, "COMMENT"), (metodo, caminho, corpo["commit_id"], corpo["event"])
        )
        return corpo["body"]

    def test_clean_sem_prova_libera_so_com_teste_medido_e_guarda_os_resultados(self):
        self.decidir(self.medida("asserção", "passou"), parecer())
        self.assertEqual(f"liberado={PONTA}\n", self.saida.read_text(encoding="utf-8"))
        nota = Path("/tmp/achados.md").read_text(encoding="utf-8")
        self.assertIn(f"python3 -m unittest {TESTE} | sem a mudança: asserção | com a mudança: passou", nota)

    def test_o_que_nao_prova_nao_libera_e_volta_com_a_saida(self):
        casos = (
            ({}, "não citou teste"),
            (self.medida("passou", "passou"), "passa mesmo sem a mudança"),
            (self.medida("asserção", "asserção"), "com ela"),
            (self.medida("erro", "passou"), "deu erro sem a mudança"),
        )
        for provas, motivo in casos:
            with self.subTest(motivo):
                self.decidir(provas, parecer())
                texto = self.publicado()
                self.assertTrue(texto.startswith(f"<!-- fabrica:pedido-de-prova origem={INICIAL} -->"))
                self.assertIn(motivo, texto)
                if provas:
                    self.assertIn("AssertionError: 6 != 3", texto)
        self.assertFalse(self.saida.exists())
        self.assertNotIn("registrar_na_pr", str(self.run.call_args_list))

    def test_segunda_tentativa_usa_o_parecer_do_commit_revisado(self):
        origem = "c" * 40
        self.decidir(self.medida("asserção", "passou"), parecer(head=origem), recusado(origem, INICIAL))
        self.assertEqual(f"liberado={PONTA}\n", self.saida.read_text(encoding="utf-8"))
        self.assertIn(f"Parecer de {origem};", Path("/tmp/achados.md").read_text(encoding="utf-8"))

    def test_pr_de_fluxo_sem_prova_pede_o_teste_quando_os_robos_alcancam(self):
        dados = {"head": INICIAL, "registros": [parecer()], "arquivos": [".github/workflows/x.yml"]}
        dados["corpo"] = SEM_PROVA
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
            self.assertTrue(prova_pedida.pedida(dados))
            self.assertEqual(INICIAL, prova_pedida.origem_do_conserto(com_checks(), "12", dados, INICIAL))

    @patch.dict(os.environ, {"FLUXOS_ABERTOS": ""})
    def test_conserto_de_pr_comum_de_fluxo_ou_reprovada_nao_exige_prova(self):
        limpo, reprovado = parecer(), parecer(achado())
        casos = ((["scripts/x.py"], limpo), ([GRAVE, ".github/workflows/x.yml"], limpo), ([GRAVE], reprovado))
        for arquivos, registro_lido in casos:
            with self.subTest(arquivos=arquivos, limpo=registro_lido is limpo):
                dados = {"head": INICIAL, "registros": [registro_lido], "arquivos": arquivos, "corpo": SEM_PROVA}
                self.assertIsNone(prova_pedida.origem_do_conserto(com_checks(), "12", dados, INICIAL))
                self.assertFalse(prova_pedida.pedida(dados))
        dados = {"head": INICIAL, "registros": [limpo], "arquivos": [GRAVE], "corpo": SEM_PROVA}
        self.assertEqual(INICIAL, prova_pedida.origem_do_conserto(com_checks(), "12", dados, INICIAL))
        self.assertTrue(prova_pedida.pedida(dados))

    def test_pedido_ao_implementador_leva_a_tentativa_anterior(self):
        dados = {"head": INICIAL, "registros": [recusado("c" * 40, INICIAL)], "arquivos": [GRAVE]}
        with patch.object(prova_pedida, "ler_pr", return_value=dados):
            texto = prova_pedida.pedido_ao_implementador(com_checks(), "12", INICIAL)
            self.assertEqual("", prova_pedida.pedido_ao_implementador(com_checks(), "12", PONTA))
        self.assertIn("## Proof request", texto)
        self.assertIn("`- Prova: Teste: <unittest id or screen test path>`", texto)
        self.assertIn("passa mesmo sem a mudança", texto)
        self.assertIs(retorno.prova_pedida, prova_pedida)


class SoTeste(unittest.TestCase):
    def setUp(self):
        self.cliente = com_checks()
        self.enterContext(patch.object(conserto, "Cliente", return_value=self.cliente))
        self.enterContext(patch.object(prova_pedida, "ler_prova", return_value=None))
        self.dados = {"head": INICIAL, "registros": [parecer()], "arquivos": [GRAVE], "corpo": SEM_PROVA}
        self.enterContext(patch.object(conserto, "ler_pr", return_value=self.dados))
        self.ambiente = {"PR_NUMBER": "12", "HEAD_SHA": INICIAL, "LEFT_SHA": PONTA}

    def recusar(self, *nomes):
        self.cliente.pedir.reset_mock()
        with patch.object(conserto, "mexidos_no_conserto", return_value=list(nomes)):
            return conserto.recusar_fora_do_teste(self.ambiente)

    def test_pedido_de_prova_recusa_qualquer_arquivo_que_nao_seja_de_teste(self):
        for nome in (GRAVE, "docs/x.md", "scripts/fabrica/apoio.py", "test_solto.py"):
            with self.subTest(nome):
                self.assertTrue(self.recusar("scripts/fabrica/test_x.py", nome))
                metodo, caminho, corpo = self.cliente.pedir.call_args.args
                self.assertEqual(("POST", "pulls/12/reviews", INICIAL), (metodo, caminho, corpo["commit_id"]))
                self.assertTrue(corpo["body"].startswith(f"<!-- fabrica:pedido-de-prova origem={INICIAL} -->"))
                self.assertIn(f"mexeu em {nome}: nada foi publicado", corpo["body"])

    def test_teste_e_conserto_comum_sao_publicados(self):
        self.assertFalse(self.recusar("scripts/fabrica/test_x.py"))
        self.dados["arquivos"] = ["scripts/x.py"]
        self.assertFalse(self.recusar("scripts/x.py"))
        self.dados.update(arquivos=[GRAVE], head=PONTA)
        self.assertFalse(self.recusar(GRAVE))

    def test_avisar_sai_com_o_codigo_que_o_fluxo_entende_como_recusa(self):
        with patch.object(conserto, "mexidos_no_conserto", return_value=[GRAVE]), self.assertRaises(SystemExit) as fim:
            conserto.avisar(self.ambiente)
        self.assertEqual(3, fim.exception.code)
        fluxo = Path(__file__).parents[2] / ".github/workflows/agent-implement-pr.yml"
        self.assertIn("conserto avisar || exit $(($?!=3))", fluxo.read_text(encoding="utf-8"))

    def test_check_vermelho_e_conserto_comum_e_nao_pedido_de_prova(self):
        vermelho = com_checks(check("Freios"))
        self.assertIsNone(prova_pedida.origem_do_conserto(vermelho, "12", self.dados, INICIAL))
        with patch.object(prova_pedida, "ler_pr", return_value=self.dados):
            self.assertEqual("", prova_pedida.pedido_ao_implementador(vermelho, "12", INICIAL))
        registro_da_pr = com_checks(check("Registro da PR"), check("Freios", "success"))
        self.assertEqual(INICIAL, prova_pedida.origem_do_conserto(registro_da_pr, "12", self.dados, INICIAL))

    def test_tentativa_seguinte_continua_so_de_teste_mesmo_com_check_vermelho(self):
        self.dados["registros"] = [recusado("c" * 40, INICIAL)]
        vermelho = com_checks(check("Freios"))
        self.assertEqual("c" * 40, prova_pedida.origem_do_conserto(vermelho, "12", self.dados, INICIAL))
        with patch.object(prova_pedida, "ler_pr", return_value=self.dados):
            self.assertIn("### Previous attempt", prova_pedida.pedido_ao_implementador(vermelho, "12", INICIAL))


class Medida(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        anterior = os.getcwd()
        os.chdir(pasta)
        self.addCleanup(os.chdir, anterior)
        git("init", "-q", "-b", "main")
        git("config", "user.email", "a@example.com")
        git("config", "user.name", "a")
        Path("scripts").mkdir()
        inicial = self.commit("scripts/conta.py", "def dobrar(n): return n\n")
        git("update-ref", "refs/remotes/origin/main", inicial)
        git("switch", "-qc", "pr")
        self.commit("scripts/conta.py", "def dobrar(n): return n * 2\n")
        self.ponta = self.commit("scripts/test_conta.py", CASO)

    def commit(self, nome, texto):
        Path(nome).write_text(texto, encoding="utf-8")
        git("add", nome)
        git("commit", "-qm", "exemplo")
        return git("rev-parse", "HEAD").strip()

    def test_compara_com_a_base_comum_e_traz_a_saida(self):
        provas = conserto.medir_provas(f"- Prova: Teste: {TESTE}\r\n", self.ponta)
        self.assertEqual(("asserção", "passou"), (provas[TESTE]["antes"], provas[TESTE]["depois"]))
        self.assertIn("AssertionError: 6 != 3", provas[TESTE]["saida"])
        self.assertIsNone(prova_pedida.reprovada(provas))
        self.assertEqual({}, conserto.medir_provas("sem linha de prova", self.ponta))

    def test_revisao_mede_o_teste_citado_no_parecer(self):
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        veredito = pasta / "veredito.md"
        veredito.write_text(f"## Spec: PASS\n\n- Prova: Teste: {TESTE}\n", encoding="utf-8")
        self.enterContext(patch.object(prova_do_revisor, "VEREDITO", veredito))
        self.enterContext(patch.object(ultima_revisao, "ARQUIVO", pasta / ultima_revisao.NOME))
        prova_do_revisor.anotar(self.ponta)
        medidas = ultima_revisao.provas_medidas(pasta, self.ponta)
        self.assertEqual(("asserção", "passou"), (medidas[TESTE]["antes"], medidas[TESTE]["depois"]))
        self.assertEqual({}, ultima_revisao.provas_medidas(pasta, "0" * 40))
        veredito.unlink()
        prova_do_revisor.anotar(self.ponta)
        self.assertEqual({}, ultima_revisao.provas_medidas(pasta, self.ponta))


class MarcaDaRevisao(unittest.TestCase):
    def marca(self, provas, arquivos=(GRAVE,), corpo=SEM_PROVA, **parecer_extra):
        saida = Path(self.enterContext(tempfile.TemporaryDirectory())) / "saida"
        dados = {"head": PONTA, "arquivos": list(arquivos), "corpo": corpo}
        lido = {"proofs": [{"command": "x", "result": "OK"}], **parecer_extra}
        with patch.object(registro_do_revisor, "ler_pr", return_value=dados):
            with patch.object(registro_do_revisor, "Cliente"):
                ambiente = {"GITHUB_OUTPUT": str(saida), "PR_NUMBER": "12"}
                registro_do_revisor.anotar_prova(ambiente, lido, True, provas)
        return saida.read_text(encoding="utf-8") if saida.exists() else ""

    def medida(self, antes, depois):
        return {TESTE: {"antes": antes, "depois": depois, "saida": ""}}

    def test_mudanca_perigosa_sem_prova_so_ganha_a_marca_com_teste_medido(self):
        self.assertEqual("prova=completa\n", self.marca(self.medida("asserção", "passou")))
        for provas in ({}, self.medida("passou", "passou"), self.medida("erro", "passou")):
            with self.subTest(provas=provas):
                self.assertEqual("", self.marca(provas))

    def test_o_que_nao_precisa_de_teste_mantem_a_marca(self):
        prova = f"## Prova real\n\nHead: {PONTA}\n\nRodei o comando isolado e vi o resultado esperado na tela.\n"
        self.assertEqual("prova=completa\n", self.marca({}, arquivos=["scripts/x.py"]))
        com_fluxo = [GRAVE, ".github/workflows/x.yml"]
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": ""}):
            self.assertEqual("prova=completa\n", self.marca({}, arquivos=com_fluxo))
        with patch.dict(os.environ, {"FLUXOS_ABERTOS": "sim"}):
            self.assertEqual("", self.marca({}, arquivos=com_fluxo))
        self.assertEqual("prova=completa\n", self.marca({}, corpo=prova))
        self.assertEqual("prova=depois\n", self.marca({}, proofAfterMerge=["olhar o run"]))


if __name__ == "__main__":
    unittest.main()
