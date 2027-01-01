import io
import json
import re
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from pathlib import Path
from unittest import mock

import yaml

from scripts.fabrica import atualiza_aviso, destravar, estado, historico_paradas, partida, reserva_pr
from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_aviso_atrasado import Reserva
from scripts.fabrica.test_destravar import AGORA, FIM, HEAD, NOVO, Base, GitHub
from scripts.fabrica.test_forma_dos_fluxos import FLUXOS
from scripts.fabrica.test_passo import HEAD as HEAD_DA_PR

PEDIDOS = {
    "implement": "agent:implement",
    "review": "agent:review",
    "implement-pr": "agent:implement",
    "update-branch": "agent:update-branch",
}
CANCELADA = d.Diagnostico(d.CANCELADA, "por-pessoa", "The run was canceled by @x")
ANTES = FIM - timedelta(minutes=30)
INICIO = FIM - timedelta(minutes=20)


class Partida(Base):
    achado = CANCELADA

    def preparar(self, fluxo, marcas):
        self.api = GitHub(da_pr=fluxo != "implement", fluxo=f"agent-{fluxo}.yml")
        self.api.execucao["created_at"] = INICIO.isoformat()
        self.api.marcas = list(marcas)
        self.api.eventos = [self.api.marcado(ANTES, PEDIDOS[fluxo])]
        self.pedido = PEDIDOS[fluxo]
        self.classificou = []
        self.classificador = True

    def gh(self, *args):
        if args[1] == "view":
            return "\n".join(self.api.marcas)
        if args[1] == "edit":
            acao = self.api.marcas.append if args[3] == "--add-label" else self.api.marcas.remove
            acao(args[4])
        return ""

    def classificar(self, env, numero):
        self.assertEqual((7, [estado.ATIVA]), (numero, self.api.marcas))
        self.classificou.append(numero)
        if self.classificador:
            parada = destravar.ler_parada(self.api, numero, estado.ATIVA)
            destravar.decidir(self.contexto(), parada, self.api.execucao, self.achado)
        return self.classificador

    def partir(self, cancelada=False, head=HEAD):
        env = dict(NUMERO="7", PEDIDO=self.pedido, HEAD_SHA=head, GITHUB_SHA=NOVO, GITHUB_RUN_ID="55")
        env["CANCELADA"] = "true" if cancelada else "false"
        with (
            mock.patch.object(estado, "gh", self.gh),
            mock.patch.object(partida, "classificar", self.classificar),
            redirect_stdout(io.StringIO()),
        ):
            partida.corrigir(self.api, env)

    def test_os_quatro_fluxos_antes_e_depois_da_troca_repetem_uma_vez(self):
        for fluxo, pedido in PEDIDOS.items():
            for marca in (pedido, estado.ATIVA):
                with self.subTest(fluxo=fluxo, marca=marca):
                    self.preparar(fluxo, [marca])
                    self.partir(cancelada=True)
                    repetido = "agent:queued" if fluxo == "implement" else pedido
                    self.assertEqual([repetido], self.api.marcas)
                    self.assertEqual([7], self.classificou)

    def test_segundo_cancelamento_no_mesmo_commit_nao_repete(self):
        for fluxo, pedido in PEDIDOS.items():
            with self.subTest(fluxo=fluxo):
                self.preparar(fluxo, [estado.ATIVA])
                self.partir(cancelada=True)
                self.api.marcas = [pedido]
                self.api.execucao = self.api.execucao | dict(id=55, run_attempt=2)
                self.partir(cancelada=True)
                self.assertNotIn(pedido, self.api.marcas)
                self.assertNotIn("agent:queued", self.api.marcas)

    def test_commit_mais_novo_solta_o_pedido_cancelado_sem_repetir(self):
        for fluxo in ("review", "implement-pr", "update-branch"):
            for marca in (PEDIDOS[fluxo], estado.ATIVA):
                with self.subTest(fluxo=fluxo, marca=marca):
                    self.preparar(fluxo, [marca, "outra"])
                    self.api.head = NOVO
                    self.partir(cancelada=True)
                    self.assertEqual(["outra"], self.api.marcas)
                    self.assertEqual([], self.classificou)

    def test_atualizacao_substituida_devolve_o_bloqueio_que_ela_tirou(self):
        self.preparar("update-branch", [estado.ATIVA, "outra"])
        self.api.head = NOVO
        historico = (("Parada", "espera o chief"), ("Liberação", historico_paradas.TIROU_O_BLOQUEIO))
        for registro in historico:
            corpo = historico_paradas.da_fabrica(*registro)
            self.api.comentarios.append(dict(body=corpo, user={"login": historico_paradas.BOT}))
        ler, marcas = self.api.pedir, [{"name": nome} for nome in self.api.marcas]
        com_marcas = lambda metodo, rota, corpo=None: ler(metodo, rota, corpo) | {"labels": marcas}
        with mock.patch.object(self.api, "pedir", com_marcas):
            self.partir(cancelada=True)
        self.assertEqual({"outra", estado.BLOQUEIO}, set(self.api.marcas))
        self.assertEqual([], self.classificou)

    def freios(self):
        recibo = f"<!-- agent:update-branch {HEAD} {NOVO} -->"
        return sum(recibo in item["body"].splitlines() for item in self.api.comentarios)

    def test_atualizacao_que_desiste_deixa_o_recibo_que_freia_a_varredura(self):
        for classificador in (True, False):
            with self.subTest(classificador=classificador):
                self.preparar("update-branch", [estado.ATIVA])
                self.partir(cancelada=True)
                self.assertEqual((["agent:update-branch"], 0), (self.api.marcas, self.freios()))
                self.api.marcas = [estado.ATIVA]
                self.api.execucao = self.api.execucao | dict(run_attempt=2)
                self.classificador = classificador
                self.partir(cancelada=True)
                self.assertEqual(1, self.freios())

    def test_quem_espera_vaga_nao_reservou_ou_nao_atualiza_fica_sem_o_recibo(self):
        self.preparar("update-branch", [estado.ATIVA])
        self.usadas = 20
        self.partir(cancelada=True)
        self.assertEqual((["agent:queued"], 0), (self.api.marcas, self.freios()))
        for fluxo, marca in (("update-branch", "agent:update-branch"), ("review", estado.ATIVA)):
            with self.subTest(fluxo=fluxo):
                self.preparar(fluxo, [marca])
                self.classificador = False
                self.partir(cancelada=True)
                self.assertEqual(([estado.BLOQUEIO], 0), (self.api.marcas, self.freios()))

    def test_bloqueio_da_atualizacao_nao_volta_depois_do_conflito_resolvido(self):
        self.preparar("update-branch", [estado.ATIVA])
        self.classificador = False
        with mock.patch.object(estado, "registrar") as registrar:
            self.partir()
        motivo = registrar.call_args.args[3]
        historico = [historico_paradas.da_fabrica("Parada", motivo)]
        historico.append(historico_paradas.da_fabrica("Liberação", historico_paradas.TIROU_O_BLOQUEIO))
        comentarios = [dict(body=corpo, user={"login": historico_paradas.BOT}) for corpo in historico]
        self.assertIsNone(atualiza_aviso.bloqueio_a_devolver(comentarios))

    def test_atualizacao_nao_gasta_rodada_de_revisao(self):
        for nome, consulta in (("update-branch", False), ("review", True)):
            with self.subTest(nome=nome):
                self.preparar(nome, [estado.ATIVA])
                self.pedidos_do_teto.clear()
                self.teto = "teto"
                self.partir(cancelada=True)
                self.assertEqual(not consulta, PEDIDOS[nome] in self.api.marcas)
                self.assertEqual(consulta, bool(self.pedidos_do_teto))

    def test_falha_sem_cancelamento_com_commit_novo_ainda_e_classificada(self):
        self.preparar("review", ["agent:review"])
        self.api.head = NOVO
        self.partir()
        self.assertEqual([7], self.classificou)

    def test_rotulo_do_mesmo_segundo_da_execucao_e_desta_execucao(self):
        self.preparar("review", ["agent:review"])
        self.api.eventos = [self.api.marcado(INICIO, "agent:review")]
        self.partir()
        self.assertEqual([7], self.classificou)

    def test_outros_eventos_depois_nao_escondem_o_pedido(self):
        for nome, acao in (("agent:zzz", "labeled"), ("aaa", "labeled"), ("agent:review", "unlabeled")):
            with self.subTest(nome=nome, acao=acao):
                self.preparar("review", ["agent:review"])
                self.api.eventos.append(self.api.marcado(AGORA, nome) | dict(event=acao))
                self.partir()
                self.assertEqual([7], self.classificou)

    def test_commit_novo_com_sha_menor_tambem_substitui(self):
        self.preparar("review", [estado.ATIVA])
        self.api.head = "0" * 40
        self.partir(cancelada=True)
        self.assertEqual([], self.api.marcas)

    def test_pr_de_fork_nao_e_tocada(self):
        self.preparar("review", ["agent:review"])
        with mock.patch.object(partida.porteiro, "da_pr", return_value="a PR vem de um fork"):
            self.partir()
        self.assertEqual(["agent:review"], self.api.marcas)
        self.assertEqual([], self.classificou)

    def test_sem_classificador_a_etiqueta_vira_bloqueio(self):
        for fluxo, pedido in PEDIDOS.items():
            with self.subTest(fluxo=fluxo):
                self.preparar(fluxo, [pedido])
                self.classificador = False
                self.partir()
                self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_pedido_refeito_depois_desta_execucao_fica_para_a_proxima(self):
        self.preparar("review", ["agent:review"])
        self.api.eventos.append(self.api.marcado(AGORA, "agent:review"))
        self.partir()
        self.assertEqual(["agent:review"], self.api.marcas)
        self.assertEqual([], self.classificou)

    def test_nada_a_corrigir_quando_fechada_ou_sem_o_pedido(self):
        for estado_do_item, marcas in (("closed", ["agent:review"]), ("open", ["outra"]), ("open", [])):
            with self.subTest(estado=estado_do_item, marcas=marcas):
                self.preparar("review", marcas)
                self.api.estado = estado_do_item
                self.partir()
                self.assertEqual(marcas, self.api.marcas)
                self.assertEqual([], self.classificou)

    def test_parada_anterior_fica_e_o_pedido_sai(self):
        self.preparar("review", [estado.BLOQUEIO, "agent:review"])
        self.partir()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertEqual([], self.classificou)


class Classificador(unittest.TestCase):
    def test_so_o_codigo_zero_conta_como_decidido_e_o_prazo_e_de_200_segundos(self):
        for codigo, decidiu in ((-1, False), (0, True), (1, False)):
            with self.subTest(codigo=codigo), mock.patch.object(partida.subprocess, "run") as rodar:
                rodar.return_value.returncode = codigo
                self.assertIs(decidiu, partida.classificar({}, 7))
                self.assertEqual(200, rodar.call_args.kwargs["timeout"])

    def test_classificador_que_nao_responde_nao_decidiu(self):
        with mock.patch.object(partida.subprocess, "run", side_effect=OSError), redirect_stdout(io.StringIO()):
            self.assertIs(False, partida.classificar({}, 7))


class FimSubstituido(Reserva):
    def setUp(self):
        super().setUp()
        self.executar()
        self.api.efeitos.clear()
        self.env.update(IDENTIDADE="77", PONTA=HEAD_DA_PR, FAILED="true", CANCELADA="true")

    def test_commit_mais_novo_solta_so_a_propria_reserva_cancelada(self):
        self.pr["head"]["sha"] = "c" * 40
        solta = [("pr", "edit", "12", "--remove-label", estado.ATIVA)]
        for identidade, efeitos in (("0", []), ("999", []), ("77", solta)):
            with self.subTest(identidade=identidade), redirect_stdout(io.StringIO()):
                reserva_pr.main(dict(self.env, IDENTIDADE=identidade), ["vigiar", "fim"])
                self.assertEqual(efeitos, self.api.efeitos)

    def test_sem_commit_novo_a_cancelada_segue_para_o_classificador(self):
        with mock.patch.object(partida, "classificar", return_value=True) as classificar:
            reserva_pr.main(self.env, ["vigiar", "fim"])
        classificar.assert_called_once()


class FimSemPrimeiroJob(Reserva):
    def test_review_e_implement_pr_falhos_passam_pela_partida_com_o_pedido_do_evento(self):
        for pedido in ("agent:review", "agent:implement"):
            with self.subTest(pedido=pedido):
                self.pedir(pedido)
                Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(self.evento))
                self.evento["pull_request"]["number"] = 12
                with mock.patch.object(partida, "corrigir") as corrigir:
                    reserva_pr.main(dict(self.env, LIBERAR="failure"), ["vigiar", "fim"])
                env = corrigir.call_args.args[1]
                self.assertEqual(("12", pedido, HEAD_DA_PR), (env["NUMERO"], env["PEDIDO"], env["HEAD_SHA"]))

    def test_o_implement_tira_numero_e_pedido_do_evento_da_issue(self):
        Path(self.env["GITHUB_EVENT_PATH"]).write_text(
            json.dumps(dict(issue=dict(number=7), label=dict(name="agent:implement")))
        )
        with mock.patch.object(partida, "corrigir") as corrigir:
            partida.main(dict(self.env, BOT_TOKEN="x"))
        env = corrigir.call_args.args[1]
        self.assertEqual(("7", "agent:implement", ""), (env["NUMERO"], env["PEDIDO"], env["HEAD_SHA"]))


def fluxo(nome):
    return yaml.safe_load((FLUXOS / f"agent-{nome}.yml").read_text(encoding="utf-8"))["jobs"]


class Fios(unittest.TestCase):
    def test_o_fim_roda_quando_o_primeiro_job_nao_termina(self):
        for nome in ("implement", "review", "implement-pr"):
            with self.subTest(nome=nome):
                fim = fluxo(nome)["finish"]
                self.assertIn("needs.liberar.result != 'skipped'", fim["if"])
                self.assertIn("needs.liberar.result != 'success'", fim["if"])
                (passo,) = [p for p in fim["steps"] if p.get("name", "").startswith("Transition")]
                ambiente = {**fim.get("env", {}), **passo["env"]}
                self.assertEqual("${{ secrets.FACTORY_PAT }}", ambiente["GH_TOKEN"])
                self.assertEqual("${{ vars.FABRICA_DESTRAVA }}", ambiente["FABRICA_DESTRAVA"])
                if nome == "implement":
                    self.assertIn("python3 -m scripts.fabrica.partida", passo["run"])
                else:
                    self.assertEqual("${{ needs.liberar.result }}", ambiente["LIBERAR"])
                    self.assertEqual("${{ contains(needs.*.result, 'cancelled') }}", ambiente["CANCELADA"])

    def test_atualizacao_que_nao_comecou_vai_para_a_partida(self):
        jobs = fluxo("update-branch")
        for resultado in ("failure", "cancelled"):
            self.assertIn(f"needs.liberar.result == '{resultado}'", jobs["partida"]["if"])
        passo = jobs["partida"]["steps"][-1]
        self.assertEqual("python3 -m scripts.fabrica.partida", passo["run"])
        self.assertEqual(PEDIDOS["update-branch"], passo["env"]["PEDIDO"])
        self.assertRegex(jobs["publish"]["if"], re.escape("needs.liberar.result == 'success'"))

    def test_atualizacao_cancelada_depois_vai_para_a_partida_e_nao_bloqueia_no_publicar(self):
        jobs = fluxo("update-branch")
        self.assertIn("contains(needs.*.result, 'cancelled')", jobs["partida"]["if"])
        self.assertIn("!contains(needs.*.result, 'cancelled')", jobs["publish"]["if"])


if __name__ == "__main__":
    unittest.main()
