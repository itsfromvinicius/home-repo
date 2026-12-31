import json
import subprocess
import sys
from unittest.mock import patch

from scripts.fabrica import estado, passo, reserva_pr
from scripts.fabrica.test_aviso_atrasado import DEPOIS, REVIEW, Reserva
from scripts.fabrica.test_passo import HEAD, REPO, VELHO


class DepoisDoPush(Reserva):
    def setUp(self):
        super().setUp()
        self.executar()
        self.api.efeitos.clear()
        self.tempo = self.enterContext(patch.object(reserva_pr, "time"))
        self.tempo.monotonic.return_value = 100
        self.env.update(IDENTIDADE="77", PONTA=VELHO, FAILED="true")

    def publicar(self):
        return reserva_pr.vigiar(self.api, self.evento, "77", VELHO)

    def test_um_ou_varios_atrasos_so_aceitam_a_ponta_publicada(self):
        for atrasos, ponta in ((1, VELHO), (4, "c" * 40)):
            self.pr["head"]["sha"] = HEAD
            self.tempo.sleep.reset_mock()

            def atualizar(_, atrasos=atrasos, ponta=ponta):
                if self.tempo.sleep.call_count == atrasos:
                    self.pr["head"]["sha"] = ponta

            self.tempo.sleep.side_effect = atualizar
            final = reserva_pr.vigiar(self.api, self.evento, "77", ponta)
            self.assertEqual(final["head"]["sha"], ponta)
            self.assertEqual(self.tempo.sleep.call_count, atrasos)

    def test_finish_espera_a_ponta_e_so_entao_solta(self):
        self.api.trocar_depois("pulls/12", lambda r: self.pr["head"].update(sha=VELHO))
        reserva_pr.main(self.env, ["vigiar", "fim"])
        self.assertEqual(self.api.efeitos, [("pr", "edit", "12", "--remove-label", estado.ATIVA)])

    def test_nunca_chega_recusa_em_ate_um_minuto(self):
        with self.assertRaisesRegex(SystemExit, "head mudou"):
            reserva_pr.main(self.env, ["vigiar", "fim"])
        pausas = [c.args[0] for c in self.tempo.sleep.call_args_list]
        self.assertEqual(pausas, [1, 2, 4, 8, 15, 20])
        self.assertLessEqual(sum(pausas), 60)
        self.assertFalse(self.api.efeitos)

    def test_desconta_tempo_de_rede_e_nao_aceita_resposta_tardia(self):
        self.tempo.sleep.side_effect = lambda _: self.pr["head"].update(sha=VELHO)
        for agora in (160, 175):

            def atrasar(_, agora=agora):
                self.tempo.monotonic.return_value = agora

            self.pr["head"]["sha"] = HEAD
            self.tempo.monotonic.return_value = 100
            self.tempo.sleep.reset_mock()
            self.api.trocar_depois("pulls/12", lambda r, f=atrasar: self.api.trocar_depois("pulls/12", f))
            with self.subTest(agora=agora), self.assertRaisesRegex(SystemExit, "prazo"):
                self.publicar()
            self.tempo.sleep.assert_called_once_with(1)

    def test_se_a_proxima_pausa_atingiria_o_limite_nao_espera(self):
        for agora in (159, 175):
            self.tempo.monotonic.return_value = 100
            self.api.trocar_depois("pulls/12", lambda _, t=agora: setattr(self.tempo.monotonic, "return_value", t))
            with self.subTest(agora=agora), self.assertRaisesRegex(SystemExit, "prazo"):
                self.publicar()
            self.tempo.sleep.assert_not_called()

    def test_ultima_pausa_que_cabe_no_limite_ainda_confirma(self):
        self.api.trocar_depois("pulls/12", lambda _: setattr(self.tempo.monotonic, "return_value", 158.5))
        self.tempo.sleep.side_effect = lambda _: self.pr["head"].update(sha=VELHO)
        self.assertEqual(self.publicar()["head"]["sha"], VELHO)
        self.tempo.sleep.assert_called_once_with(1)

    def test_primeira_leitura_lenta_com_a_ponta_certa_continua_aceita(self):
        self.pr["head"]["sha"] = VELHO
        self.api.trocar_depois("pulls/12", lambda _: setattr(self.tempo.monotonic, "return_value", 190))
        self.assertEqual(self.publicar()["head"]["sha"], VELHO)
        self.tempo.sleep.assert_not_called()

    def test_erro_ao_reler_nao_libera_nem_tenta_de_novo(self):
        self.api.trocar_depois("pulls/12", OSError("sem resposta"))
        with self.assertRaisesRegex(OSError, "sem resposta"):
            reserva_pr.main(self.env, ["vigiar", "fim"])
        self.tempo.sleep.assert_called_once_with(1)
        self.assertFalse(self.api.efeitos)

    def test_terceira_ponta_ou_mudanca_durante_a_espera_recusa_imediatamente(self):
        for troca in (
            lambda: self.pr["head"].update(sha="c" * 40),
            lambda: self.pr["base"].update(ref="outra"),
            lambda: self.pr["labels"].append(dict(name=estado.PESSOA)),
            lambda: self.pr.update(draft=True),
            lambda: self.pr.update(state="closed"),
            lambda: self.eventos[-1].update(id=78),
        ):
            with self.subTest(troca=troca):
                self.conferir_troca(troca)

    def conferir_troca(self, troca):
        self.tempo.sleep.reset_mock()
        self.tempo.sleep.side_effect = lambda _: troca()
        with patch.dict(self.pr, json.loads(json.dumps(self.pr))), self.assertRaises(SystemExit):
            reserva_pr.main(self.env, ["vigiar", "fim"])
        self.tempo.sleep.assert_called_once_with(1)
        self.assertFalse(self.api.efeitos)

    def test_a_ponta_certa_nao_basta_se_a_reserva_mudou(self):
        def trocar(_):
            self.pr["head"]["sha"] = VELHO
            self.eventos[-1]["id"] = 78

        self.tempo.sleep.side_effect = trocar
        with self.assertRaisesRegex(SystemExit, "reserva mudou"):
            reserva_pr.main(self.env, ["vigiar", "fim"])
        self.tempo.sleep.assert_called_once_with(1)
        self.assertFalse(self.api.efeitos)

    def bloquear_na_publicacao(self):
        self.pr["head"]["sha"] = VELHO
        self.pr["labels"] = [dict(name=estado.BLOQUEIO)]
        for id_, evento, marca in ((78, "labeled", estado.BLOQUEIO), (79, "unlabeled", estado.ATIVA)):
            self.eventos.append(dict(id=id_, event=evento, label=dict(name=marca), created_at="2026-12-31T06:18:09Z"))

    def test_1275_finish_aceita_a_reserva_que_a_publicacao_encerrou_com_bloqueio(self):
        self.bloquear_na_publicacao()
        for falhou in ("false", "true"):
            with self.subTest(falhou=falhou):
                reserva_pr.main(dict(self.env, FAILED=falhou), ["vigiar", "fim"])
                self.assertFalse(self.api.efeitos)
                self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])
        self.tempo.sleep.assert_not_called()

    def test_1275_reserva_encerrada_nao_autoriza_escrita_antes_do_fim(self):
        self.bloquear_na_publicacao()
        with self.assertRaisesRegex(SystemExit, "outra reserva"):
            reserva_pr.main(self.env, ["vigiar"])

    def test_1275_finish_recusa_encerramento_que_nao_e_o_desta_execucao(self):
        def outra_reserva():
            for id_, evento in ((80, "labeled"), (81, "unlabeled")):
                quando = f"2026-12-31T06:19:{id_ - 70}Z"
                self.eventos.append(dict(id=id_, event=evento, label=dict(name=estado.ATIVA), created_at=quando))

        for troca in (
            outra_reserva,
            lambda: self.eventos.pop(),
            lambda: self.env.update(IDENTIDADE="76"),
            lambda: self.env.update(IDENTIDADE=""),
            lambda: self.pr.update(labels=[]),
            lambda: self.pr.update(labels=[dict(name=estado.PESSOA)]),
            lambda: self.pr["labels"].append(dict(name=estado.ATIVA)),
            lambda: self.pr["labels"].append(dict(name=REVIEW)),
            lambda: self.pr["head"].update(sha="c" * 40),
        ):
            inicio = len(self.eventos)
            self.bloquear_na_publicacao()
            troca()
            with self.subTest(troca=troca), self.assertRaisesRegex(SystemExit, "Sem escrita"):
                reserva_pr.main(self.env, ["vigiar", "fim"])
            self.assertFalse(self.api.efeitos)
            del self.eventos[inicio:]
            self.env.update(IDENTIDADE="77")

    def test_encerrada_olha_so_as_duas_ultimas_marcas_do_historico(self):
        self.bloquear_na_publicacao()
        reserva, fim = (dict(self.eventos[i], label=dict(name=estado.ATIVA)) for i in (-3, -1))
        antes = [dict(reserva, id=70), dict(fim, id=71), dict(reserva, id=72), dict(fim, id=73)]
        for historico, esperado in (
            ([], False),
            ([reserva], False),
            ([fim], False),
            ([reserva, fim], True),
            ([antes[3], reserva, fim], True),
            ([*antes[2:], reserva, fim], True),
            ([*antes, reserva, fim], True),
            ([reserva, fim, *antes[:2]], False),
            ([dict(fim, id=77), dict(fim, id=78)], False),
            ([dict(fim, id=77), reserva], False),
        ):
            self.eventos[:] = historico
            with self.subTest(historico=[(item["id"], item["event"]) for item in historico]):
                self.assertIs(esperado, reserva_pr.encerrada_com_bloqueio(self.api, self.evento, "77", VELHO))

    def test_encerrada_recusa_identidade_maior_ou_menor(self):
        self.bloquear_na_publicacao()
        for identidade, esperado in (("76", False), ("77", True), ("78", False)):
            with self.subTest(identidade=identidade):
                self.assertIs(esperado, reserva_pr.encerrada_com_bloqueio(self.api, self.evento, identidade, VELHO))

    def test_sem_push_ou_terceira_ponta_nao_espera(self):
        reserva_pr.vigiar(self.api, self.evento, "77", HEAD)
        self.pr["head"]["sha"] = "c" * 40
        for ponta in (HEAD, VELHO):
            with self.assertRaisesRegex(SystemExit, "head mudou"):
                reserva_pr.vigiar(self.api, self.evento, "77", ponta)
        self.tempo.sleep.assert_not_called()


class Ocorrencia(Reserva):
    def test_etiqueta_comum_nao_e_bloqueio_para_a_agenda(self):
        self.pr["labels"] = [dict(name="acompanhamento")]
        self.assertFalse(passo.retomar(self.api, self.pr))

    def test_origem_ausente_nula_ou_sem_nome(self):
        head = self.pr["head"]
        del head["repo"]
        with self.assertRaises(KeyError):
            self.executar()
        head["repo"] = dict(full_name="")
        with self.assertRaisesRegex(ValueError, "Origem incompleta"):
            self.executar()
        head["repo"] = None
        self.obsoleto()

    def test_mudanca_da_principal_nao_reaproveita_a_reserva(self):
        for ref in ("anterior", "nova"):
            self.pr["base"]["ref"] = self.evento["repository"]["default_branch"] = ref
            self.assertEqual(reserva_pr.mudou(self.evento, self.pr, REPO), "a base mudou")

    def test_nem_identidade_anterior_nem_posterior_pode_soltar(self):
        self.executar()
        self.api.efeitos.clear()
        for identidade in ("76", "78"):
            env = dict(self.env, IDENTIDADE=identidade, PONTA=HEAD, FAILED="false")
            with self.assertRaisesRegex(SystemExit, "reserva mudou"):
                reserva_pr.main(env, ["vigiar", "fim"])
        self.eventos[-1]["event"] = "unlabeled"
        with self.assertRaisesRegex(SystemExit, "reserva mudou"):
            reserva_pr.vigiar(self.api, self.evento, "77", HEAD)
        self.assertEqual(self.api.efeitos, [])

    def test_recusa_nao_tenta_reservar_de_novo(self):
        self.eventos.append(dict(self.eventos[0], label=dict(name=estado.ATIVA), id=71))
        self.env.update(LIBERADO="", MOTIVO="teto")
        self.assertEqual(self.executar(), "")
        self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])

    def test_troca_do_pedido_no_processo_descarta_sem_falhar_ou_escrever(self):
        pasta = self.saida.parent
        (pasta / "evento").write_text(json.dumps(self.evento))
        reposicao = dict(self.eventos[0], created_at=DEPOIS)
        (pasta / "sitecustomize.py").write_text(
            "from scripts.freios import github_api\nfrom scripts.fabrica import estado\n"
            f"consultas = iter([{self.eventos!r}, [], [{reposicao!r}]])\n"
            "github_api.Cliente.todas=lambda self,rota: next(consultas)\n"
            f"github_api.Cliente.pedir=lambda self,metodo,rota: {self.pr!r} if rota=='pulls/12' else {self.api.recursos['actions/runs/42']!r}\n"
            "estado.gh=print\n"
        )
        resultado = subprocess.run(
            [sys.executable, "-m", "scripts.fabrica.reserva_pr"],
            env=dict(self.env, PYTHONPATH=f"{pasta}:."),
            capture_output=True,
            text=True,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(
            resultado.stdout.strip(), "Aviso obsoleto: a reserva mudou durante a conferência; sem despacho."
        )
        self.assertFalse(self.saida.exists())

    def test_historico_encurtado_nao_confirma_ocorrencia(self):
        self.executar()
        self.saida.write_text("")
        anteriores = [dict(self.eventos[-1], id=75, event="unlabeled")]
        with self.assertRaisesRegex(RuntimeError, "origem da reserva"):
            reserva_pr.concluir(self.api, self.evento, self.env, anteriores)
        self.assertFalse(self.saida.read_text())

    def test_saida_desconhecida_nao_e_autorizacao(self):
        self.env["LIBERADO"] = "talvez"
        with self.assertRaises(ValueError):
            self.executar()
        self.assertFalse(self.api.efeitos)

    def test_comum_nao_impede_pedido_mas_outro_estado_sim(self):
        self.pr["labels"].append(dict(name="documentação"))
        self.assertIsNone(reserva_pr.mudou(self.evento, self.pr, REPO))
        for nome in estado.ESTADOS - {REVIEW}:
            pr = dict(self.pr, labels=[*self.pr["labels"], dict(name=nome)])
            self.assertTrue(reserva_pr.mudou(self.evento, pr, REPO), nome)

    def test_ativa_no_historico_impede_segunda_reserva(self):
        self.eventos.append(dict(self.eventos[0], label=dict(name=estado.ATIVA), id=71))
        self.obsoleto()

    def test_ultima_aplicacao_distinta_da_primeira_e_da_retirada(self):
        primeira = dict(self.eventos[0], label=dict(name=estado.ATIVA), id=71)
        self.eventos.extend([primeira, dict(primeira, id=72, event="unlabeled", created_at=DEPOIS)])
        self.assertEqual(self.executar(), "liberado=sim\n")
        self.assertEqual(self.saida.read_text(), "identidade=77\nliberado=sim\n")
        self.assertEqual(reserva_pr.ultima(self.api, self.evento, estado.ATIVA)["id"], 77)
        primeira["created_at"] = DEPOIS
        with self.assertRaisesRegex(RuntimeError, "mesmo segundo"):
            reserva_pr.ultima(self.api, self.evento, estado.ATIVA)

    def test_ultima_ocorrencia_retirada_ou_prefixo_trocado_nao_libera(self):
        self.executar()
        anterior = self.eventos[-1]
        self.eventos.append(dict(anterior, id=78, event="unlabeled"))
        with self.assertRaisesRegex(RuntimeError, "origem da reserva"):
            reserva_pr.concluir(self.api, self.evento, self.env, [anterior])
        self.eventos.append(dict(anterior, id=79))
        with self.assertRaisesRegex(RuntimeError, "origem da reserva"):
            reserva_pr.concluir(self.api, self.evento, self.env, [])

    def test_falta_de_identidade_ou_ponta_impede_publicacao(self):
        self.executar()
        for identidade, ponta, marca in (("", HEAD, estado.ATIVA), ("77", "", estado.ATIVA), ("77", "", REVIEW)):
            self.pr["labels"] = [dict(name=marca)]
            with self.assertRaisesRegex(SystemExit, "Sem escrita"):
                reserva_pr.vigiar(self.api, self.evento, identidade, ponta)

    def test_falha_na_ponta_original_bloqueia(self):
        self.executar()
        reserva_pr.main(dict(self.env, IDENTIDADE="77", PONTA=HEAD, FAILED="true"), ["vigiar", "fim"])
        self.assertEqual(self.pr["labels"], [dict(name=estado.BLOQUEIO)])

    def test_rascunho_pronto_e_fim_pela_linha_de_comando(self):
        self.pr["draft"] = self.evento["pull_request"]["draft"] = True
        self.executar()
        self.pr["draft"] = False
        pasta = self.saida.parent
        (pasta / "sitecustomize.py").write_text(
            "from scripts.freios import github_api\nfrom scripts.fabrica import estado\n"
            f"github_api.Cliente.todas=lambda self,rota: {self.eventos!r}\n"
            f"github_api.Cliente.pedir=lambda self,*args: {self.pr!r}\n"
            "estado.gh=print\n"
        )
        env = dict(self.env, PYTHONPATH=f"{pasta}:.", IDENTIDADE="77", PONTA=HEAD, FAILED="false", PRONTA="sim")
        for args, saida in (([], ""), (["fim"], "pr edit 12 --remove-label agent:in-progress")):
            resultado = subprocess.run(
                [sys.executable, "-m", "scripts.fabrica.reserva_pr", "vigiar", *args],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(resultado.returncode, 0, resultado.stderr)
            self.assertEqual(resultado.stdout.strip(), saida)

    def test_reserva_reposta_entre_leitura_e_soltura_nao_sai(self):
        self.executar()
        self.api.efeitos.clear()
        self.pr["head"]["sha"] = VELHO

        def repor(recursos):
            eventos = recursos["issues/12/events"]
            eventos.append(dict(eventos[-1], id=78, event="unlabeled"))
            eventos.append(dict(eventos[-1], id=79, event="labeled", created_at="2026-12-30T08:37:00Z"))

        self.api.trocar_depois("pulls/12", repor)
        self.assertTrue(reserva_pr.concluir(self.api, self.evento, self.env, []))
        self.assertEqual(self.eventos[-1]["id"], 79)
        self.assertEqual(self.api.efeitos, [])
        self.assertEqual(self.pr["labels"], [dict(name=estado.ATIVA)])

    def test_falha_apos_publicar_outro_head_solte_sem_bloquear(self):
        self.executar()
        for ponta in (VELHO, "c" * 40):
            self.api.efeitos.clear()
            self.pr["labels"] = [dict(name=estado.ATIVA)]
            self.pr["head"]["sha"] = ponta
            reserva_pr.main(dict(self.env, IDENTIDADE="77", PONTA=ponta, FAILED="true"), ["vigiar", "fim"])
            self.assertEqual(self.api.efeitos, [("pr", "edit", "12", "--remove-label", estado.ATIVA)])
            self.assertFalse(self.pr["labels"])
