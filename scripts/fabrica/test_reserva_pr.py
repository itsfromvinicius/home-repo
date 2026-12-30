import json
import subprocess
import sys

from scripts.fabrica import estado, passo, reserva_pr
from scripts.fabrica.test_aviso_atrasado import DEPOIS, REVIEW, Reserva
from scripts.fabrica.test_passo import HEAD, REPO, VELHO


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
