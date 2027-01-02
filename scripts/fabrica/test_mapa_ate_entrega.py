import copy
import unittest
from unittest.mock import patch

from scripts.fabrica import cadeia, divisao, estado, spec_do_mapa
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.simulador import GitHubSimulado, Interrompido
from scripts.fabrica.test_cadeia import API, BOT, MAPA, Rede
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, FILHAS, LISTA, PAI

ETAPAS = MAPA + "/sub_issues"


class Mapa(Rede):
    def preparar(self):
        r = self.recursos
        del r[PAI]
        r[LISTA].clear()
        r[MAPA] = dict(
            id=1010,
            sub_issues_summary={"total": 2},
            number=1,
            title="Responder",
            state="open",
            user=DONO,
            body="## Decisions so far\n\n- Votar pelo celular (#7)\n- Ver histórico (#8)",
            labels=[dict(name="wayfinder:map"), dict(name=estado.ATIVA)],
        )
        r[MAPA + "/comments"] = []
        r[ETAPAS] = []
        for n, titulo in ((7, "Voto"), (8, "Histórico")):
            r[ETAPAS].append(
                dict(number=n, title=titulo, state="closed", repository_url=API, parent_issue_url=f"{API}/{MAPA}")
            )
            r[f"issues/{n}"] = r[ETAPAS][-1]
            r[f"issues/{n}/comments"] = []

    def _pela_api(self, metodo, rota, corpo):
        nova = super()._pela_api(metodo, rota, corpo)
        if metodo == "POST" and rota == "issues" and nova["number"] == 2:
            nova.update(user=BOT, labels=[], html_url="https://github.com/dono/repo/issues/2")
            if corpo.get("parent_issue_id") == self.recursos[MAPA]["id"]:
                nova["parent_issue_url"] = f"{API}/{MAPA}"
                self.recursos[ETAPAS].append(nova)
                self.recursos[MAPA]["sub_issues_summary"]["total"] += 1
        if rota == MAPA + "/comments" and metodo == "POST":
            self.recursos[rota][-1]["user"] = BOT
        if rota == COMENTARIOS and not self.recursos[PAI]["labels"]:
            self.recursos[COMENTARIOS][-1]["user"] = BOT
        return nova

    def gerar_spec(self):
        mapa = self.recursos[MAPA]
        dados = spec_do_mapa.fontes(self, mapa, self.recursos[ETAPAS])
        ambiente = dict(FASE="publicar", FABRICA_AGENTES="ligada", SELO=spec_do_mapa.selo(dados))
        texto = dict(
            problema="Não sei se respondi.",
            solucao="Votar e consultar as respostas.",
            historias=[
                "Como dona quero responder no celular para decidir.",
                "Como dona quero ver o histórico para conferir.",
            ],
            decisoes=[
                dict(origem="https://github.com/dono/repo/issues/1", trecho="Ver histórico", sintese="Exibir votos.")
            ],
            testes=[dict(proposta="Conferir o voto.")],
            costuras=[dict(proposta="Ler a lista de votos.")],
            fora_do_escopo="Exportação.",
            notas="Uso em celular.",
            perguntas_dono=["Por quanto tempo guardar votos?"],
            perguntas_chief=["Como paginar o histórico?"],
        )
        with patch.object(spec_do_mapa, "redacao", return_value=texto):
            spec_do_mapa.responder(self, dict(sender=DONO), mapa, ambiente)


class MapaAteEntrega(unittest.TestCase):
    def test_criacao_incerta_nao_repete_com_duas_listas_atrasadas(self):
        for total in (2, 3):
            api = Mapa()

            def cortar(metodo, rota, dados=None, api=api):
                if metodo == "POST" and rota == "issues":
                    api.interromper_apos_gravar()
                return Mapa.pedir(api, metodo, rota, dados)

            with patch.object(api, "pedir", cortar), self.assertRaises(Interrompido):
                api.gerar_spec()
            api.recursos[LISTA].clear()
            api.recursos[ETAPAS].pop()
            api.recursos[MAPA]["sub_issues_summary"]["total"] = total
            with self.subTest(total=total), self.assertRaises(Recusa):
                api.gerar_spec()
            self.assertEqual(sum(r == "issues" for _, r, _ in api.efeitos), 1)

    def test_filha_visivel_so_na_arvore_nao_gera_outra_spec(self):
        api = Mapa()
        api.gerar_spec()
        api.recursos[LISTA].clear()
        api.efeitos.clear()
        api.gerar_spec()
        self.assertFalse(api.efeitos)

    def test_perguntas_perdidas_apos_divisao_barram_admissao_e_cadeia(self):
        api = Mapa()
        api.gerar_spec()
        r = api.recursos
        r[PAI]["labels"] = [dict(name=divisao.ETIQUETA)]
        api.confirmar()
        api.dividir()
        api.atualizar_arvore()
        api.concluir(3)
        api.concluir(4)
        api.efeitos.clear()
        perguntas = r[COMENTARIOS].pop(0)
        for comentarios in ([], [dict(perguntas, body="mudou")]):
            with patch.dict(r, {COMENTARIOS: comentarios + r[COMENTARIOS]}):
                self.assertFalse(divisao.livre(api, r["issues/3"]["body"], 3))
                cadeia.reconciliar(api, 3)
                self.assertFalse(api.efeitos)

    def test_o_caminho_inteiro_nao_toca_o_repositorio_vizinho(self):
        api, vizinho = Mapa(), Mapa()
        vizinho.repositorio = "dono/vizinho"
        GitHubSimulado(api, vizinho)
        antes = copy.deepcopy(vizinho.recursos)
        with patch(f"{__name__}.Mapa", return_value=api):
            self.test_do_mapa_ate_a_reabertura()
        self.assertTrue(api.efeitos)
        self.assertEqual((vizinho.recursos, vizinho.efeitos), (antes, []))

    def test_do_mapa_ate_a_reabertura(self):
        api = Mapa()
        r = api.recursos
        api.gerar_spec()
        r[MAPA]["labels"].remove(dict(name=estado.ATIVA))
        self.assertEqual(r[ETAPAS][-1]["number"], r[PAI]["number"])
        self.assertEqual(r[PAI]["parent_issue_url"], f"{API}/{MAPA}")
        self.assertIn("<!-- perguntas-da-spec:", r[PAI]["body"])
        [perguntas] = r[COMENTARIOS]
        self.assertIn("### Do dono", perguntas["body"])
        r[PAI]["labels"] = [dict(name=divisao.ETIQUETA)]
        api.confirmar()
        r[COMENTARIOS].remove(perguntas)
        with self.assertRaisesRegex(Recusa, "comentário de perguntas"):
            api.dividir()
        self.assertFalse(r[FILHAS])
        r[COMENTARIOS].insert(0, perguntas)
        api.dividir()
        api.conferir(self)
        r[PAI]["labels"].clear()
        api.atualizar_arvore()
        for n, esperado in ((3, "open"), (4, "closed")):
            self.assertTrue(divisao.livre(api, r[f"issues/{n}"]["body"], n))
            api.concluir(n)
            r[f"issues/{n}/events"] = [dict(event="closed", commit_id=f"sha{n}")]
            r[f"commits/sha{n}/pulls"] = [dict(r[f"pulls/{n + 10}"], merge_commit_sha=f"sha{n}")]
            cadeia.reconciliar(api, n)
            self.assertEqual(r[f"issues/{n}"]["state"], "closed")
            self.assertEqual([r[rota]["state"] for rota in (PAI, MAPA)], [esperado, esperado])
        for pr in (13, 14):
            self.assertIn(f"#{pr}", r[COMENTARIOS][-1]["body"])
        r["issues/3"].update(state="open", state_reason="reopened")
        cadeia.reconciliar(api, 3)
        self.assertEqual([r[rota]["state"] for rota in (PAI, MAPA)], ["open", "open"])
