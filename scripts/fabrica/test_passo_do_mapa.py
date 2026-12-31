import os
import runpy
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from scripts.fabrica import entrada, estado, etapa, fila, passo_do_mapa as passo, spec_do_mapa
from scripts.fabrica.simulador import Interrompido, Simulador
from scripts.fabrica.test_fluxos_dos_agentes import jobs
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/repo"
URL = "https://api.github.com/repos/" + REPO
CORPO = "## Destination\nTeste.\n\n## Decisions so far\n\n- Zelo.\n\n## Out of scope\nNada."
ENV = {"FABRICA_AGENTES": "ligada", "FABRICA_MAPA": "ligada"}


def issue(n, *marcas):
    return dict(
        number=n,
        state="open",
        url=f"{URL}/issues/{n}",
        repository_url=URL,
        body=CORPO,
        comments=0,
        issue_dependencies_summary={"blocked_by": 0},
        assignees=[],
        labels=[{"name": marca} for marca in marcas],
    )


class GitHub(Simulador):
    def __init__(self):
        super().__init__(REPO, {})
        self.ramos = set()
        self.bloqueios = {}
        self.pico = 0

    def mapa(self, n=1, autorizado=True):
        pai = issue(n, "wayfinder:map")
        if autorizado:
            pai["labels"].append({"name": passo.MAPA})
        pai["sub_issues_summary"] = {"total": 0}
        self.recursos[f"issues/{n}"] = pai
        self.recursos[f"issues/{n}/sub_issues"] = []
        return pai

    def filha(self, n, tipo="research", pai=1):
        item = issue(n, "wayfinder:" + tipo)
        item["parent_issue_url"] = f"{URL}/issues/{pai}"
        self.recursos[f"issues/{pai}/sub_issues"].append(item)
        self.recursos[f"issues/{pai}"]["sub_issues_summary"]["total"] += 1
        self.recursos[f"issues/{n}"] = item
        for nome in ("comments", "events"):
            self.recursos[f"issues/{n}/{nome}"] = []
        return item

    def responder(self, n, tipo="research", autor=7):
        texto = f"Descoberta.\nSegunda linha.\n\nhttps://github.com/{REPO}/tree/etapa/{n} (ETAPA.md).\n\nAprendizado: nenhuma"
        if tipo == "prototype":
            texto = etapa.resposta(
                dict(kind=tipo, comment="Escolha."), f"https://github.com/{REPO}/blob/etapa/{n}/prototipo.html"
            )
        self.recursos[f"issues/{n}/comments"].append(dict(id=88, user={"id": autor}, body=texto))
        self.recursos[f"issues/{n}"]["comments"] += 1

    def perguntar(self, n):
        texto = "<!-- entrevista grilling 1 grilling -->\n## Rodada 1"
        self.recursos[f"issues/{n}/comments"].append(dict(id=89, user={"id": 7}, body=texto))
        self.recursos[f"issues/{n}"]["comments"] += 1

    def abertas(self, marca):
        return {
            item["number"]: self._ler(rota)
            for rota, item in self.recursos.items()
            if isinstance(item, dict) and item["state"] == "open" and marca in fila.etiquetas(item)
        }

    def _pela_api(self, metodo, rota, corpo):
        if metodo == "PATCH":
            self.recursos[rota].update(corpo)
        elif rota.endswith("/labels"):
            item = self.recursos[rota.removesuffix("/labels")]
            item["labels"].append({"name": corpo["labels"][0]})
            self.pico = max(self.pico, len({n for m in passo.RESERVAS for n in self.abertas(m)}))
        else:
            super()._pela_api(metodo, rota, corpo)
            self.recursos[rota][-1]["user"] = {"id": 7}
            self.recursos[rota.removesuffix("/comments")]["comments"] += 1


class Mapa(unittest.TestCase):
    def setUp(self):
        self.api = api = GitHub()
        self.enterContext(patch.object(passo, "Cliente", return_value=api))
        self.enterContext(patch.object(fila, "issues_com", side_effect=lambda _, m: api.abertas(m)))
        self.enterContext(patch.object(entrada, "gh", return_value={"id": 7}))
        self.enterContext(patch.object(entrada, "entregue", side_effect=lambda _, n: n in api.ramos))
        self.enterContext(
            patch.object(entrada, "paginas", side_effect=lambda rota: api.bloqueios.get(rota.split("/")[4], []))
        )

    def test_pede_medicao_com_a_etiqueta_propria(self):
        self.api.mapa()
        self.api.filha(2, "benchmark")
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:benchmark")), [2])

    def test_antigos_e_novos_so_com_etiqueta_e_dois_interruptores(self):
        for n in range(1, 16):
            self.api.mapa(n, False)
            self.api.filha(n + 20, pai=n)
            self.api.filha(n + 40, "prototype", n)
        passo.andar(ENV)
        passo.andar(ENV)
        pai = self.api.recursos["issues/8"]
        pai["labels"].append({"name": passo.MAPA})
        for chave in ENV:
            passo.andar({**ENV, chave: ""})
        self.assertFalse(self.api.efeitos)
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:research")), [28])
        self.assertEqual(list(self.api.abertas("agent:prototype")), [48])
        pai["labels"].pop()
        self.api.filha(70, pai=8)
        passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="3"))
        self.assertEqual(len(self.api.efeitos), 2)

    def test_so_a_entrada_do_modulo_dispara_a_rodada(self):
        self.api.mapa()
        self.api.filha(2)
        with (
            patch.dict(os.environ, ENV, FABRICA_MAPA_VAGAS="1"),
            patch.dict(sys.modules),
            patch("scripts.freios.github_api.Cliente", return_value=self.api),
        ):
            del sys.modules[passo.__name__]
            runpy.run_module(passo.__name__)
            runpy.run_path(passo.__file__)
            self.assertFalse(self.api.efeitos)
            runpy.run_module(passo.__name__, run_name="__main__")
        self.assertIn(2, self.api.abertas("agent:research"))

    def test_interruptor_desconhecido_nao_autoriza(self):
        self.api.mapa()
        self.api.filha(2)
        for chave in ENV:
            with self.subTest(chave=chave):
                passo.andar({**ENV, chave: "sim"})
                self.assertFalse(self.api.efeitos)

    def test_sem_vaga_nem_planeja_mesmo_acima_do_teto(self):
        self.api.mapa()
        self.api.filha(2, "grilling")
        self.api.recursos["issues/3"] = issue(3, estado.ATIVA)
        for teto in ("1", "0"):
            with self.subTest(teto=teto):
                passo.andar(dict(ENV, FABRICA_MAPA_VAGAS=teto))
                self.assertFalse(self.api.efeitos)

    def test_vaga_so_e_gasta_com_reserva_efetiva(self):
        for alvo in ("filha", "pai", "bloqueio"):
            with self.subTest(alvo=alvo):
                self.api.efeitos.clear()
                self.api.bloqueios.clear()
                self.api.mapa()
                self.api.filha(2)
                self.api.mapa(3)
                self.api.filha(4, pai=3)
                self.api.filha(5, "grilling", pai=3)
                self.api.perguntar(5)
                if alvo == "pai":
                    self.api.trocar_depois("issues/1", lambda r: r["issues/1"].update(body=""))
                elif alvo == "filha":
                    self.api.trocar_depois("issues/2", lambda r: r["issues/2"].update(state="closed"))
                else:
                    self.api.trocar_depois("issues/4", lambda r: self.api.bloqueios.update({"2": [issue(9)]}))
                passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="1"))
                self.assertEqual([e[1] for e in self.api.efeitos], ["issues/4/labels", "issues/5/comments"])

    def test_mapa_sem_permissao_nao_interrompe_o_seguinte(self):
        self.api.mapa()["labels"].pop(0)
        self.api.filha(2)
        self.api.mapa(3)["labels"].append({"name": "categoria"})
        self.api.filha(4, pai=3)
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:research")), [4])

    def test_mapa_fechado_entre_plano_e_escrita(self):
        self.api.mapa()
        self.api.filha(2)
        self.api.trocar_depois("issues/1", lambda r: r["issues/1"].update(state="closed"))
        passo.andar(ENV)
        self.assertFalse(self.api.efeitos)

    def test_lista_de_filhas_nao_autoriza_outro_repositorio_ou_outro_pai(self):
        self.api.mapa(5)
        for n, repo in ((2, "a"), (3, "z")):
            filha = self.api.filha(n, pai=5)
            self.api.recursos["issues/5/sub_issues"][-1] = dict(
                filha, repository_url=f"https://api.github.com/repos/dono/{repo}"
            )
        for n, pai in ((6, 1), (7, 9)):
            self.api.filha(n, pai=5)["parent_issue_url"] = f"{URL}/issues/{pai}"
        self.api.filha(8, pai=5)
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:research")), [8])

    def test_filha_fechada_na_lista_ou_na_releitura_nao_e_despachada(self):
        self.api.mapa()
        primeira = self.api.filha(2)
        self.api.recursos["issues/1/sub_issues"][0] = dict(primeira, state="closed")
        segunda = self.api.filha(3)
        self.api.recursos["issues/3"] = dict(segunda, state="closed")
        self.api.filha(4)
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:research")), [4])
        self.assertEqual(len(self.api.efeitos), 1)

    def test_so_uma_etapa_e_sem_reserva_pode_avancar(self):
        self.api.mapa()
        self.api.filha(2)["labels"] = []
        self.api.filha(3)["labels"].append(dict(name=passo.PROTOTIPO))
        for n, etiqueta in enumerate(("agent:research", "agent:explore-queued", estado.ATIVA), 4):
            self.api.filha(n, "grilling")["labels"].append(dict(name=etiqueta))
        passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="6"))
        self.assertFalse(self.api.efeitos)

    def test_so_o_evento_de_reserva_impede_novo_pedido(self):
        self.api.mapa()
        self.api.filha(2)
        self.api.recursos["issues/2/events"] = [
            dict(event="assigned"),
            dict(event="labeled", label=dict(name="outra")),
            dict(event="renamed"),
        ]
        passo.andar(ENV)
        self.assertIn(2, self.api.abertas("agent:research"))

    def test_lista_menor_ou_maior_que_o_anunciado_aborta_antes_da_escrita(self):
        pai = self.api.mapa()
        filha = self.api.filha(2)
        self.api.responder(2)
        for campo in (pai["sub_issues_summary"], filha):
            chave = "total" if campo is not filha else "comments"
            for total in (0, 2):
                with self.subTest(chave=chave, total=total), self.assertRaises(ErroDoGitHub):
                    campo[chave] = total
                    passo.andar(ENV)
            campo[chave] = 1
        self.assertFalse(self.api.efeitos)

    def test_so_resposta_com_resumo_e_aprendizado_do_autor_fecha(self):
        self.api.mapa()
        for n in (2, 3, 4):
            self.api.filha(n)
            self.api.ramos.add(n)
            self.api.responder(n, autor=6 if n == 4 else 7)
        sem_resumo = self.api.recursos["issues/2/comments"][0]
        sem_resumo["body"] = sem_resumo["body"].replace("Descoberta.\nSegunda linha.", " ")
        incompleto = self.api.recursos["issues/3/comments"][0]
        incompleto["body"] = incompleto["body"].partition("Aprendizado:")[0]
        passo.andar(ENV)
        self.assertFalse(self.api.efeitos)

    def test_resumo_no_mapa_cabe_em_240_caracteres(self):
        mapa = self.api.mapa()
        self.api.filha(2)
        self.api.responder(2)
        resposta = self.api.recursos["issues/2/comments"][0]
        resposta["body"] = resposta["body"].replace("Descoberta.", "x" * 250)
        passo.andar(ENV)
        self.assertIn("- " + "x" * 240 + " [Resposta]", mapa["body"])

    def test_decisao_sem_secao_nao_confirma_fechamento(self):
        mapa = self.api.mapa()
        mapa["body"] = "Sem seção"
        filha = self.api.filha(2)
        self.api.responder(2)
        acao = passo.proximo(self.api, filha, 7)
        self.assertFalse(passo.aplicar(self.api, mapa, filha, acao))
        self.assertFalse(self.api.efeitos)

    def test_concorrencia_serializada_pela_reserva_do_workflow(self):
        fluxo, partes = jobs("promote-queued")
        self.assertEqual(fluxo.count("- cron:"), 1)
        job = partes["etapas"]
        self.assertIn("group: fabrica-reserva-etapa", job)
        self.assertIn("cancel-in-progress: false", job)
        self.assertIn("vars.FABRICA_MAPA == 'ligada'", job)
        self.assertIn("python3 -m scripts.fabrica.passo_do_mapa", job)
        trava = threading.Lock()

        def evento(_):
            with trava:
                passo.andar(ENV)

        for n in range(1, 5):
            self.api.mapa(n)
            self.api.filha(10 + n, pai=n)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(evento, range(8)))
        self.assertEqual((self.api.pico, len(self.api.efeitos)), (2, 2))

    def test_entrevista_e_prototipo_avisam_uma_vez_sem_tomar_vaga_nem_fechar(self):
        self.api.mapa()
        self.api.filha(2, "grilling")
        self.api.perguntar(2)
        self.api.filha(3, "prototype")["labels"].append({"name": estado.PESSOA})
        self.api.responder(3, "prototype")
        self.api.filha(4, "task")
        self.api.filha(5)
        self.api.filha(6, "prototype")
        passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="1"))
        self.assertIn(5, self.api.abertas("agent:research"))
        for _ in range(2):
            passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="3"))
        self.assertEqual(len(self.api.efeitos), 4)
        for n, assunto in ((2, "a entrevista"), (3, "o protótipo")):
            texto = self.api.recursos[f"issues/{n}/comments"][-1]["body"]
            self.assertIn(f"@dono, {assunto} aguarda sua resposta.", texto)
            self.assertEqual(self.api.recursos[f"issues/{n}"]["state"], "open")
        self.assertIn(5, self.api.abertas("agent:research"))
        self.assertIn(6, self.api.abertas("agent:prototype"))

    def test_mapa_abre_a_primeira_rodada_dentro_do_limite_de_vagas(self):
        self.api.mapa()
        self.api.filha(2, "grilling")
        self.api.filha(3)
        um = dict(ENV, FABRICA_MAPA_VAGAS="1")
        for _ in range(2):
            passo.andar(um)
        self.assertIn(2, self.api.abertas("agent:grilling"))
        self.assertEqual(len(self.api.efeitos), 1)
        self.api.perguntar(2)
        passo.andar(um)
        self.assertIn(3, self.api.abertas("agent:research"))
        self.assertIn("a entrevista aguarda", self.api.recursos["issues/2/comments"][-1]["body"])

    def test_entrevista_que_falhou_libera_a_vaga_sem_redisparar(self):
        self.api.mapa()
        self.api.filha(2, "grilling")["labels"] += [{"name": "agent:grilling"}, {"name": estado.BLOQUEIO}]
        self.api.filha(3)
        passo.andar(dict(ENV, FABRICA_MAPA_VAGAS="1"))
        self.assertIn(3, self.api.abertas("agent:research"))
        self.assertEqual(len(self.api.efeitos), 1)

    def test_corte_apos_etiqueta_edicao_e_retirada_nao_redisparam(self):
        self.api.mapa()
        filha = self.api.filha(2)
        self.api.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            passo.andar(ENV)
        filha["body"] += "!"
        passo.andar(ENV)
        self.api.recursos["issues/2/events"].append(dict(event="labeled", label=filha["labels"].pop()))
        passo.andar(ENV)
        self.assertEqual(len(self.api.efeitos), 1)

    def test_sem_secao_unica_ou_com_bloqueio_omitido_na_lista(self):
        pai = self.api.mapa()
        self.api.filha(2)
        self.api.responder(2)
        self.api.filha(3)["issue_dependencies_summary"]["blocked_by"] = 1
        for corpo in ("## Destination", CORPO + "\n## Decisions so far"):
            pai["body"] = corpo
            passo.andar(ENV)
        self.assertFalse(self.api.efeitos)

    def test_pesquisa_grava_antes_de_fechar_mesmo_com_corte(self):
        pai = self.api.mapa()
        filha = self.api.filha(2)
        self.api.responder(2)
        self.api.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            passo.andar(ENV)
        self.assertEqual(filha["state"], "open")
        link = "https://github.com/dono/repo/issues/2#issuecomment-88"
        linha = f"- Descoberta. Segunda linha. [Resposta]({link})"
        self.assertEqual(pai["body"], CORPO.replace("- Zelo.", linha + "\n\n- Zelo."))
        passo.andar(ENV)
        passo.andar(ENV)
        self.assertEqual(filha["state_reason"], "completed")
        self.assertEqual([efeito[1] for efeito in self.api.efeitos], ["issues/1", "issues/2"])

    def test_mapa_mudou_ou_perdeu_autorizacao_antes_da_escrita(self):
        pai = self.api.mapa()
        self.api.filha(2)
        self.api.responder(2)
        self.api.trocar_depois("issues/1", lambda r: pai.update(body=CORPO + "!"))
        passo.andar(ENV)
        self.api.trocar_depois("issues/1", lambda r: pai["labels"].pop())
        passo.andar(ENV)
        self.assertFalse(self.api.efeitos)

    def test_bloqueios_estados_ramo_e_resultado_de_terceiro(self):
        self.api.mapa()
        for n, marca in enumerate((estado.BLOQUEIO, estado.PESSOA, "agent:research-queued"), 2):
            self.api.filha(n)["labels"].append({"name": marca})
        self.api.filha(5)["assignees"] = [{"login": "outra"}]
        self.api.filha(6)
        self.api.ramos.add(6)
        self.api.filha(7)
        self.api.responder(7, autor=99)
        self.api.filha(8)
        self.api.bloqueios["8"] = [{"number": 5, "state": "open"}]
        passo.andar(ENV)
        self.assertFalse(self.api.efeitos)
        self.api.bloqueios["8"][0].update(state="closed", state_reason="completed")
        passo.andar(ENV)
        self.assertEqual(list(self.api.abertas("agent:research")), [8])

    def test_fila_cheia_conta_issues_distintas_e_api_incompleta_nao_escreve(self):
        pai = self.api.mapa()
        self.api.filha(2)
        self.api.filha(3)
        self.api.recursos["issues/4"] = issue(4, estado.ATIVA, "agent:research")
        self.api.recursos["issues/5"] = issue(5, "agent:explore")
        passo.andar(ENV)
        self.api.recursos["issues/5"]["state"] = "closed"
        pai["sub_issues_summary"]["total"] += 1
        with self.assertRaises(ErroDoGitHub):
            passo.andar(ENV)
        pai["sub_issues_summary"]["total"] -= 1
        self.api.trocar_depois("issues/3", ErroDoGitHub("falha"))
        with self.assertRaises(ErroDoGitHub):
            passo.andar(ENV)
        self.assertFalse(self.api.efeitos)
        passo.andar(ENV)
        self.assertEqual(len(self.api.efeitos), 1)


class ResumoComReferenciaDeFora(unittest.TestCase):
    def test_link_externo_ou_numero_de_fora_ainda_conta_como_decisao(self):
        url = "https://github.com/dono/projeto/issues/3#issuecomment-9"
        linha = f"- Ver https://exemplo.org/x e #99. [Resposta]({url})"
        dados = dict(
            mapa=dict(numero=2, body="## Decisions so far\n\n" + linha, comentarios=[]),
            filhas=[dict(numero=3, titulo="Pesquisa", comentarios=[dict(origem=url)])],
        )
        decisoes, abertas = spec_do_mapa.decisoes_do_mapa("dono/projeto", dados, set())
        self.assertEqual(([linha[2:]], []), (decisoes, abertas))
        dados["mapa"]["body"] = "## Decisions so far\n\n- Ver #99 sem origem"
        self.assertEqual(2, len(spec_do_mapa.decisoes_do_mapa("dono/projeto", dados, set())[1]))
