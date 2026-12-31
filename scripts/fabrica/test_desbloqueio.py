import os
import unittest
from unittest.mock import patch

from scripts.fabrica import atualiza_pr, paradas, passo
from scripts.fabrica.test_passo import ACHADO, HEAD, VELHO, GitHub, registro, SEM_PROVA


class Plataforma(GitHub):
    def __init__(self):
        super().__init__()
        self.comentarios = []
        self.escritas = []
        self.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.eventos[0]["created_at"] = "2025-01-01T00:00:00Z"
        self.rotular(paradas.BLOQUEIO)

    def rotular(self, nome):
        self.pr["labels"] = [dict(name=nome)]
        numero = len(self.eventos) + 1
        hora = f"2025-01-01T00:00:{numero:02d}Z"
        self.eventos.append(dict(id=numero, event="labeled", label=dict(name=nome), created_at=hora))

    def todas(self, caminho):
        if caminho == "issues/12/comments":
            return self.comentarios
        return super().todas(caminho)

    def pedir(self, metodo, caminho, corpo=None):
        if metodo == "GET":
            return super().pedir(metodo, caminho, corpo)
        self.escritas.append((metodo, caminho))
        if metodo == "POST" and caminho == "issues/12/comments":
            self.comentarios.append(dict(corpo, id=44, user={"login": "github-actions[bot]"}))
        elif metodo == "PATCH" and caminho == "issues/comments/44":
            self.comentarios[-1].update(corpo)
        else:
            raise AssertionError(caminho)


class Desbloqueio(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))
        self.api = Plataforma()
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))

    def rodar(self, acao="labeled"):
        self.gh.reset_mock()
        passo.automatico(self.api, 12, acao, HEAD)
        return [v for c in self.gh.call_args_list for v in c.args]

    def conferir(self, motivo, quem):
        texto = self.api.comentarios[-1]["body"]
        self.assertIn(motivo, texto)
        self.assertIn("Quem resolve: " + quem, texto)
        self.assertIn("Próxima ação:", texto)

    def test_agenda_com_clean_e_bloqueio_so_comenta_uma_vez(self):
        self.api.execucoes["agent-review.yml"] = ["success", "success"]
        for _ in range(3):
            self.assertFalse(self.rodar("agenda"))
            self.conferir("liberação pendente", "chief")
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])

    def test_teto_de_conserto_so_quando_ha_achados(self):
        self.api.execucoes["agent-implement-pr.yml"] = ["success"] * 2
        self.api.revisoes = [dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)]
        self.assertFalse(self.rodar())
        self.conferir("teto de rodadas", "chief")
        self.api.revisoes = []
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")

    def test_1233_teto_nao_vira_falha_apos_receber_o_bloqueio(self):
        self.api.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        self.api.revisado = VELHO
        self.api.arquivos = [dict(filename="docs/chefes/README.md")]
        self.api.execucoes["agent-review.yml"] = ["success", "success"]
        self.api.pr["labels"] = []
        with patch.object(passo, "merge_puro", return_value=False):
            chamadas = self.rodar("agenda")
            self.assertEqual(chamadas[:5], ["pr", "edit", "12", "--add-label", paradas.BLOQUEIO])
            self.assertEqual(chamadas[5:-1], ["pr", "comment", "12", "--body"])
            self.assertIn("teto de rodadas", chamadas[-1])
        self.api.rotular(paradas.BLOQUEIO)
        for acao in ("labeled", "agenda"):
            self.assertFalse(self.rodar(acao))
            self.conferir("teto de rodadas", "chief")
        self.assertEqual(len(self.api.escritas), 1)

    def test_conflito_marcado_nao_ganha_pedido(self):
        for mergeavel, pede in ((False, False), (None, False), (True, True)):
            with self.subTest(mergeavel=mergeavel):
                self.api.pr.update(labels=[dict(name="agent:conflito")], mergeable=mergeavel)
                self.api.revisoes = []
                self.assertEqual("agent:review" in self.rodar("freios.yml"), pede)

    def test_um_comentario_para_check_conflito_e_resolucao(self):
        self.api.checks[0]["conclusion"] = "failure"
        self.assertFalse(self.rodar())
        self.conferir("check vermelho: Freios", "chief")
        self.rodar()
        self.api.checks[0]["conclusion"] = "success"
        self.api.pr["mergeable"] = False
        self.assertFalse(self.rodar("edited"))
        self.conferir("conflito", "chief")
        self.api.pr["mergeable"] = True
        self.assertFalse(self.rodar("edited"))
        self.conferir("liberação pendente", "chief")
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")] + [("PATCH", "issues/comments/44")] * 2)

    def test_ci_nao_repete_revisao_ja_iniciada(self):
        self.api.revisado = HEAD
        self.api.pr["labels"] = []
        self.api.revisoes = []
        for resultado in ("success", "failure"):
            passo.continuar(
                self.api, self.api.pr["head"]["ref"], "freios.yml", dict(HEAD_SHA=HEAD, CONCLUSAO=resultado)
            )
        self.gh.assert_not_called()

    def test_pat_so_para_mutacoes(self):
        with (
            patch.dict(os.environ, GITHUB_TOKEN="leitura", MUTACAO_PAT="etiquetas"),
            patch.object(passo.subprocess, "run") as run,
        ):
            passo.gh("pr", "edit", "12", "--add-label", "agent:blocked")
            self.assertEqual(run.call_args.kwargs["env"]["GH_TOKEN"], "etiquetas")
            self.assertNotIn("GH_TOKEN", {k: v for k, v in os.environ.items() if v == "etiquetas"})

    def test_decisao_e_etiqueta_sem_motivo(self):
        self.api.rotular(paradas.PESSOA)
        self.api.pr["body"] = "Door: one-way"
        self.assertFalse(self.rodar())
        self.conferir("espera decisão", "dono")
        self.api.pr["body"] = "Door: two-way"
        self.assertFalse(self.rodar("edited"))
        self.conferir("liberação pendente", "chief")
        self.assertIn(
            "Confira se precisa mesmo do dono; se não, resolva e retire a etiqueta", self.api.comentarios[0]["body"]
        )
        self.api.pr["labels"] = []
        self.assertIn("--auto", self.rodar("unlabeled"))

    def test_1275_parada_grave_diz_o_que_falta_ate_a_decisao(self):
        self.api.arquivos = [
            dict(filename="scripts/posts_x/telas/outras.mjs"),
            dict(filename="docs/agents/selecao-de-ideias.md"),
        ]
        self.api.revisoes = []
        self.api.pr["body"] = SEM_PROVA
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")
        for trecho in (HEAD, "independente", "achados", "prova", "checks", "CLEAN"):
            self.assertIn(trecho, self.api.comentarios[-1]["body"])
        self.api.revisoes.append(dict(registro(HEAD), commit_id=HEAD))
        self.assertFalse(self.rodar())
        self.conferir("falta prova", "chief")
        self.api.pr["body"] = "Door: one-way"
        self.assertFalse(self.rodar())
        self.conferir("espera decisão", "dono")
        self.assertEqual(self.api.pr["labels"], [dict(name=paradas.BLOQUEIO)])

    def test_retirar_a_etiqueta_so_mescla_com_clean_independente_no_sha(self):
        self.api.arquivos = [dict(filename="scripts/posts_x/telas/outras.mjs")]
        self.api.pr["body"] = self.api.pr["body"].replace("BAIXA", "ALTA")
        self.api.pr["labels"] = []
        bom, velho = (dict(registro(sha), commit_id=sha) for sha in (HEAD, VELHO))
        achado = dict(registro(HEAD, achado=ACHADO), commit_id=HEAD)
        pessoa = dict(bom, body=bom["body"].replace("Exige pessoa: não", "Exige pessoa: sim"))
        correcao = dict(bom, body=f"Correção do registro {HEAD}")
        casos = [[], [velho], [bom, achado], [pessoa], [bom, correcao]]
        for revisoes in casos:
            self.api.revisoes = revisoes
            self.assertNotIn("--auto", self.rodar("unlabeled"), revisoes)
        self.api.revisoes = [bom]
        self.assertIn("--auto", self.rodar("unlabeled"))
        for corpo in (SEM_PROVA, self.api.pr["body"].replace(HEAD, VELHO)):
            with patch.dict(self.api.pr, body=corpo):
                self.assertNotIn("--auto", self.rodar("unlabeled"))

    def test_correcao_do_revisor_em_arquivo_comum_mescla_como_antes(self):
        self.api.arquivos = [dict(filename="scripts/x.py")]
        self.api.pr["labels"] = []
        frase = f"\nSHA inicial lido: {VELHO}. Os commits seguintes são do próprio revisor."
        clean = registro(HEAD)
        self.api.revisoes = [dict(clean, body=clean["body"] + frase, commit_id=HEAD)]
        self.assertIn("--auto", self.rodar("unlabeled"))

    def test_nota_da_parada_diz_o_que_libera(self):
        self.rodar()
        self.conferir("liberação pendente", "chief")
        self.assertIn("- O que libera: CLEAN de revisor independente neste commit", self.api.comentarios[-1]["body"])
        self.api.pr["body"] = "Door: one-way"
        self.rodar("edited")
        self.conferir("espera decisão", "dono")
        self.assertIn("- O que libera: a resposta do dono", self.api.comentarios[-1]["body"])

    def test_arquivo_protegido_sem_parecer_ate_clean(self):
        self.api.arquivos = [dict(filename=".github/workflows/teste.yml")]
        self.api.pr["body"] = self.api.pr["body"].replace("BAIXA", "ALTA")
        self.api.revisoes = []
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")
        self.assertNotIn("VPS", self.api.comentarios[0]["body"])
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.assertFalse(self.rodar("agent-review.yml"))

    def recusada_como_na_1180(self):
        self.api.arquivos = [dict(filename=".agents/skills/verify-home/SKILL.md")]
        self.api.revisoes = []
        self.api.checks[0].update(status="in_progress", conclusion=None)

    def test_liberacao_aparece_antes_do_ci_pendente(self):
        self.recusada_como_na_1180()
        self.assertFalse(self.rodar())
        self.conferir("liberação pendente", "chief")
        texto = self.api.comentarios[-1]["body"]
        self.assertNotIn("VPS", texto)
        self.assertNotIn("SKILL.md", texto)
        self.assertLess(texto.index("liberação pendente"), texto.index("Também: verificação pendente"))
        self.api.checks[0].update(status="completed", conclusion="success")
        self.assertFalse(self.rodar("edited"))
        self.conferir("falta revisão", "chief")
        self.assertNotIn("Também:", self.api.comentarios[-1]["body"])

    def test_check_vermelho_vence_revisao_manual(self):
        self.api.execucoes["agent-review.yml"] = ["success", "success"]
        self.recusada_como_na_1180()
        self.api.checks[1]["conclusion"] = "failure"
        self.assertFalse(self.rodar())
        self.conferir("check vermelho: Auditoria de dependências", "chief")

    def test_revisao_manual_ja_feita_nao_e_pedida_de_novo(self):
        self.recusada_como_na_1180()
        for achado in ("", ACHADO):
            with self.subTest(achado=achado):
                self.api.revisoes = [dict(registro(HEAD, achado=achado), commit_id=HEAD)]
                self.assertFalse(self.rodar())
                self.conferir("liberação pendente", "chief")
                self.assertNotIn("manual", self.api.comentarios[-1]["body"])

    def test_falha_registrada_continua_no_aviso_com_revisao_manual(self):
        self.recusada_como_na_1180()
        self.api.checks[0].update(status="completed", conclusion="success")
        self.assertFalse(self.rodar("falha-parada"))
        self.conferir("execução falhou", "chief")
        self.assertFalse(self.rodar("reavaliar-parada"))
        self.conferir("execução falhou", "chief")

    def test_mescla_sem_resposta_e_segunda_informacao(self):
        self.recusada_como_na_1180()
        self.api.checks[0].update(status="completed", conclusion="success")
        self.api.pr["mergeable"] = None
        self.assertFalse(self.rodar())
        self.conferir("liberação pendente", "chief")
        self.assertIn("Também: verificação pendente", self.api.comentarios[-1]["body"])

    def test_so_a_etiqueta_de_bloqueio_antecipa_a_revisao_manual(self):
        self.recusada_como_na_1180()
        self.api.rotular(paradas.PESSOA)
        self.assertFalse(self.rodar())
        self.conferir("verificação pendente", "Fábrica")
        self.assertNotIn("manual", self.api.comentarios[-1]["body"])

    def test_crew_do_repositorio_nao_pede_revisor_na_vps(self):
        self.api.arquivos = [dict(filename="scripts/crew_filtro.py")]
        self.api.pr["body"] = "Door: two-way"
        self.api.revisoes = []
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")
        self.assertNotIn("VPS", self.api.comentarios[0]["body"])

    def test_revisao_automatica_nao_e_parada(self):
        self.api.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        self.assertFalse(self.rodar())
        self.conferir("falta revisão", "chief")
        self.api.pr["labels"] = []
        self.assertIn("agent:review", self.rodar("unlabeled"))

    def test_falta_prova_e_conserto_em_curso(self):
        self.api.arquivos = [dict(filename="scripts/freios/graves.py")]
        self.api.pr["body"] = SEM_PROVA
        self.assertFalse(self.rodar())
        self.conferir("falta prova", "chief")
        self.api.pr["labels"].append(dict(name="agent:implement"))
        self.assertFalse(self.rodar())
        self.conferir("bloqueio com reserva", "chief")
        self.api.rotular(paradas.PESSOA)
        self.api.revisado = HEAD
        self.api.execucoes["agent-implement-pr.yml"] = [None]
        self.api.pr["labels"].append(dict(name="agent:implement"))
        self.assertFalse(self.rodar())
        self.conferir("conserto em curso", "Fábrica")

    def test_marca_de_terceiro_nao_recebe_patch(self):
        self.api.comentarios.append(dict(id=9, user={"login": "outro"}, body=paradas.MARCA))
        self.assertFalse(self.rodar())
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])

    def test_sem_evento_ou_leitura_incompleta_nao_libera(self):
        self.api.eventos = []
        self.assertNotIn("--remove-label", self.rodar())
        self.api.rotular(paradas.BLOQUEIO)
        self.api.checks = []
        self.assertNotIn("--remove-label", self.rodar())

    def test_evento_de_check_verde_reavalia_parada(self):
        self.api.checks[0]["conclusion"] = "failure"
        self.rodar()
        self.api.checks[0]["conclusion"] = "success"
        passo.continuar(self.api, self.api.pr["head"]["ref"], "freios.yml", dict(HEAD_SHA=HEAD, CONCLUSAO="success"))
        self.gh.assert_not_called()
        self.conferir("liberação pendente", "chief")

    def test_entrada_por_falha_nao_se_apaga_ao_receber_a_etiqueta(self):
        self.api.pr["labels"] = []
        self.api.revisoes = []
        self.assertIn("agent:blocked", self.rodar("falha"))
        self.conferir("execução falhou", "chief")
        self.api.rotular(paradas.BLOQUEIO)
        self.assertFalse(self.rodar())
        self.conferir("execução falhou", "chief")
        self.api.revisoes = [dict(registro(HEAD), commit_id=HEAD)]
        self.assertFalse(self.rodar("edited"))

    def test_decisao_de_produto_nao_vira_tecnica(self):
        parecer = dict(registro(HEAD), commit_id=HEAD)
        parecer["body"] = parecer["body"].replace("pessoa: não", "pessoa: sim").replace("produto: não", "produto: sim")
        self.api.revisoes = [parecer]
        self.assertFalse(self.rodar())
        self.conferir("espera decisão", "dono")

    def test_conflito_do_atualizador_mantem_recibo_sem_empilhar(self):
        with patch.object(atualiza_pr, "Cliente", return_value=self.api), patch.object(atualiza_pr, "gh") as gh:
            self.api.rotular("agent:in-progress")
            atualiza_pr.bloquear(12, HEAD, VELHO)
            gh.assert_any_call("pr", "edit", "12", "--add-label", "agent:conflito")
            gh.assert_any_call("pr", "edit", "12", "--remove-label", "agent:in-progress")
            self.assertNotIn(paradas.BLOQUEIO, [v for c in gh.call_args_list for v in c.args])
            self.api.rotular(paradas.BLOQUEIO)
        self.api.pr["mergeable"] = False
        self.rodar()
        self.assertEqual(len(self.api.comentarios), 1)
        self.assertIn(atualiza_pr.marca(HEAD, VELHO), self.api.comentarios[0]["body"])
        self.conferir("conflito", "chief")

    def test_conflito_resolvido_depois_da_falha_pede_revisao_sozinho(self):
        self.api.revisoes = []
        self.api.rotular("agent:in-progress")

        def editar(*args):
            nomes = {item["name"] for item in self.api.pr["labels"]}
            if args[:2] == ("pr", "edit"):
                nomes = nomes | {args[4]} if args[3] == "--add-label" else nomes - {args[4]}
                self.api.pr["labels"] = [dict(name=nome) for nome in nomes]

        with patch.object(atualiza_pr, "Cliente", return_value=self.api), patch.object(atualiza_pr, "gh", editar):
            atualiza_pr.bloquear(12, HEAD, VELHO)
        self.assertIn("O que libera: o fim do conflito", self.api.comentarios[0]["body"])
        self.assertNotIn("CLEAN", self.api.comentarios[0]["body"])
        self.assertIn("agent:review", self.rodar("synchronize"))

    def test_so_a_saida_do_conflito_pede_a_primeira_revisao_sem_push(self):
        self.api.pr["labels"] = []
        self.api.eventos.clear()
        self.api.revisoes = []
        with patch.object(passo, "Cliente", return_value=self.api):
            for nome, pedidos in (("outra", 0), ("agent:in-progress", 0), ("agent:conflito", 1)):
                with self.subTest(nome=nome):
                    passo.main(dict(ACAO="unlabeled", ETIQUETA=nome, PR=12, HEAD_SHA=HEAD, LIGADA="true"))
                    self.assertEqual(self.gh.call_count, pedidos)
        self.gh.assert_called_once_with("pr", "edit", "12", "--add-label", "agent:review")

    def test_parada_humana_com_clean_nunca_sai(self):
        for nomes in ([paradas.PESSOA], [paradas.BLOQUEIO], sorted(paradas.PARADAS)):
            with self.subTest(nomes=nomes):
                self.api.comentarios.clear()
                self.api.eventos.clear()
                for nome in nomes:
                    self.api.rotular(nome)
                    self.api.eventos[-1]["actor"] = dict(login="pessoa", type="User", id=321)
                self.api.pr["labels"] = [dict(name=n) for n in nomes]
                for acao in ("labeled", "edited", "unlabeled"):
                    self.assertFalse(self.rodar(acao))
                self.assertEqual(len(self.api.comentarios), 1)
                self.assertNotIn("resolvido", self.api.comentarios[0]["body"])

    def test_falha_com_bloqueio_anterior(self):
        self.api.revisoes = []
        self.api.execucoes["agent-review.yml"] = ["failure"]
        passo.continuar(
            self.api, self.api.pr["head"]["ref"], "agent-review.yml", dict(HEAD_SHA=HEAD, CONCLUSAO="failure")
        )
        self.gh.assert_not_called()
        self.conferir("execução falhou", "chief")
        self.assertFalse(self.rodar())
        self.conferir("execução falhou", "chief")

    def test_desarmar_nao_impede_aviso(self):
        self.api.pr["auto_merge"] = {"enabled": True}
        self.api.checks[0]["conclusion"] = "failure"

        def desarmar(*args):
            if "--disable-auto" in args:
                self.api.pr = dict(self.api.pr, auto_merge=None, updated_at="agora")

        self.gh.side_effect = desarmar
        self.assertIn("--disable-auto", self.rodar())
        self.conferir("check vermelho: Freios", "chief")
