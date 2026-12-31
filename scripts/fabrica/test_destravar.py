import io
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from http.client import IncompleteRead
from unittest import mock

from scripts.fabrica import (
    decisao,
    destravar,
    entrada,
    estado,
    fila,
    historico_paradas,
    paradas,
    recibo,
    tentativas,
    travas,
)
from scripts.fabrica import diagnostico as d
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/repo"
HEAD, NOVO = "a" * 40, "b" * 40
AGORA = datetime(2026, 12, 31, 5, tzinfo=UTC)
FIM = AGORA - timedelta(minutes=10)
REDE = d.Diagnostico(d.PASSAGEIRA, "rede", "fatal: RPC failed")
COTA = d.Diagnostico(d.PASSAGEIRA, "cota", "You've hit your weekly limit · resets 6am (UTC)")
ATRASADO = d.Diagnostico(d.RAMO_ATRASADO, "workflow-velho", "KeyError: 'X'")


class GitHub:
    repositorio = REPO

    def __init__(self, da_pr=True, fluxo="agent-review.yml"):
        self.marcas = [estado.BLOQUEIO]
        self.estado, self.da_pr = "open", da_pr
        self.head, self.rascunho = HEAD, False
        self.pais = []
        self.eventos = [self.bloqueio(FIM)]
        self.comentarios, self.escritas = [], []
        self.recusar, self.ao_ler_pr = "", None
        self.fluxo = fluxo if da_pr else "agent-implement.yml"
        self.execucao = dict(id=55, run_attempt=1, conclusion="failure", head_sha=HEAD, updated_at=FIM.isoformat())
        self.execucao |= dict(path=f".github/workflows/{self.fluxo}", display_title="Implementar issue #7")
        self.outras = []

    @staticmethod
    def bloqueio(quando, nome=estado.BLOQUEIO, numero=100):
        return dict(id=numero, event="labeled", label={"name": nome}, created_at=quando.isoformat())

    def todas(self, rota):
        return {"issues/7/events": self.eventos, "issues/7/comments": self.comentarios}[rota][:]

    def pedir(self, metodo, rota, corpo=None):
        if metodo != "GET":
            return self.escrever(metodo, rota, corpo)
        if rota.startswith("issues?"):
            return [{"number": 7}] if estado.BLOQUEIO in self.marcas else []
        if rota == "issues/7":
            item = dict(number=7, state=self.estado, labels=[{"name": m} for m in self.marcas])
            return item | ({"pull_request": {}} if self.da_pr else {})
        if rota == "pulls/7":
            origem = dict(sha=self.head, ref="r", repo=dict(full_name=REPO))
            base = dict(ref="main", repo=dict(default_branch="main"))
            return dict(number=7, state="open", draft=self.rascunho, head=origem, base=base)
        if rota.startswith("actions/workflows/"):
            return {"workflow_runs": [*self.outras, self.execucao] if self.fluxo in rota else []}
        if rota.endswith("/jobs?per_page=100"):
            limites = dict(started_at=(FIM - timedelta(seconds=5)).isoformat())
            limites["completed_at"] = (FIM + timedelta(seconds=5)).isoformat()
            return {"jobs": [dict(name="apply", started_at=None), dict(name="finish", **limites)]}
        if rota == "actions/runs/55":
            return self.execucao
        return {f"commits/{self.head}": {"parents": [{"sha": sha} for sha in self.pais]}}[rota]

    def escrever(self, metodo, rota, corpo):
        if self.recusar and self.recusar in rota:
            raise ErroDoGitHub("o GitHub respondeu 422")
        self.escritas.append((metodo, rota, corpo))
        if rota.endswith("/comments"):
            self.comentarios.append(dict(corpo, user={"login": recibo.BOT}))
        elif metodo == "POST" and rota.endswith("/7/labels"):
            self.marcas += corpo["labels"]
        elif metodo == "DELETE":
            self.marcas.remove(rota.split("/")[-1])


class Base(unittest.TestCase):
    achado = REDE

    def setUp(self):
        self.api = GitHub()
        self.agora, self.modo, self.fila = AGORA, "ligada", "ligada"
        self.dados = dict(head=HEAD, arquivos=["docs/a.md"])
        self.prs, self.usadas = [], 0
        self.pergunta = self.teto = self.vedado = None
        self.pedidos_do_teto = []

        def teto(cliente, pr, pedido, atual):
            self.pedidos_do_teto.append((pedido, atual))
            return self.teto

        def lidas(rota, *_):
            self.rota = rota
            return [{"workflow_runs": [self.api.execucao]}]

        for alvo, nome, troca in (
            (d, "ler", lambda numero, vez: (numero, vez)),
            (d, "diagnosticar", lambda lida: self.assertEqual((55, 1), lida) or self.achado),
            (d, "espera_pessoa", lambda dados: self.pergunta),
            (destravar, "ler_pr", lambda *a: self.dados),
            (entrada, "teto_da_pr", teto),
            (entrada, "paginas", lambda rota: self.prs),
            (entrada, "gh", lidas),
            (entrada, "execucoes_de_hoje", lambda *a: self.usadas),
            (travas, "sem_robo", lambda *a: self.vedado and paradas.Aviso(self.vedado, "chief", "Corrija.")),
            (fila, "criar_etiqueta", lambda escrita: None),
        ):
            self.enterContext(mock.patch.object(alvo, nome, troca))

    def varrer(self):
        ambiente = dict(FABRICA_DESTRAVA=self.modo, FABRICA_FILA=self.fila, FABRICA_TETO="20")
        with redirect_stdout(io.StringIO()) as saida:
            falhas = destravar.varrer(destravar.Contexto(self.api, self.api, ambiente, self.agora))
        self.saida = saida.getvalue()
        return falhas

    def recibos(self):
        return tentativas.recibos(7, self.api.comentarios)

    def parou(self, trecho, quem="chief"):
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertTrue(self.recibos()[-1].achado.travada)
        self.assertIn(trecho, self.api.comentarios[-1]["body"])
        self.assertIn(f"Quem resolve: {quem}", self.api.comentarios[-1]["body"])
        antes = len(self.api.escritas)
        self.varrer()
        self.assertEqual(antes, len(self.api.escritas))

    def intocada(self):
        self.varrer()
        self.assertEqual([], self.api.escritas)


class Repete(Base):
    def test_revisao_derrubada_pela_rede_volta_com_recibo_antes(self):
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)
        rotas = [(metodo, rota.split("/")[-1]) for metodo, rota, _ in self.api.escritas]
        self.assertEqual(
            [("POST", "comments"), ("DELETE", estado.BLOQUEIO), ("POST", "labels"), ("POST", "comments")], rotas
        )
        registro = historico_paradas.ler(self.api.comentarios[1])
        self.assertEqual(
            ("Liberação", "Fábrica", "retomada automática"), (registro.acao, registro.papel, registro.motivo)
        )
        self.assertEqual("55:1", self.recibos()[0].execucao)
        self.assertEqual(HEAD, self.recibos()[0].head)
        self.assertFalse(self.recibos()[0].achado.travada)
        self.assertIn("A Fábrica vai repetir uma vez no mesmo commit.", self.api.comentarios[0]["body"])
        self.assertEqual({("agent:review", "55")}, set(self.pedidos_do_teto))

    def test_conserto_volta_como_conserto(self):
        self.api = GitHub(fluxo="agent-implement-pr.yml")
        self.varrer()
        self.assertEqual(["agent:implement"], self.api.marcas)

    def test_issue_volta_para_a_fila(self):
        self.api = GitHub(da_pr=False)
        self.varrer()
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertIn("agent-implement.yml/runs?event=issues&created=%3E%3D2026-12-30T22%3A50", self.rota)

    def test_queda_no_meio_da_troca_da_issue_termina_na_proxima(self):
        self.api = GitHub(da_pr=False)
        self.varrer()
        self.api.marcas = [estado.BLOQUEIO, fila.ESPERA]
        self.varrer()
        self.assertEqual([fila.ESPERA], self.api.marcas)
        self.assertEqual(1, len(self.recibos()))

    def test_queda_depois_do_recibo_termina_na_proxima(self):
        self.api.recusar = "labels"
        self.assertEqual(1, self.varrer())
        self.assertIn("::warning::#7", self.saida)
        self.api.recusar = ""
        self.assertEqual(0, self.varrer())
        self.assertEqual(["agent:review"], self.api.marcas)
        self.assertEqual(1, len(self.recibos()))

    def test_rede_que_cai_numa_parada_nao_derruba_a_varredura(self):
        for erro in (TimeoutError("lento"), IncompleteRead(b""), ErroDoGitHub("502")):
            with self.subTest(erro=erro), mock.patch.object(destravar, "tratar", side_effect=erro):
                self.assertEqual(1, self.varrer())
                self.assertIn("::warning::#7", self.saida)

    def test_mesma_causa_no_mesmo_commit_nao_repete_de_novo(self):
        antes = tentativas.Tentativa(7, HEAD, REDE, "54:1")
        self.api.comentarios = [dict(body=tentativas.recibo(antes), user={"login": recibo.BOT})]
        with mock.patch.object(destravar, "bloqueou", lambda cliente, execucao, parada: str(execucao) == "55"):
            self.varrer()
            self.parou("a tentativa automática já foi usada")

    def test_teto_diario_espera_sem_perder_o_recibo(self):
        self.usadas = 20
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.usadas = 19
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)
        self.assertEqual(1, len(self.recibos()))


class Cota(Base):
    achado = COTA

    def test_espera_a_hora_da_cota(self):
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertIn("depois de 31/12 06:00 UTC", self.api.comentarios[0]["body"])
        self.agora = AGORA.replace(hour=5, minute=59)
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.agora = AGORA.replace(hour=6)
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_commit_novo_na_espera_nao_e_tocado(self):
        self.varrer()
        self.api.head, self.agora = NOVO, AGORA.replace(hour=7)
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_pergunta_que_chega_na_espera_para(self):
        self.varrer()
        self.pergunta, self.agora = "Responda", AGORA.replace(hour=7)
        self.varrer()
        self.parou("espera uma pessoa: Responda")

    def test_hora_da_cota(self):
        casos = (
            ("resets 6am (UTC)", datetime(2026, 12, 31, 6, tzinfo=UTC)),
            ("resets 12am (UTC)", datetime(2027, 1, 1, 0, tzinfo=UTC)),
            ("resets 12:15pm (UTC)", datetime(2026, 12, 31, 12, 15, tzinfo=UTC)),
            ("resets 4:50am (UTC)", datetime(2027, 1, 1, 4, 50, tzinfo=UTC)),
            ("resets Jan 2, 3:30pm (UTC)", datetime(2027, 1, 2, 15, 30, tzinfo=UTC)),
            ("resets Jan 8, 4:50am (UTC)", datetime(2027, 1, 8, 4, 50, tzinfo=UTC)),
            ("resets Jan 9, 6am (UTC)", FIM + timedelta(hours=5)),
            ("resets Dec 30, 6am (UTC)", FIM + timedelta(hours=5)),
            ("resets Feb 31, 6am (UTC)", FIM + timedelta(hours=5)),
            ("sem hora", FIM + timedelta(hours=5)),
        )
        for texto, volta in casos:
            with self.subTest(texto):
                self.assertEqual(volta, destravar.volta_da_cota(texto, FIM))

    def test_limite_do_github_espera_uma_hora(self):
        self.achado = d.Diagnostico(d.PASSAGEIRA, "limite-do-github", "rate limit")
        self.varrer()
        self.agora = FIM + timedelta(minutes=59)
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.agora = FIM + timedelta(hours=1)
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)


class Atrasado(Base):
    achado = ATRASADO

    def test_atualiza_o_ramo_e_so_depois_pede_o_trabalho(self):
        self.varrer()
        self.assertEqual(("PUT", "pulls/7/update-branch", {"expected_head_sha": HEAD}), self.api.escritas[-1])
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.api.head, self.api.pais = NOVO, [HEAD, "c" * 40]
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_commit_de_pessoa_no_lugar_da_atualizacao_nao_e_tocado(self):
        for pais in ([HEAD], ["c" * 40, HEAD]):
            with self.subTest(pais):
                self.api = GitHub()
                self.varrer()
                self.api.head, self.api.pais = NOVO, pais
                self.varrer()
                self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_recusa_da_atualizacao_para(self):
        self.api.recusar = "update-branch"
        self.varrer()
        self.parou("o ramo não pôde ser atualizado (o GitHub respondeu 422)")


class Para(Base):
    def test_causa_sem_acao_so_explica_uma_vez(self):
        for causa in sorted(set(d.DESTINOS) - destravar.REPETE):
            with self.subTest(causa):
                self.api, self.achado = GitHub(), d.Diagnostico(causa, "chave", "linha do log")
                self.varrer()
                self.assertIn(f"parou por {causa} (`chave`).", self.api.comentarios[-1]["body"])
                self.assertNotIn("linha do log", self.api.comentarios[-1]["body"])
                self.parou(decisao.DECISOES[causa].acao, decisao.DECISOES[causa].quem)

    def test_impedimentos_da_pr(self):
        casos = (("pergunta", "Responda"), ("teto", "teto de rodadas"), ("vedado", "mexe na própria Fábrica"))
        for campo, motivo in casos:
            with self.subTest(campo):
                self.api = GitHub(fluxo="agent-implement-pr.yml")
                self.pergunta = self.teto = self.vedado = None
                setattr(self, campo, motivo)
                self.varrer()
                self.parou(motivo)

    def test_arquivo_da_fabrica_nao_impede_repetir_a_revisao(self):
        self.vedado = "mexe na própria Fábrica"
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_issue_com_pr_ou_sem_fila(self):
        self.api, self.fila = GitHub(da_pr=False), "desligada"
        self.varrer()
        self.parou("fila de implementações está desligada")
        self.api, self.fila = GitHub(da_pr=False), "ligada"
        self.prs = [dict(number=9, head=dict(ref="agent/issue-8-1")), dict(number=10, head=dict(ref="agent/issue-7-1"))]
        self.varrer()
        self.parou("a PR #10 já está aberta")
        self.api, self.prs = GitHub(da_pr=False), self.prs[:1]
        self.varrer()
        self.assertEqual([fila.ESPERA], self.api.marcas)


class NaoToca(Base):
    def test_etiqueta_que_manda_parar(self):
        for marca in (estado.PESSOA, "do-not-merge", "agent:chief", estado.ATIVA, fila.ESPERA):
            with self.subTest(marca):
                self.api = GitHub()
                self.api.marcas.append(marca)
                self.intocada()

    def test_issue_com_parada_de_pessoa(self):
        self.api = GitHub(da_pr=False)
        self.api.marcas.append(estado.PESSOA)
        self.intocada()

    def test_fechada_rascunho_e_sem_evento(self):
        for campo, valor in (("estado", "closed"), ("rascunho", True), ("eventos", [])):
            with self.subTest(campo):
                self.api = GitHub()
                setattr(self.api, campo, valor)
                self.intocada()

    def test_bloqueio_de_pessoa_fora_da_janela_da_execucao(self):
        for desvio in (-6, 6):
            with self.subTest(desvio):
                self.api = GitHub()
                self.api.eventos = [self.api.bloqueio(FIM + timedelta(seconds=desvio))]
                self.intocada()
                self.assertIn("nenhuma execução da Fábrica", self.saida)

    def test_vale_o_ultimo_bloqueio(self):
        self.api.eventos.append(self.api.bloqueio(FIM + timedelta(minutes=5)))
        self.api.eventos.append(self.api.bloqueio(FIM, "outra"))
        self.intocada()

    def test_bloqueio_nas_bordas_da_janela_vale(self):
        for desvio in (-5, 5):
            with self.subTest(desvio):
                self.api = GitHub()
                self.api.eventos = [self.api.bloqueio(FIM + timedelta(seconds=desvio))]
                self.varrer()
                self.assertEqual(["agent:review"], self.api.marcas)

    def test_execucao_que_passou_ou_de_outro_commit_ou_issue(self):
        for campo, valor in (("conclusion", "success"), ("head_sha", NOVO)):
            with self.subTest(campo):
                self.api = GitHub()
                self.api.execucao[campo] = valor
                self.intocada()
        self.api = GitHub(da_pr=False)
        self.api.execucao["display_title"] = "Implementar issue #70"
        self.intocada()

    def test_finish_sem_horario_nao_prova_nada(self):
        parada = destravar.ler_parada(self.api, 7)
        for fim in (dict(started_at=None, completed_at=None), dict(started_at=FIM.isoformat(), completed_at=None)):
            jobs = {"jobs": [dict(name="finish", **fim)]}
            self.assertFalse(destravar.bloqueou(mock.Mock(pedir=lambda *a, jobs=jobs: jobs), 55, parada))
        self.assertFalse(destravar.bloqueou(mock.Mock(pedir=lambda *a: {"jobs": []}), 55, parada))

    def test_bloqueio_antigo(self):
        self.agora = FIM + timedelta(hours=24, seconds=1)
        self.intocada()
        self.agora = FIM + timedelta(hours=24)
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_mudanca_durante_a_decisao(self):
        def chegou(*_):
            self.api.marcas.append(estado.PESSOA)
            return 0

        with mock.patch.object(entrada, "execucoes_de_hoje", chegou):
            self.varrer()
        self.assertEqual([estado.BLOQUEIO, estado.PESSOA], self.api.marcas)
        self.assertIn("mudou durante a decisão", self.saida)

    def test_recibo_de_quem_nao_e_o_robo_nao_age(self):
        falso = tentativas.recibo(tentativas.Tentativa(7, HEAD, REDE._replace(travada=True), "55:1"))
        self.api.comentarios = [dict(body=falso, user={"login": "alguem"})]
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)


class Ensaio(Base):
    def test_comenta_diz_uma_vez_e_nao_gasta_tentativa(self):
        self.modo = "comenta"
        self.varrer()
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertEqual(1, len(self.api.comentarios))
        self.assertIn("Ensaio: nada mudou. A [execução]", self.api.comentarios[0]["body"])
        self.assertEqual([], self.recibos())
        self.modo = "ligada"
        self.varrer()
        self.assertEqual(["agent:review"], self.api.marcas)

    def test_voltar_para_comenta_segura_a_espera(self):
        self.achado = COTA
        self.varrer()
        self.modo, self.agora = "comenta", AGORA.replace(hour=7)
        self.varrer()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)


class Entrada(unittest.TestCase):
    def rodar(self, modo, falhas=0):
        ambiente = dict(FABRICA_DESTRAVA=modo, GITHUB_TOKEN="robo", MUTACAO_PAT="escrita", GITHUB_REPOSITORY=REPO)
        with mock.patch.object(destravar, "varrer", return_value=falhas) as varrer, redirect_stdout(io.StringIO()):
            destravar.main(ambiente)
        return varrer

    def test_nasce_desligada(self):
        for modo in ("", "desligada", None):
            self.rodar(modo).assert_not_called()

    def test_comenta_com_o_robo_e_etiqueta_com_a_chave_de_escrita(self):
        contexto = self.rodar("ligada").call_args.args[0]
        self.assertEqual(("robo", "escrita"), (contexto.cliente.token, contexto.escrita.token))
        self.rodar("comenta").assert_called_once()

    def test_falha_fica_vermelha(self):
        with self.assertRaisesRegex(SystemExit, "próxima varredura"):
            self.rodar("ligada", 1)


if __name__ == "__main__":
    unittest.main()
