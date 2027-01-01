import io
import json
import tempfile
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest import TestCase, main, mock

from scripts.fabrica import estado, fila, investigacao, laudo, motivo, tentativas
from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_destravar import AGORA, HEAD
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.fabrica.test_laudo import COMUM, RETOMAR, Api, Diagnostico

OUTRA = "Não deu.\nSem commit: outra-pr #12\n"
PASTA = "Sem commit: pasta-so-leitura\n"
DECIDIR = "Sem commit: falta-decisao\nÁrea: dinheiro\nPergunta: Pode gastar?\nRecomendo: Não gastar.\n"
ESPERAR = {c: v for c, v in RETOMAR.items() if c != "depende"} | {"destino": "esperar", "pr": "12"}
DEPENDE = RETOMAR | {"depende": "sim"}


def impresso(texto):
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "relato.txt"
        arquivo.write_text(texto, encoding="utf-8")
        with redirect_stdout(io.StringIO()) as saida:
            motivo.main("imprimir", str(arquivo))
    return saida.getvalue()


def no_log(texto):
    return [*impresso(texto).splitlines(), "##[error]The agent finished without committing anything."]


class Campo(TestCase):
    def test_le_o_motivo_do_campo_fixo_e_volta_do_log(self):
        self.assertEqual({"motivo": "outra-pr", "pr": 12}, motivo.ler(no_log(OUTRA)))
        self.assertEqual({"motivo": "pasta-so-leitura"}, motivo.ler(no_log(PASTA)))
        self.assertEqual("Pode gastar?", motivo.ler(no_log(DECIDIR))["pergunta"])

    def test_sem_campo_ou_campo_torto_nao_vale(self):
        for texto in (
            "",
            "Parei porque a outra-pr #12 tem o código.",
            "Sem commit: outra-pr",
            "Sem commit: preguica",
            OUTRA + PASTA,
            "Sem commit: falta-decisao\nPergunta: Pode?\n",
            DECIDIR.replace("dinheiro", "técnica"),
            DECIDIR.replace("Pode gastar?", "Um? Dois?"),
            DECIDIR.replace("Não gastar.", "veja https://exemplo.test"),
        ):
            with self.subTest(texto):
                self.assertEqual("", impresso(texto))
        self.assertIsNone(motivo.ler(['fabrica:motivo {"motivo": "outra-pr", "pr": "x"}']))
        self.assertIsNone(motivo.ler(["fabrica:motivo quebrado"]))

    def test_limites_de_cada_campo(self):
        base = {"motivo": "falta-decisao", "area": "produto", "pergunta": "Muda?", "recomendacao": "Não."}
        self.assertTrue(motivo.valido(base))
        for dito, vale in (
            ({"motivo": "outra-pr", "pr": 1}, True),
            ({"motivo": "outra-pr", "pr": 0}, False),
            ({"motivo": "outra-pr", "pr": True}, False),
            ({"motivo": "outra-pr", "pr": 1, "x": 1}, False),
            ({"motivo": "outra-pr"}, False),
            ({"motivo": "pasta-so-leitura", "pr": 1}, False),
            ({"motivo": "abc", "area": "produto", "pergunta": "Muda?", "recomendacao": "Não."}, False),
            ({c: v for c, v in base.items() if c != "area"}, False),
            (base | {"pergunta": "Muda."}, False),
            (base | {"recomendacao": ""}, False),
            (base | {"recomendacao": "ghp_" + "x" * 40}, False),
        ):
            with self.subTest(dito):
                self.assertEqual(vale, motivo.valido(dito))

    def test_so_o_comando_imprimir_le_um_arquivo_comum_e_pequeno(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo, atalho = Path(pasta) / "a.txt", Path(pasta) / "atalho"
            arquivo.write_text(PASTA, encoding="utf-8")
            atalho.symlink_to(arquivo)
            grande = Path(pasta) / "grande"
            grande.write_text(PASTA + "x" * motivo.LIMITE, encoding="utf-8")
            with redirect_stdout(io.StringIO()) as saida:
                for comando, alvo in (("ler", arquivo), ("imprimir", atalho), ("imprimir", grande)):
                    motivo.main(comando, str(alvo))
                motivo.main("imprimir", str(Path(pasta) / "falta"))
            self.assertEqual("", saida.getvalue())

    def test_vale_a_ultima_linha_impressa(self):
        linhas = [*no_log(OUTRA), *no_log(PASTA)]
        self.assertEqual("pasta-so-leitura", motivo.ler(linhas)["motivo"])

    def test_o_motivo_entra_na_chave_da_parada(self):
        for texto, chave in (
            (OUTRA, "sem-commit-outra-pr-12"),
            (PASTA, "sem-commit-pasta-so-leitura"),
            ("", "sem-commit"),
        ):
            lida = d.Execucao("issues", "main", "failure", frozenset(), "\n".join(no_log(texto)))
            self.assertEqual((d.SEM_COMMIT, chave), d.diagnosticar(lida)[:2])


class ComOutra(Api):
    outra = None
    atras = 0
    conserto = {"state": "open"}

    def __init__(self, *a):
        super().__init__(*a)
        self.abertas = []

    def pedir(self, metodo, rota, corpo=None):
        if (metodo, rota) == ("GET", "issues/12") and self.outra:
            return {"number": 12, "state": self.outra["state"], "pull_request": {}}
        if (metodo, rota) == ("GET", "issues/90"):
            return self.conserto
        if (metodo, rota) == ("GET", "pulls/12"):
            return self.outra
        if metodo == "GET" and rota.startswith("compare/"):
            return {"ahead_by": self.atras}
        if (metodo, rota) == ("POST", "issues"):
            self.abertas.append(corpo)
            return {"number": 90}
        if metodo == "PUT":
            self.escritas.append((metodo, rota, corpo))
            return {}
        return super().pedir(metodo, rota, corpo)


def pr(state="open", merged=False, base="main"):
    return {"state": state, "merged": merged, "base": {"ref": base, "repo": {"default_branch": "main"}}}


class Caso(Diagnostico):
    def contexto(self):
        return super().contexto()._replace(agora=self.agora)

    def parar_com(self, texto, da_pr=False, outra=None):
        self.api = ComOutra(da_pr, "agent-implement-pr.yml")
        self.api.outra = outra
        log = "\n".join(no_log(texto))
        self.lida = d.Execucao("issues", "main", "failure", frozenset(), log)
        self.achado = d.Diagnostico(d.SEM_COMMIT, motivo.chave(log.splitlines()), "sem commit")
        self.falhar()

    def outra_pr(self, **campos):
        self.api.outra = pr(**campos)

    def textos(self):
        return "\n".join(c["body"] for c in self.api.comentarios)


class OutraPr(Caso):
    def test_sai_da_vez_guarda_o_numero_e_volta_quando_ela_entra(self):
        for da_pr, destino in ((False, fila.ESPERA), (True, "agent:implement")):
            with self.subTest(da_pr=da_pr):
                self.parar_com(OUTRA, da_pr, pr())
                self.assertIsNone(self.escolher())
                self.assertIn("<!-- fabrica:espera #12 -->", self.api.comentarios[-1]["body"])
                self.assertFalse(fila.aguarda_diagnostico([], []))
                self.assertTrue(fila.aguarda_diagnostico(self.api.comentarios, []))
                self.agora = AGORA + timedelta(days=3)
                antes = len(self.api.escritas)
                self.varrer()
                self.assertIsNone(self.escolher())
                self.assertEqual(antes, len(self.api.escritas))
                self.assertEqual([estado.ATIVA], self.api.marcas)
                self.outra_pr(state="closed", merged=True)
                self.assertIsNone(self.escolher())
                self.assertEqual([destino], self.api.marcas)
                self.assertIn("#12 entrou", laudo.instrucao(7, HEAD if da_pr else "", self.api.comentarios))

    def test_pr_atrasada_atualiza_o_ramo_antes_de_retomar(self):
        self.parar_com(OUTRA, True, pr(state="closed", merged=True))
        self.api.atras = 2
        self.assertIsNone(self.escolher())
        self.assertIsNone(self.escolher())
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertIn(("PUT", "pulls/7/update-branch", {"expected_head_sha": HEAD}), self.api.escritas)

    def test_fechada_sem_entrar_vai_ao_diagnostico(self):
        self.parar_com(OUTRA, outra=pr())
        self.assertIsNone(self.escolher())
        self.outra_pr(state="closed")
        self.assertEqual((7, "55:1"), self.escolher())
        self.assertIn("fechou sem entrar", self.textos())

    def test_motivo_que_nao_se_confirma_vai_ao_modelo(self):
        for outra in (pr(state="closed"), pr(base="outra")):
            with self.subTest(outra):
                self.parar_com(OUTRA, outra=outra)
                self.assertEqual((7, "55:1"), self.escolher())

    def test_espera_nao_gasta_a_retomada_e_repetir_a_mesma_pr_investiga(self):
        self.parar_com(OUTRA, outra=pr(state="closed", merged=True))
        self.escolher()
        self.escolher()
        self.assertEqual([fila.ESPERA], self.api.marcas)
        nova = tentativas.Tentativa(7, "", self.achado, "56:1")
        historico = self.recibos()
        self.assertTrue(tentativas.com_limite(nova, historico).achado.travada)
        geral = d.Diagnostico(d.SEM_COMMIT, "sem-commit", "x")
        self.assertFalse(tentativas.com_limite(nova._replace(achado=geral), historico).achado.travada)

    def test_sem_vaga_no_dia_ainda_registra_a_espera(self):
        self.parar_com(OUTRA, outra=pr())
        self.usadas = 20
        self.assertIsNone(self.escolher())
        self.assertIn("fabrica:espera #12", self.textos())


class Conhecidos(Caso):
    def test_pasta_so_de_leitura_e_defeito_da_fabrica_e_a_issue_nao_espera(self):
        self.parar_com(PASTA)
        self.assertIsNone(self.escolher())
        (conserto,) = self.api.abertas
        self.assertEqual(["fabrica:conserto", "agent:implement"], conserto["labels"])
        self.assertIn("causa=pasta-so-leitura", conserto["body"])
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertIn("Edit", laudo.instrucao(7, "", self.api.comentarios))
        self.assertIn("Para não repetir", self.textos())

    def test_causa_que_ja_tem_conserto_nao_abre_outro(self):
        self.parar_com(PASTA)
        with mock.patch.object(investigacao, "iguais", lambda *a: iter([33])):
            self.escolher()
        self.assertEqual([], self.api.abertas)
        self.assertIn("#33", self.textos())

    def test_falta_de_decisao_vai_ao_dono_sem_modelo(self):
        for da_pr in (False, True):
            with self.subTest(da_pr=da_pr):
                self.parar_com(DECIDIR, da_pr)
                self.assertIsNone(self.escolher())
                self.assertEqual([estado.PESSOA], self.api.marcas)
                self.assertIn("(dinheiro) Pode gastar? Recomendo: Não gastar.", self.textos())
                self.assertIn("Para não repetir", self.textos())


class Laudo(Caso):
    def test_o_diagnostico_sem_commit_recebe_as_causas_que_ja_tem_conserto(self):
        self.parar_com("")
        with mock.patch.object(investigacao, "consertos", lambda *a, **k: [(33, "", "falta-arquivo", "Dizer")]):
            self.escolher()
        lidos = (self.pasta / "dossie/consertos.md").read_text(encoding="utf-8")
        self.assertIn("- #33 `falta-arquivo`: Dizer", lidos)

    def test_causa_nova_abre_conserto_e_a_issue_segue(self):
        self.parar_com("")
        self.escolher()
        self.aplicar(dict(RETOMAR))
        (conserto,) = self.api.abertas
        self.assertIn(COMUM["prevencao"], conserto["body"])
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertIn("#90", self.textos())

    def test_quando_depende_da_prevencao_espera_o_conserto(self):
        self.parar_com("")
        self.escolher()
        self.aplicar(RETOMAR | {"depende": "sim"})
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertIn("fabrica:espera #90", self.textos())

    def esperar_a_12(self, da_pr=False):
        self.parar_com("", da_pr, pr())
        if not da_pr:
            self.escolher()
        arquivo = self.pasta / "laudo.json"
        arquivo.write_text(json.dumps(ESPERAR), encoding="utf-8")
        self.aplicar(laudo.ler_laudo(arquivo))

    def test_o_diagnostico_que_acha_a_outra_pr_espera_por_ela(self):
        for da_pr, destino in ((False, fila.ESPERA), (True, "agent:implement")):
            with self.subTest(da_pr=da_pr):
                self.esperar_a_12(da_pr)
                self.assertEqual([estado.ATIVA], self.api.marcas)
                self.assertIn("fabrica:espera #12", self.textos())
                self.outra_pr(state="closed", merged=True)
                self.assertIsNone(self.escolher())
                self.assertEqual([destino], self.api.marcas)

    def test_espera_do_diagnostico_que_fecha_sem_entrar_pede_outro_diagnostico(self):
        self.esperar_a_12()
        self.outra_pr(state="closed")
        self.assertEqual((7, "55:1"), self.escolher())
        self.assertIsNone(self.escolher())

    def test_espera_que_nao_se_confirma_vai_ao_chief(self):
        fechado = {"state": "closed", "state_reason": "not_planned"}
        for dito, outra in ((ESPERAR, pr(state="closed")), (ESPERAR, pr(base="x")), (DEPENDE, None)):
            with self.subTest(dito=dito, outra=outra):
                self.parar_com("", outra=outra)
                self.api.conserto = fechado
                self.escolher()
                self.aplicar(dict(dito))
                self.assertEqual([estado.BLOQUEIO], self.api.marcas)
                self.assertNotIn("fabrica:espera", self.textos())

    def test_numero_da_pr_a_esperar(self):
        arquivo = self.pasta / "laudo.json"
        for numero, vale in (("12", True), ("0", False), ("#12", False), ("12345678", False)):
            with self.subTest(numero):
                arquivo.write_text(json.dumps(ESPERAR | {"pr": numero}), encoding="utf-8")
                self.assertEqual(vale, bool(laudo.ler_laudo(arquivo)))

    def test_o_conserto_que_falha_nao_abre_outro(self):
        self.parar_com("")
        self.escolher()
        with mock.patch.object(investigacao, "e_conserto", lambda *a: True):
            self.aplicar(dict(RETOMAR))
        self.assertEqual([], self.api.abertas)

    def test_laudo_sem_prevencao_e_recusado(self):
        arquivo = self.pasta / "laudo.json"
        for dito, vale in (
            (RETOMAR, True),
            ({c: v for c, v in RETOMAR.items() if c != "prevencao"}, False),
            (RETOMAR | {"destinos": ["dono"]}, False),
            (RETOMAR | {"depende": "talvez"}, False),
        ):
            with self.subTest(dito):
                arquivo.write_text(json.dumps(dito), encoding="utf-8")
                self.assertEqual(vale, bool(laudo.ler_laudo(arquivo)))


class Fluxos(TestCase):
    def test_implement_e_implement_pr_publicam_o_motivo_no_passo_que_falha(self):
        for fluxo, job, passo, arquivo in (
            ("implement", "implement", "Check the agent committed", "relato.txt"),
            ("implement-pr", "publish", "Stop when nothing was fixed", "pr-reply.md"),
        ):
            with self.subTest(fluxo):
                texto = jobs(fluxo)[1][job].split(f"- name: {passo}\n")[1].split("      - name:")[0]
                self.assertRegex(texto, rf"scripts\.fabrica\.motivo imprimir \S*{arquivo}")


if __name__ == "__main__":
    main()
