import unittest
from unittest.mock import patch

from scripts.fabrica import cadeia, divisao
from scripts.fabrica.simulador import ROBO, Interrompido, Simulador
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, FILHAS, PAI, GitHub

BOT = dict(ROBO, id=41898282)
MAPA = "issues/1"
ANTES = "2026-12-30T09:54:42Z"
FECHO = "2026-12-30T09:54:43Z"
EVENTO = "2026-12-30T09:54:44Z"
API = "https://api.github.com/repos/dono/repo"


class Rede(GitHub):
    def __init__(self):
        super().__init__()
        self.data_evento = EVENTO
        self.provas = {}
        self.preparar()

    def preparar(self):
        r = self.recursos
        r["issues/9"] = dict(number=9, labels=[])
        r[MAPA] = dict(number=1, state="open", labels=[{"name": "wayfinder:map"}], user=DONO)
        r[PAI].update(state="open", parent_issue_url=f"{API}/{MAPA}", user=BOT)
        r[MAPA + "/sub_issues"] = [r[PAI]]
        r[MAPA + "/comments"] = []
        self.confirmar()
        self.dividir()
        self.atualizar_arvore()
        self.efeitos.clear()

    def atualizar_arvore(self):
        r = self.recursos
        for rota in (MAPA, PAI):
            r[rota]["sub_issues_summary"] = {"total": len(r[rota + "/sub_issues"])}
            r[rota + "/events"] = []
            r[rota]["comments"] = len(r[rota + "/comments"])
        for item in r[FILHAS] + [r[PAI]]:
            item["repository_url"] = API

    def concluir(self, n):
        self.recursos[f"issues/{n}"].update(state="closed", state_reason="completed", closed_at=FECHO)
        repo = {"nameWithOwner": self.repositorio}
        self.provas[n] = {
            "number": n + 10,
            "repository": repo,
            "closingIssuesReferences": {"nodes": [{"number": n, "repository": repo}]},
        }
        self.recursos[f"pulls/{n + 10}"] = {
            "number": n + 10,
            "head": {"repo": {"full_name": self.repositorio}},
            "base": {"ref": "main", "repo": {"full_name": self.repositorio}},
            "body": f"Closes #{n}",
            "merged_at": FECHO,
        }

    def graphql(self, consulta, variaveis):
        if "ClosedEvent" not in consulta:
            return super().graphql(consulta, variaveis)
        evento = {"createdAt": self.data_evento, "closer": self.provas[variaveis["numero"]]}
        return {"repository": {"issue": {"timelineItems": {"nodes": [evento]}}}}

    def _pela_api(self, metodo, rota, corpo):
        if metodo == "PATCH" and rota in (MAPA, PAI):
            self.recursos[rota].update(corpo)
            evento = "closed" if corpo["state"] == "closed" else "reopened"
            data = FECHO if evento == "closed" else None
            self.recursos[rota].update(closed_by=BOT if data else None, closed_at=data)
            self.recursos[rota + "/events"].append(dict(event=evento, actor=BOT, created_at=EVENTO))
            return self._ler(rota)
        elif metodo == "POST" and rota.endswith("/comments") and corpo["body"].startswith("<!-- cadeia:"):
            Simulador._pela_api(self, metodo, rota, corpo)
            comentario = self.recursos[rota][-1]
            comentario.update(user=BOT, created_at=ANTES)
            self.recursos[f"issues/comments/{comentario['id']}"] = comentario
            self.recursos[rota.removesuffix("/comments")]["comments"] = len(self.recursos[rota])
            return comentario
        elif metodo == "PATCH" and rota.startswith("issues/comments/"):
            Simulador._pela_api(self, metodo, rota, corpo)
            return self._ler(rota)
        else:
            return super()._pela_api(metodo, rota, corpo)


class Cadeia(unittest.TestCase):
    def setUp(self):
        self.pausa = self.enterContext(patch.object(cadeia.time, "sleep"))
        self.api = Rede()
        self.r = self.api.recursos
        self.api.concluir(3)
        self.api.concluir(4)

    def estados(self, spec, mapa):
        self.assertEqual((self.r[PAI]["state"], self.r[MAPA]["state"]), (spec, mapa))

    def test_alvo_muda_entre_o_primeiro_get_e_a_lista_atualizada(self):
        self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
        self.api.trocar_depois("issues/3", lambda _: self.api.concluir(3))
        with self.assertRaisesRegex(RuntimeError, "cadeia mudou"):
            cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")

    def test_get_diverge_da_lista_mesmo_quando_nao_e_o_alvo(self):
        for n in (3, 4):
            for mudanca in (
                dict(state="open", closed_at=None),
                dict(closed_at="2026-12-30T09:55:00Z"),
                dict(parent_issue_url=None),
            ):
                with (
                    self.subTest(n=n, mudanca=mudanca),
                    patch.dict(self.r, {"issues/3": dict(self.r["issues/3"], **mudanca)}),
                ):
                    self.assertRaises(RuntimeError, cadeia.reconciliar, self.api, n)
                    self.assertFalse(self.api.efeitos)

    def test_janela_do_evento_na_pr_e_no_fechamento_do_bot(self):
        tarefa = self.r["issues/3"]
        item = dict(number=2, state_reason="completed", closed_by=BOT, closed_at=FECHO)
        evento = dict(event="closed", actor=BOT)
        self.r[PAI + "/events"].append(evento)
        for data in (FECHO, EVENTO, "2026-12-30T09:54:48Z"):
            self.api.data_evento = evento["created_at"] = data
            with self.subTest(data=data, via="PR"):
                self.assertEqual(divisao.prova_da_pr(self.api, tarefa), self.r["pulls/13"])
            for recibo in (ANTES, FECHO):
                with self.subTest(data=data, recibo=recibo):
                    self.assertTrue(cadeia.encerrada(self.api, item, dict(created_at=recibo)))
        for data in ("2026-12-30T09:54:49Z", ANTES, None, "inválida"):
            self.api.data_evento = evento["created_at"] = data
            with self.subTest(data=data):
                self.assertIsNone(divisao.prova_da_pr(self.api, tarefa))
                self.assertRaises(RuntimeError, cadeia.encerrada, self.api, item, dict(created_at=ANTES))

    def test_fechamento_invalido_ou_recibo_posterior_nao_confirma(self):
        for data in (None, "inválida", "2026-12-30"):
            with self.subTest(data=data):
                self.assertFalse(divisao.mesmo_fechamento(data, EVENTO))
                self.assertFalse(divisao.mesmo_fechamento(data, data))
        for data in (None, "inválida", EVENTO):
            with self.subTest(recibo=data):
                self.assertFalse(divisao.mesmo_fechamento(FECHO, EVENTO, dict(created_at=data)))

    def test_data_do_fechamento_diverge_da_pr(self):
        self.r["issues/3"]["closed_at"] = "2026-12-29T09:54:43Z"
        self.assertIsNone(cadeia.entrega(self.api, self.r["issues/3"]))

    def test_pai_nao_numerico_nao_e_consultado(self):
        self.assertIsNone(cadeia.pai(self.api, dict(parent_issue_url=API + "/issues/abc")))

    def test_alvo_desvinculado_nao_autoriza_outra_arvore(self):
        self.r["issues/5"] = dict(number=5, state="closed", parent_issue_url=API + "/issues/1")
        with self.assertRaises(RuntimeError):
            cadeia.reconciliar(self.api, 5)
        self.assertFalse(self.api.efeitos)

    def test_fechamento_humano_com_eventos_atrasados(self):
        cadeia.reconciliar(self.api, 3)
        self.r[PAI].update(closed_by=DONO, closed_at="2026-12-30T09:55:00Z")
        self.r["issues/3"].update(state="open", state_reason="reopened", closed_at=None)
        self.api.efeitos.clear()
        with self.assertRaises(RuntimeError):
            cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_evento_atrasado_uma_leitura_confirma_sem_repetir_patch(self):
        ler = self.api.todas
        atrasar = [True]

        def listar(rota):
            dados = ler(rota)
            if rota == PAI + "/events" and dados and atrasar:
                atrasar.pop()
                return []
            return dados

        with patch.object(self.api, "todas", side_effect=listar):
            cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")
        self.assertEqual(len(self.api.efeitos), 4)

    def test_eventos_ausentes_depois_do_patch_falham_visivelmente(self):
        ler = self.api.todas
        with patch.object(self.api, "todas", side_effect=lambda rota: [] if rota == PAI + "/events" else ler(rota)):
            with self.assertRaises(RuntimeError):
                cadeia.reconciliar(self.api, 3)
        self.estados("closed", "open")
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")

    def test_recibo_oculto_na_lista_nao_repete_post(self):
        ler = self.api.todas
        antes = ler(COMENTARIOS)
        with patch.object(self.api, "todas", side_effect=lambda rota: antes if rota == COMENTARIOS else ler(rota)):
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    cadeia.reconciliar(self.api, 3)
        self.assertEqual(len(self.api.efeitos), 1)
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")

    def test_pr_de_fork_nao_entrega_nem_libera_dependente(self):
        self.r["issues/3/timeline"] = []
        for head in (None, {}, {"repo": {"full_name": "outside/repo"}}):
            with self.subTest(head=head), patch.dict(self.r["pulls/13"], head=head):
                self.assertIsNone(cadeia.entrega(self.api, self.r["issues/3"]))
                self.assertFalse(divisao.livre(self.api, self.r["issues/4"]["body"], 4))

    def test_etapa_reaberta_reabre_so_mapa(self):
        outra = dict(number=5, state="closed", repository_url=API, parent_issue_url=f"{API}/{MAPA}")
        self.r["issues/5"] = outra
        self.r[MAPA + "/sub_issues"].append(outra)
        self.r[MAPA]["sub_issues_summary"]["total"] = 2
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")
        outra.update(state="open", state_reason="reopened")
        cadeia.reconciliar(self.api, 5)
        self.estados("closed", "open")

    def test_reabertura_humana_resiste_ao_evento_antigo(self):
        cadeia.reconciliar(self.api, 3)
        self.r[PAI].update(state="open", state_reason="reopened", closed_at=None, closed_by=None)
        self.r[PAI + "/events"].append(dict(event="reopened", actor=DONO))
        for n in (2, 3):
            cadeia.reconciliar(self.api, n)
            self.estados("open", "open")
        self.r[MAPA + "/events"][-1]["actor"] = DONO
        self.r[PAI].update(state="closed", state_reason="completed", closed_by=DONO, closed_at=FECHO)
        self.r[PAI + "/events"].append(dict(event="closed", actor=DONO, created_at=EVENTO))
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "open")

    def test_duas_prs_repeticao_atraso_e_reabertura(self):
        self.r["issues/4"].update(state="open", state_reason="reopened")
        cadeia.reconciliar(self.api, 3)
        self.estados("open", "open")
        self.api.concluir(4)
        cadeia.reconciliar(self.api, 4)
        self.estados("closed", "closed")
        self.assertIn("#13", self.r[COMENTARIOS][-1]["body"])
        self.assertIn("#14", self.r[COMENTARIOS][-1]["body"])
        self.assertIn("#2", self.r[MAPA + "/comments"][0]["body"])
        feitos = len(self.api.efeitos)
        cadeia.reconciliar(self.api, 3)
        self.assertEqual(len(self.api.efeitos), feitos)
        self.r["issues/3"].update(state="open", state_reason="reopened")
        cadeia.reconciliar(self.api, 4)
        self.estados("open", "open")
        self.api.concluir(3)
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")
        self.assertEqual(sum(m == "POST" for m, _, _ in self.api.efeitos), 2)

    def test_filha_aberta_de_outra_etapa_impede_so_o_mapa(self):
        outra = dict(number=5, state="open", repository_url=API, parent_issue_url=f"{API}/{MAPA}")
        self.r["issues/5"] = outra
        self.r[MAPA + "/sub_issues"].append(outra)
        self.r[MAPA]["sub_issues_summary"]["total"] = 2
        cadeia.reconciliar(self.api, 4)
        self.estados("closed", "open")
        outra.update(state="closed")
        cadeia.reconciliar(self.api, 5)
        self.estados("closed", "closed")

    def test_arvore_incompleta_ou_externa_falha(self):
        for alvo, alteracao in (
            ("issues/3", dict(repository_url=API + "-outra")),
            (PAI, dict(sub_issues_summary={"total": 3})),
        ):
            with patch.dict(self.r[alvo], alteracao), self.assertRaises(RuntimeError):
                cadeia.reconciliar(self.api, 4)
            self.assertFalse(self.api.efeitos)

    def test_recibo_autentico_nao_substitui_fechamento_pelo_bot(self):
        cadeia.reconciliar(self.api, 3)
        self.r[MAPA].update(state="open", closed_at=None, closed_by=None, state_reason=None)
        self.r[MAPA + "/events"].clear()
        self.r[PAI].update(closed_by=DONO)
        self.r[PAI + "/events"][-1]["actor"] = DONO
        self.api.efeitos.clear()
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_sem_prova_nao_fecha(self):
        for alvo, alteracao in [
            ("issues/3", dict(state_reason="not_planned")),
            ("pulls/13", dict(merged_at=None)),
            ("pulls/13", dict(body="Refs #3")),
            ("pulls/13", dict(base={"ref": "dev"})),
            ("pulls/13", dict(base={"ref": "main", "repo": {"full_name": "fora/repo"}})),
            (PAI, dict(parent_issue_url=API + "/issues/9")),
            (MAPA, dict(labels=[])),
        ]:
            with self.subTest(alvo=alvo, dados=alteracao), patch.dict(self.r[alvo], alteracao):
                cadeia.reconciliar(self.api, 4)
                self.assertFalse(self.api.efeitos)

    def test_outra_pr_com_mesmo_numero_nao_vale(self):
        self.api.provas[3]["repository"] = {"nameWithOwner": "outro/repo"}
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_marca_de_terceiro_nao_toma_o_lugar_do_recibo(self):
        falso = dict(user=DONO, body="<!-- cadeia:2 -->\nqualquer texto", id=999)
        self.r[COMENTARIOS].append(falso)
        self.r[PAI]["comments"] += 1
        self.r["pulls/13"]["body"] = "Closes https://github.com/dono/repo/issues/3"
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")
        self.assertEqual(self.r[COMENTARIOS][-1]["user"], BOT)
        self.assertEqual(self.r[COMENTARIOS][-2], falso)

    def test_fechamento_manual_ou_apenas_referencia(self):
        for prova in (None, {}, dict(self.api.provas[3], closingIssuesReferences={"nodes": []})):
            with patch.dict(self.api.provas, {3: prova}):
                cadeia.reconciliar(self.api, 4)
                self.assertFalse(self.api.efeitos)

    def test_sem_recibo_sem_tarefas_ou_com_filha_extra(self):
        self.r[COMENTARIOS].pop()
        cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)
        self.api.dividir()
        self.api.efeitos.clear()
        for filhas in ([], self.r[FILHAS][:1], [*self.r[FILHAS], dict(number=5, state="open")]):
            self.r[FILHAS] = filhas
            self.r[PAI]["sub_issues_summary"]["total"] = len(filhas)
            if len(filhas) == 1:
                cadeia.reconciliar(self.api, 3)
            else:
                self.assertRaises(RuntimeError, cadeia.reconciliar, self.api, 3)
            self.assertFalse(self.api.efeitos)

    def test_cortes_nao_duplicam(self):
        for _ in range(4):
            self.api.interromper_apos_gravar()
            with self.assertRaises(Interrompido):
                cadeia.reconciliar(self.api, 4)
        cadeia.reconciliar(self.api, 4)
        self.estados("closed", "closed")
        self.assertEqual(len(self.api.efeitos), 4)

    def test_reabertura_durante_a_leitura_da_pr_impede_fechamento(self):
        self.api.trocar_depois("pulls/14", lambda r: r["issues/3"].update(state="open"))
        with self.assertRaisesRegex(RuntimeError, "cadeia mudou"):
            cadeia.reconciliar(self.api, 4)
        self.assertFalse(self.api.efeitos)

    def test_pr_visivel_so_na_releitura_fecha_na_mesma_execucao(self):
        self.r["pulls/13"]["body"] = ""
        self.api.trocar_depois("pulls/13", lambda r: r["pulls/13"].update(body="Closes #3"))
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")
        self.pausa.assert_called_once_with(1)

    def test_nao_espera_recusa_ou_tarefa_aberta(self):
        for estado, motivo in (("open", "reopened"), ("closed", "not_planned")):
            self.r["issues/3"].update(state=estado, state_reason=motivo)
            cadeia.reconciliar(self.api, 3)
        self.pausa.assert_not_called()
        self.assertFalse(self.api.efeitos)

    def test_reabertura_durante_a_espera_encerra_as_tentativas(self):
        self.api.provas[3] = None
        self.pausa.side_effect = lambda _: self.r["issues/3"].update(state="open")
        cadeia.reconciliar(self.api, 3)
        self.pausa.assert_called_once_with(1)
        self.assertFalse(self.api.efeitos)

    def test_resposta_que_chega_depois_do_prazo_nao_fecha(self):
        self.r["pulls/13"].update(merged_at=None)
        self.api.trocar_depois("pulls/13", lambda r: r["pulls/13"].update(merged_at=FECHO))
        with patch.object(cadeia.time, "monotonic", side_effect=[0, 1, 2, 61]):
            cadeia.reconciliar(self.api, 3)
        self.assertFalse(self.api.efeitos)

    def test_atraso_no_historico_nao_prova_fechamento(self):
        with patch.object(self.api, "graphql", wraps=self.api.graphql) as consulta:

            def responder(texto, dados):
                if "ClosedEvent" in texto:
                    return {"repository": {"issue": {"timelineItems": {"nodes": []}}}}
                return Rede.graphql(self.api, texto, dados)

            consulta.side_effect = responder
            cadeia.reconciliar(self.api, 3)
        self.assertEqual([c.args[0] for c in self.pausa.call_args_list], [1, 2, 4, 8, 15, 20])
        self.assertFalse(self.api.efeitos)
        cadeia.reconciliar(self.api, 3)
        self.estados("closed", "closed")

    def test_nao_confia_em_recibo_copiado_ou_fechamento_humano(self):
        cadeia.reconciliar(self.api, 4)
        self.r[COMENTARIOS][-1]["user"] = DONO
        self.r[MAPA + "/events"][-1]["actor"] = DONO
        self.r[MAPA]["closed_by"] = DONO
        self.r["issues/4"].update(state="open", state_reason="reopened")
        cadeia.reconciliar(self.api, 4)
        self.estados("closed", "closed")

    def test_spec_fechada_a_mao_nao_fecha_mapa(self):
        self.r[PAI].update(state="closed", state_reason="completed")
        cadeia.reconciliar(self.api, 4)
        self.assertFalse(self.api.efeitos)
