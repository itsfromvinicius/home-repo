import itertools
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import divisao, escopo_spec, fila, tickets
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.simulador import ROBO, Interrompido, Simulador

SPEC = """Saiu do mapa [A](https://github.com/dono/repo/issues/1).

## Problema

Não sei se respondi.

## Solução

Ver decisões e respostas.

## Histórias de usuário

1. Como dona quero responder no celular para decidir.
2. Como dona quero ver o histórico para conferir.

## Decisões de implementação

- Pular não vota (#1).

## Decisões de teste

- Conferir o histórico (#1).

## Fora do escopo

- Ativar.

## Perguntas em aberto

- Como retomar?

<!-- spec-do-mapa:1 -->
"""
PLANO = [
    dict(
        titulo="Votar", entrega="Posso responder no celular.", criterios=["Um voto salvo."], historias=[1], depende=[]
    ),
    dict(titulo="Histórico", entrega="Vejo respostas.", criterios=["O voto aparece."], historias=[2], depende=[1]),
]
DONO = {"login": "dono", "id": 42}
LISTA = "issues?state=all&per_page=100&page=1"
PAI = "issues/2"
COMENTARIOS = PAI + "/comments"
FILHAS = PAI + "/sub_issues"
BLOQUEIOS = "issues/4/dependencies/blocked_by"
ETIQUETA = PAI + "/labels/agent%3Aimplement-spec"


class GitHub(Simulador):
    def __init__(self, corpo=SPEC):
        spec = {
            "number": 2,
            "title": "Spec: Responder",
            "body": corpo,
            "user": DONO,
            "labels": [{"name": divisao.ETIQUETA}],
        }
        recursos = {
            PAI: spec,
            "edicao": {"createdAt": "2025-01-01T00:00:00Z", "lastEditedAt": None, "timelineItems": {"nodes": []}},
            COMENTARIOS: [],
            FILHAS: [],
            LISTA: [spec],
            "issues/3/dependencies/blocked_by": [],
            BLOQUEIOS: [],
            "issues/4/comments": [],
        }
        recursos["collaborators/dono/permission"] = {"user": DONO, "permission": "admin"}
        recursos["issues?state=all&sort=updated&direction=desc&per_page=100&page=1"] = recursos[LISTA]
        super().__init__("dono/repo", recursos)

    def graphql(self, consulta, variaveis):
        nodes = [{"id": n, "lastEditedAt": self.recursos.get(n)} for n in variaveis.get("ids", [])]
        return {"repository": {"issue": self._ler("edicao")}, "nodes": nodes}

    def _pela_api(self, metodo, rota, corpo):
        if metodo == "POST" and rota == "issues":
            numero = len(self.recursos[LISTA]) + 2
            nova = dict(number=numero, id=numero * 10, user=DONO, state="open", **corpo)
            self.recursos[LISTA].insert(0, nova)
            self.recursos[f"issues/{numero}"] = nova
            return nova
        if metodo == "POST" and (rota == FILHAS or rota.endswith("/dependencies/blocked_by")):
            chave = "sub_issue_id" if rota == FILHAS else "issue_id"
            item = next(i for i in self.recursos[LISTA] if i["id"] == corpo[chave])
            if rota == FILHAS:
                item["parent_issue_url"] = f"https://api.github.com/repos/{self.repositorio}/{PAI}"
            self.recursos[rota].append(item)
            return
        if metodo == "DELETE" and rota == PAI + "/labels/agent%3Aimplement-spec":
            self.recursos[PAI]["labels"] = []
            return
        super()._pela_api(metodo, rota, corpo)
        self.recursos[rota][-1]["user"] = DONO

    def confirmar(self, autor=DONO):
        texto = escopo_spec.confirmacao(self.recursos[PAI])
        data = "2026-01-01T00:00:00Z"
        self.recursos[COMENTARIOS].append(
            {
                "id": 100,
                "node_id": f"c{len(self.recursos[COMENTARIOS])}",
                "body": texto,
                "user": autor,
                "created_at": data,
                "updated_at": data,
            }
        )

    def dividir(self, plano=PLANO):
        divisao.dividir(self, (2, divisao.versao(self.recursos[PAI]), DONO), plano)

    def conferir(self, caso):
        caso.assertEqual(len(self.recursos[LISTA]), 3)
        caso.assertEqual([i["number"] for i in self.recursos[FILHAS]], [3, 4])
        caso.assertEqual([i["number"] for i in self.recursos[BLOQUEIOS]], [3])
        for i in self.recursos[FILHAS]:
            caso.assertFalse(i.get("labels"))
            caso.assertNotIn("Pular não vota", i["body"])
            caso.assertNotIn("Como retomar?", i["body"])
            caso.assertIn("## Pai\n\nSpec: Responder #2", i["body"])
            caso.assertIn("## Critérios de aceite\n\n- [ ] ", i["body"])
        plano = self.recursos[COMENTARIOS]
        [lista] = [c["body"] for c in plano if c["body"].startswith(divisao.PLANO)]
        caso.assertIn("1. **Votar** · Bloqueado por: nenhuma. Posso responder no celular.", lista)
        caso.assertIn("2. **Histórico** · Bloqueado por: 1. Vejo respostas.", lista)


class Divisao(unittest.TestCase):
    def fluxo(self, gh, plano=PLANO, estado="ligada", mudar=False):
        evento = {"action": "labeled", "label": {"name": divisao.ETIQUETA}, "issue": gh.recursos[PAI], "sender": DONO}
        with tempfile.TemporaryDirectory() as pasta, patch.object(tickets.entrada, "execucoes_de_hoje", return_value=1):
            arquivo = Path(pasta, "evento.json")
            arquivo.write_text(json.dumps(evento), encoding="utf-8")
            env = {
                "GITHUB_EVENT_PATH": str(arquivo),
                "RUNNER_TEMP": pasta,
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_RUN_ID": "789",
                "GITHUB_REPOSITORY": gh.repositorio,
                "GITHUB_OUTPUT": str(Path(pasta, "saida")),
                "FABRICA_AGENTES": estado,
                "FABRICA_DIVISAO": "ligada",
            }
            tickets.rodar(env, gh, "preparar")
            pedido = Path(pasta, "pedido.txt")
            if pedido.exists():
                skill = Path(".agents/skills/to-tickets/SKILL.md").read_text(encoding="utf-8")
                texto = pedido.read_text(encoding="utf-8")
                self.assertTrue(texto.startswith(skill))
                self.assertNotIn("comentário externo", texto)
                Path(pasta, "resposta.json").write_text(json.dumps(plano), encoding="utf-8")
            if mudar:
                gh.recursos[PAI]["body"] += "!"
            tickets.rodar(env, gh, "publicar")
            self.assertFalse(gh.recursos[PAI]["labels"])
            return pedido.exists()

    def test_evento_pede_confirmacao_sem_modelo_e_so_depois_divide(self):
        gh = GitHub()
        self.assertFalse(self.fluxo(gh))
        pedido = gh.recursos[COMENTARIOS][-1]["body"]
        self.assertIn(f"```text\n{escopo_spec.confirmacao(gh.recursos[PAI])}\n```", pedido)
        self.assertIn("Como dona quero responder no celular", pedido)
        self.assertIn("sem iniciar", pedido)
        gh.recursos[PAI]["labels"] = [{"name": divisao.ETIQUETA}]
        gh.confirmar()
        gh.recursos[COMENTARIOS].append({"id": 123, "body": "comentário externo", "user": ROBO})
        self.assertTrue(self.fluxo(gh))
        gh.conferir(self)
        gh.recursos[PAI]["labels"] = [{"name": divisao.ETIQUETA}]
        self.assertFalse(self.fluxo(gh))
        gh.conferir(self)

    def test_pedido_so_com_o_contexto_fornecido(self):
        gh = GitHub()
        gh.confirmar()
        with tempfile.TemporaryDirectory() as pasta, patch.object(tickets.entrada, "execucoes_de_hoje", return_value=1):
            env = {
                "RUNNER_TEMP": pasta,
                "GITHUB_REPOSITORY": gh.repositorio,
                "GITHUB_OUTPUT": str(Path(pasta, "saida")),
            }
            tickets.preparar(env, gh.recursos[PAI], gh.recursos[COMENTARIOS])
            texto = Path(pasta, "pedido.txt").read_text(encoding="utf-8")
        skill = Path(".agents/skills/to-tickets/SKILL.md").read_text(encoding="utf-8")
        contrato, dados = texto.removeprefix(skill).rsplit("\n", 1)
        self.assertIn("Sem ferramentas", contrato)
        self.assertIn("Não simule consultas", contrato)
        self.assertIn("faltar contexto indispensável", contrato)
        self.assertIn("devolva []", contrato)
        self.assertIn(
            "recusa endereço completo em qualquer esquema, github.com/, link em Markdown, cerquilha seguida de "
            "número, os sinais de menor e maior e caracteres de controle",
            contrato,
        )
        self.assertNotIn("Leia GLOSSARY.md", contrato)
        self.assertEqual(
            json.loads(dados),
            {"titulo": "Spec: Responder", "spec": SPEC, "comentarios": [escopo_spec.confirmacao(gh.recursos[PAI])]},
        )

    def test_sem_contexto_avisa_na_spec_e_retira_etiqueta_sem_criar_tarefa(self):
        gh = GitHub()
        gh.confirmar()
        self.fluxo(gh, plano=[])
        self.assertEqual([(m, r) for m, r, _ in gh.efeitos], [("POST", COMENTARIOS), ("DELETE", ETIQUETA)])
        self.assertIn("falta contexto", gh.efeitos[0][2]["body"])

    def test_mudanca_durante_redacao_desligada_ou_divisao_incompleta(self):
        for args, trecho in [
            ({"mudar": True}, "mudou"),
            ({"estado": ""}, "desligada"),
            ({"plano": PLANO[:1]}, "Faltou (2)"),
            ({"plano": {"tarefas": PLANO}}, "Pode rever a divisão?"),
        ]:
            gh = GitHub()
            gh.confirmar()
            self.fluxo(gh, **args)
            self.assertIn(trecho, gh.recursos[COMENTARIOS][-1]["body"])
            self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_spec_do_actions_exige_id_marcador_e_link_do_mesmo_mapa(self):
        bot = {**ROBO, "id": 41898282}
        gh = GitHub()
        gh.recursos[PAI]["user"] = bot
        gh.confirmar()
        gh.dividir()
        gh.conferir(self)
        for corpo, usuario in [
            (SPEC, ROBO),
            (SPEC.replace("issues/1", "issues/9"), bot),
            (SPEC.split("<!--")[0], bot),
            ("Avulso", bot),
        ]:
            gh = GitHub(corpo)
            gh.recursos[PAI]["user"] = usuario
            gh.confirmar()
            with self.assertRaises(Recusa):
                gh.dividir()
            self.assertFalse(gh.efeitos)

    def test_filha_de_mapa_passa_mas_de_spec_nao(self):
        for etiqueta in ("wayfinder:map", "spec"):
            gh = GitHub()
            gh.recursos[PAI]["parent_issue_url"] = "https://api.github.com/repos/dono/repo/issues/1"
            gh.recursos["issues/1"] = {"labels": [{"name": etiqueta}]}
            gh.confirmar()
            if etiqueta == "wayfinder:map":
                gh.dividir()
                gh.conferir(self)
            else:
                with self.assertRaisesRegex(Recusa, "mapa"):
                    gh.dividir()
                self.assertFalse(gh.efeitos)

    def test_filha_anterior_sem_plano_recusa_antes_do_modelo(self):
        gh = GitHub()
        gh.recursos[FILHAS] = [{"number": 42}]
        gh.confirmar()
        self.assertFalse(self.fluxo(gh))
        self.assertIn("já tem tarefas", gh.recursos[COMENTARIOS][-1]["body"])
        self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_corte_depois_de_cada_gravacao_e_repeticao(self):
        gh = GitHub()
        gh.confirmar()
        for _ in range(7):
            gh.interromper_apos_gravar()
            with self.assertRaises(Interrompido):
                gh.dividir()
        gh.dividir()
        gh.conferir(self)
        self.assertEqual(len(gh.efeitos), 7)

    def test_duas_execucoes(self):
        gh = GitHub()
        gh.confirmar()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(gh.dividir, (PLANO, PLANO)))
        gh.conferir(self)
        fluxo = Path(__file__).resolve().parents[2] / ".github/workflows/agent-tickets.yml"
        texto = fluxo.read_text(encoding="utf-8")
        self.assertIn("format('tickets-{0}', github.event.issue.number)", texto)
        self.assertIn("cancel-in-progress: false", texto)
        modelo = texto.split("\n  modelo:")[1].split("\n  publicar:")[0]
        self.assertNotIn("FACTORY_PAT", modelo)
        self.assertNotIn("blindar.sh", modelo)
        self.assertIn("working-directory: ${{ runner.temp }}", modelo)
        self.assertIn(
            "run: claude -p --model claude-opus-5-6 --tools '' --strict-mcp-config"
            " --no-session-persistence < pedido.txt > resposta.json\n",
            modelo,
        )

    def test_nao_publica_sem_dono_ou_com_mudanca(self):
        gh = GitHub()
        gh.confirmar(ROBO)
        with self.assertRaises(Recusa):
            gh.dividir()
        gh.confirmar()
        gh.trocar_depois(PAI, lambda r: r[PAI].update(body=SPEC + "mudou"))
        with self.assertRaises(Recusa):
            gh.dividir()
        self.assertFalse(gh.efeitos)

    def test_dependencias_no_corpo_publicado(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir()
        for numero, texto in ((3, "Nenhuma."), (4, "#3")):
            corpo = gh.recursos[f"issues/{numero}"]["body"]
            self.assertIn(f"## Bloqueado por\n\n{texto}\n\n<!-- tarefa-da-spec:", corpo)

    def test_corpo_grande_demais_recusa_antes_de_criar_a_filha(self):
        gh = GitHub()
        gh.confirmar()
        with self.assertRaisesRegex(Recusa, "não cabe numa issue"):
            gh.dividir([dict(PLANO[0], criterios=["x" * 65536]), PLANO[1]])
        self.assertFalse(any(rota == "issues" for _, rota, _ in gh.efeitos))

    def test_titulo_entrega_e_aceite_proprios(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir([dict(PLANO[0], historias=[1, 2])])
        filha = gh.recursos["issues/3"]
        self.assertEqual(filha["title"], "#2 · 1: Votar")
        self.assertIn("## O que construir\n\nPosso responder no celular.", filha["body"])
        self.assertIn("- [ ] Um voto salvo.", filha["body"])

    def test_historia_compartilhada_em_duas_entregas(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir([PLANO[0], dict(PLANO[1], historias=[1, 2])])
        gh.conferir(self)
        self.assertIn("Histórias: 1, 2", gh.recursos["issues/4"]["body"])

    def test_entrega_duplicada_para_antes_de_gravar_plano_ou_tarefa(self):
        gh = GitHub()
        gh.confirmar()
        with self.assertRaisesRegex(Recusa, "repete a entrega da fatia 1"):
            gh.dividir([PLANO[0], dict(PLANO[0]), PLANO[1]])
        self.assertFalse(gh.efeitos)

    def test_recusa_omissao_troca_e_ciclo(self):
        for plano in (
            PLANO[:1],
            [dict(PLANO[0], texto="outra coisa"), PLANO[1]],
            [dict(PLANO[0], depende=[2]), PLANO[1]],
            [PLANO[0]] * 2,
        ):
            gh = GitHub()
            gh.confirmar()
            with self.assertRaises(Recusa):
                gh.dividir(plano)
            self.assertFalse(gh.efeitos)

    def test_todas_ordens_com_confirmacao_edicao_e_repeticao(self):
        for ordem in set(itertools.permutations("CCEDD")):
            self.conferir_ordem(ordem)

    def conferir_ordem(self, ordem):
        gh = GitHub()
        atual, confirmada, publicada = 0, None, None
        for evento in ordem:
            if evento == "C":
                gh.confirmar()
                confirmada = atual
            elif evento == "E":
                gh.recursos[PAI]["body"] = SPEC.replace("celular", "tablet")
                atual += 1
            elif publicada is None and atual == confirmada:
                gh.dividir()
                publicada = atual
            else:
                try:
                    gh.dividir()
                except Recusa:
                    pass
            self.assertEqual(len(gh.recursos[LISTA]), 1 if publicada is None else 3, ordem)

    def test_nao_libera_tarefa_alterada_ou_confirmacao_removida(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir()
        corpo = gh.recursos["issues/3"]["body"]
        self.assertTrue(divisao.livre(gh, corpo, 3))
        self.assertFalse(divisao.livre(gh, corpo.replace("responder", "excluir"), 3))
        gh.recursos[COMENTARIOS].pop(0)
        self.assertFalse(divisao.livre(gh, corpo, 3))

    def test_ultima_tarefa_grande_demais_nao_deixa_plano(self):
        gh = GitHub()
        gh.confirmar()
        with self.assertRaisesRegex(Recusa, "não cabe"):
            gh.dividir([PLANO[0], dict(PLANO[1], criterios=["x"] * 10000)])
        self.assertFalse(gh.efeitos)
        gh.dividir()
        gh.conferir(self)

    def test_refs_nao_prova_a_cadeia_mas_libera_depois_da_mescla(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir()
        item = gh.recursos["issues/3"]
        item.update(state="closed", state_reason="completed", closed_at="2026-12-30T09:54:43Z")
        gh.recursos["issues/3/events"] = [{"event": "closed", "commit_id": None}]
        ref = {"number": 9, "pull_request": {"url": "https://api.github.com/repos/dono/repo/pulls/9"}}
        gh.recursos["issues/3/timeline"] = [{"event": "cross-referenced", "source": {"issue": ref}}]
        pr = {
            "merged_at": None,
            "head": {"repo": {"full_name": gh.repositorio}, "ref": "agent/issue-3-99"},
            "base": {"repo": {"full_name": gh.repositorio}, "ref": "main"},
            "body": "Refs #3\n\nBuilt unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        gh.recursos["pulls/9"] = pr
        self.assertIsNone(divisao.prova_da_pr(gh, item))
        pr["merged_at"] = "2026-12-30T09:54:43Z"
        with patch.object(
            gh,
            "graphql",
            side_effect=lambda q, v: (
                {
                    "repository": {
                        "issue": {"timelineItems": {"nodes": [{"createdAt": "2026-12-30T09:54:44Z", "closer": None}]}}
                    }
                }
                if "ClosedEvent" in q
                else GitHub.graphql(gh, q, v)
            ),
        ):
            self.assertTrue(divisao.livre(gh, gh.recursos["issues/4"]["body"], 4))

    def test_fechada_sem_mescla_nao_libera(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir()
        item = gh.recursos["issues/4"]
        pedido = fila.Pedido(4, "", frozenset(), item["body"])
        anterior = gh.recursos["issues/3"]
        anterior.update(state="closed", state_reason="completed")
        gh.recursos["issues/3/events"] = [{"event": "closed", "commit_id": None}]
        gh.recursos["issues/3/timeline"] = []
        self.assertFalse(fila.livres(gh, [pedido], 1))
        self.assertFalse(divisao.livre(gh, pedido.corpo, 4))
        gh.recursos[BLOQUEIOS] = []
        self.assertFalse(divisao.livre(gh, pedido.corpo, 4))
