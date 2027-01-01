import json
import re
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest import mock

import yaml

from scripts.fabrica import disparo, entrada, paradas, pedido_da_pr, rodadas, sino
from scripts.freios.execucao_da_pr import da_proposta, titulo
from scripts.freios.github_api import ErroDoGitHub

FLUXOS = Path(__file__).resolve().parents[2] / ".github/workflows"
REPO = "dono/repo"
HEAD, OUTRO, PRINCIPAL = "a" * 40, "b" * 40, "c" * 40
RAMO = "pi/teste"
PEDIDA, INICIO = "2026-01-02T00:00:00Z", "2026-01-02T00:01:00Z"


def proposta(marca="agent:review", **mudancas):
    pr = {
        "number": 12,
        "state": "open",
        "draft": False,
        "created_at": "2026-01-01T00:00:00Z",
        "user": {"login": "dono", "id": 1},
        "labels": [{"name": marca}],
        "head": {"ref": RAMO, "sha": HEAD, "repo": {"full_name": REPO}},
        "base": {"ref": "main", "repo": {"full_name": REPO, "default_branch": "main"}},
    }
    return {**pr, **mudancas}


def rodada(numero, marca="agent:review", head=HEAD, **mudancas):
    dados = {
        "id": numero,
        "event": "workflow_dispatch",
        "head_branch": "main",
        "head_sha": PRINCIPAL,
        "display_title": titulo(marca, 12, head),
        "status": "completed",
        "conclusion": "success",
        "created_at": INICIO,
        "pull_requests": [],
    }
    return {**dados, **mudancas}


def antiga(numero, **mudancas):
    return rodada(numero, event="pull_request", head_branch=RAMO, head_sha=HEAD, display_title="Título", **mudancas)


def etiquetada(marca="agent:review", evento="labeled", quando=PEDIDA):
    return {"event": evento, "label": {"name": marca}, "created_at": quando, "actor": {"login": "dono", "id": 1}}


class Api:
    repositorio = REPO

    def __init__(self, pr=None, antigas=(), novas=(), eventos=None):
        self.pr = pr or proposta()
        self.antigas, self.novas = list(antigas), list(novas)
        self.eventos = [etiquetada()] if eventos is None else eventos
        self.disparos = []
        self.erro = None

    def pedir(self, metodo, rota, corpo=None):
        if metodo == "POST":
            if self.erro:
                raise self.erro
            self.disparos.append((rota, corpo))
            return None
        if "/runs?" in rota:
            lote = self.novas if "event=workflow_dispatch" in rota else self.antigas
            return {"total_count": len(lote), "workflow_runs": deepcopy(lote)}
        if rota.startswith("actions/runs/"):
            return {"total_count": 1, "jobs": [{"name": "review", "conclusion": "success"}]}
        return deepcopy(self.pr)

    def todas(self, rota):
        return deepcopy([self.pr] if rota == "pulls" else self.eventos)


class Contagem(unittest.TestCase):
    def test_so_o_disparo_da_principal_com_titulo_exato_vira_rodada_da_pr(self):
        lida = da_proposta(rodada(1))
        self.assertEqual(
            ("pull_request", HEAD, 12), (lida["event"], lida["head_sha"], lida["pull_requests"][0]["number"])
        )
        for forjada in (
            rodada(1, event="pull_request"),
            rodada(1, head_branch=RAMO),
            rodada(1, display_title=f"agent:review #12 {HEAD} x"),
            rodada(1, display_title=f"agent:outra #12 {HEAD}"),
        ):
            self.assertEqual(forjada, da_proposta(forjada))

    def test_le_antigas_e_novas_sem_contar_em_dobro_nem_contar_outra_pr(self):
        alheia = rodada(4, display_title=titulo("agent:review", 120, HEAD))
        api = Api(antigas=[antiga(1)], novas=[rodada(1), rodada(2, head=OUTRO), alheia])
        self.assertEqual([1, 2], [uma["id"] for uma in rodadas.todas(api, "agent-review.yml", api.pr)])
        self.assertEqual([HEAD, OUTRO], [uma.head for uma in entrada.execucoes(api, "agent-review.yml", api.pr)])
        self.assertEqual(2, len(entrada.encerradas(api, api.pr, "agent-review.yml")))

    def test_rodada_nova_em_curso_ou_gasta_segura_o_teto_e_a_reposicao(self):
        api = Api(antigas=[antiga(1, conclusion="skipped")], novas=[rodada(2)])
        self.assertEqual(entrada.REPETIDA, entrada.teto_da_pr(api, api.pr, "agent:review", None))
        api.novas = [rodada(2, status="in_progress", conclusion=None)]
        self.assertIsNone(entrada.encerradas(api, api.pr, "agent-review.yml"))
        alvo = paradas.Alvo(api, 12, HEAD, None)
        aviso = paradas.trabalho_reservado(alvo, api.pr, {"etiquetas": {"agent:review"}}, {"agent:review"})
        self.assertEqual("revisão em curso", aviso.motivo)


class Disparo(unittest.TestCase):
    def test_dispara_uma_vez_e_o_sino_repetido_nao_soma(self):
        api = Api()
        self.assertEqual(0, disparo.varrer(api))
        rota, corpo = api.disparos[0]
        self.assertEqual("actions/workflows/agent-review.yml/dispatches", rota)
        entradas = {"numero": "12", "head": HEAD, "ramo": RAMO, "autor": "dono", "rascunho": "false"}
        self.assertEqual({"ref": "main", "inputs": entradas}, corpo)
        api.novas = [rodada(2, status="queued", conclusion=None)]
        disparo.varrer(api)
        self.assertEqual(1, len(api.disparos))

    def test_a_execucao_que_comecou_antes_da_troca_tambem_segura(self):
        api = Api(antigas=[antiga(1, status="in_progress", conclusion=None)])
        disparo.varrer(api)
        self.assertEqual([], api.disparos)
        api.antigas = [antiga(1, conclusion="skipped")]
        disparo.varrer(api)
        self.assertEqual(1, len(api.disparos))

    def test_falha_no_disparo_mantem_a_etiqueta_e_a_proxima_varredura_tenta(self):
        api = Api()
        for erro in (ErroDoGitHub("502"), TimeoutError()):
            api.erro = erro
            self.assertEqual(1, disparo.varrer(api))
        self.assertEqual(([], [{"name": "agent:review"}]), (api.disparos, api.pr["labels"]))
        api.erro = None
        self.assertEqual(0, disparo.varrer(api))
        self.assertEqual(1, len(api.disparos))

    def test_tres_disparos_sem_efeito_param_e_um_pedido_novo_recomeca(self):
        api = Api(novas=[rodada(n) for n in (1, 2)])
        disparo.varrer(api)
        self.assertEqual(1, len(api.disparos))
        api.novas.append(rodada(3))
        disparo.varrer(api)
        self.assertEqual(1, len(api.disparos))
        api.eventos.append(etiquetada(quando="2026-01-03T00:00:00Z"))
        disparo.varrer(api)
        self.assertEqual(2, len(api.disparos))

    def test_pr_de_fora_fechada_ocupada_ou_sem_pedido_nao_dispara(self):
        fora = {"ref": RAMO, "sha": HEAD, "repo": {"full_name": "fora/repo"}}
        casos = [
            proposta(head=fora),
            proposta(head={**fora, "repo": None}),
            proposta(state="closed"),
            proposta(labels=[]),
            proposta(labels=[{"name": "agent:review"}, {"name": "agent:blocked"}]),
            proposta("agent:in-progress"),
        ]
        for pr in casos:
            api = Api(pr)
            disparo.varrer(api)
            self.assertEqual([], api.disparos)
        api = Api(eventos=[etiquetada(), etiquetada(evento="unlabeled")])
        disparo.varrer(api)
        self.assertEqual([], api.disparos)

    def test_conserto_so_com_a_revisao_ligada_e_nada_com_a_variavel_vazia(self):
        for env, quantos in (
            ({"FABRICA_AMBIENTE": "", "FABRICA_REVISAO": "ligada"}, 0),
            ({"FABRICA_AMBIENTE": "fabrica", "FABRICA_REVISAO": ""}, 0),
            ({"FABRICA_AMBIENTE": "fabrica", "FABRICA_REVISAO": "ligada"}, 1),
        ):
            api = Api(proposta("agent:implement"), eventos=[etiquetada("agent:implement")])
            with mock.patch.object(disparo, "Cliente", return_value=api):
                disparo.main(env)
            self.assertEqual(quantos, len(api.disparos), env)


class Pedido(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.evento, self.saida = Path(pasta.name, "evento"), Path(pasta.name, "saida")
        self.saida.touch()
        self.env = {
            "GITHUB_EVENT_PATH": str(self.evento),
            "GITHUB_OUTPUT": str(self.saida),
            "GITHUB_REPOSITORY": REPO,
            "GH_TOKEN": "x",
        }

    def gravar(self, **trocas):
        entradas = {"numero": "12", "head": HEAD, "ramo": RAMO, "autor": "dono", "rascunho": "false", **trocas}
        dados = {"inputs": entradas, "workflow": ".github/workflows/agent-review.yml", "sender": {"id": 9}}
        self.evento.write_text(json.dumps({**dados, "repository": {"default_branch": "main"}}))

    def conferir(self, api):
        self.saida.write_text("")
        with mock.patch.object(pedido_da_pr, "Cliente", return_value=api):
            pedido_da_pr.conferir(self.env)
        return self.saida.read_text()

    def test_confere_pr_etiqueta_autor_origem_e_ponta(self):
        self.gravar()
        self.assertEqual("segue=sim\n", self.conferir(Api()))
        fora = {"ref": RAMO, "sha": HEAD, "repo": {"full_name": "fora/repo"}}
        for pr in (
            proposta(state="closed"),
            proposta(labels=[]),
            proposta("agent:in-progress"),
            proposta("agent:implement"),
            proposta(user={"login": "outro", "id": 2}),
            proposta(draft=True),
            proposta(head=fora),
            proposta(head={**fora, "repo": {"full_name": REPO}, "sha": OUTRO}),
        ):
            self.assertEqual("", self.conferir(Api(pr)))

    def test_disparo_manual_torto_para(self):
        for troca in ({"numero": "12/../1"}, {"numero": "0"}, {"head": "main"}, {"head": HEAD[:7]}):
            self.gravar(**troca)
            with self.assertRaises(SystemExit):
                self.conferir(Api())
        for troca in ({"numero": "13", "ramo": "outro"}, {"head": OUTRO}, {"autor": "robo"}):
            self.gravar(**troca)
            self.assertEqual("", self.conferir(Api()))

    def test_o_evento_montado_fixa_a_ponta_e_responde_por_quem_etiquetou(self):
        self.gravar()
        api = Api(proposta(head={"ref": RAMO, "sha": OUTRO, "repo": {"full_name": REPO}}))
        with mock.patch.object(pedido_da_pr, "Cliente", return_value=api):
            evento = pedido_da_pr.com_quem_pediu(self.env)
            self.assertEqual(
                (HEAD, "labeled", 1), (evento["pull_request"]["head"]["sha"], evento["action"], evento["sender"]["id"])
            )
            self.assertEqual({"name": "agent:review"}, evento["label"])
            api.eventos.append(etiquetada(evento="unlabeled"))
            with self.assertRaises(SystemExit):
                pedido_da_pr.com_quem_pediu(self.env)

    def test_o_evento_da_propria_pr_continua_como_veio(self):
        original = {"pull_request": proposta(), "label": {"name": "agent:review"}, "sender": {"id": 9}}
        self.evento.write_text(json.dumps(original))
        self.assertEqual(original, pedido_da_pr.com_quem_pediu(self.env))
        with self.assertRaises(SystemExit):
            self.conferir(Api())


class Sino(unittest.TestCase):
    def env(self, texto, **trocas):
        return {
            "FLUXO": sino.FLUXO,
            "TITULO": texto,
            "BRANCH": RAMO,
            "HEAD_SHA": HEAD,
            "EVENTO": "pull_request",
            **trocas,
        }

    def test_traduz_o_toque_e_confere_o_ramo_pela_api(self):
        lido = sino.traduzir(Api(), self.env(f"synchronize #12 {OUTRO} "))
        self.assertEqual(("synchronize", "12", OUTRO, ""), tuple(lido[k] for k in ("ACAO", "PR", "ANTES", "ETIQUETA")))
        self.assertEqual("needs-a-human", sino.traduzir(Api(), self.env("labeled #12 - needs-a-human"))["ETIQUETA"])
        for ruim in ("apagar #12 - ", "labeled #0 - ", "labeled #12 main x", "Título"):
            self.assertIsNone(sino.traduzir(Api(), self.env(ruim)), ruim)
        self.assertIsNone(sino.traduzir(Api(), self.env("opened #12 - ", BRANCH="outro")))
        fora = proposta(head={"ref": RAMO, "sha": HEAD, "repo": {"full_name": "fora/repo"}})
        self.assertIsNone(sino.traduzir(Api(fora), self.env("opened #12 - ")))

    def test_a_execucao_disparada_volta_ao_ramo_e_as_outras_passam_intactas(self):
        revisao = ".github/workflows/agent-review.yml"
        novo = self.env(titulo("agent:review", 12, OUTRO), FLUXO=revisao, BRANCH="main", EVENTO="workflow_dispatch")
        lido = sino.traduzir(Api(), novo)
        self.assertEqual((RAMO, OUTRO), (lido["BRANCH"], lido["HEAD_SHA"]))
        self.assertIsNone(sino.traduzir(Api(), {**novo, "BRANCH": RAMO}))
        self.assertIsNone(sino.traduzir(Api(), {**novo, "TITULO": "x"}))
        for outro in (
            {**novo, "EVENTO": "pull_request"},
            self.env("x", FLUXO=".github/workflows/freios.yml"),
            {"ACAO": "opened"},
        ):
            self.assertIs(outro, sino.traduzir(None, outro))


def vale(expressao, contexto):
    texto = re.sub(r"\s+", " ", expressao).replace("&&", " and ").replace("||", " or ")
    texto = re.sub(r"\b(github|vars|inputs|steps|secrets)((?:\.\w+)+)", lambda m: f"ler({m[0]!r})", texto)
    return bool(eval(texto, {"__builtins__": {}, "ler": lambda nome: contexto.get(nome, "")}))


def fluxo(nome):
    return yaml.safe_load((FLUXOS / f"agent-{nome}.yml").read_text(encoding="utf-8"))


class Troca(unittest.TestCase):
    ligada = {"vars.FABRICA_AGENTES": "ligada", "vars.FABRICA_REVISAO": "ligada", "github.repository": REPO}

    def test_vazia_so_o_gatilho_antigo_age_e_preenchida_so_o_novo(self):
        for nome, marca in (("review", "agent:review"), ("implement-pr", "agent:implement")):
            regra = fluxo(nome)["jobs"]["liberar"]["if"]
            velho = {
                "github.event_name": "pull_request",
                "github.event.label.name": marca,
                "github.ref": "refs/pull/12/merge",
            }
            novo = {"github.event_name": "workflow_dispatch", "github.ref": "refs/heads/main"}
            for ambiente in ("", "fabrica"):
                comum = {**self.ligada, "vars.FABRICA_AMBIENTE": ambiente}
                self.assertEqual(not ambiente, vale(regra, {**comum, **velho}), (nome, ambiente))
                self.assertEqual(bool(ambiente), vale(regra, {**comum, **novo}), (nome, ambiente))
                self.assertFalse(vale(regra, {**comum, **novo, "github.ref": "refs/heads/pi/teste"}))
                self.assertFalse(vale(regra, {**comum, **velho, "github.event.label.name": "outra"}))

    def test_a_pr_segue_sem_o_pedido_e_o_disparo_so_segue_conferido(self):
        principal = {"github.event.repository.default_branch": "main", "github.repository": REPO}
        alvo = "github.event.pull_request"
        direto = {"github.event_name": "pull_request", f"{alvo}.base.ref": "main", f"{alvo}.head.repo.full_name": REPO}
        manual = {"github.event_name": "workflow_dispatch"}
        casos = (
            (direto, (False, True, True)),
            ({**direto, f"{alvo}.head.repo.full_name": "fora/repo"}, (False, True, False)),
            (manual, (True, False, False)),
            ({**manual, "steps.pedido.outputs.segue": "sim"}, (True, True, True)),
        )
        for nome in ("review", "implement-pr"):
            passos = {p.get("id"): p for p in fluxo(nome)["jobs"]["liberar"]["steps"]}
            for contexto, esperado in casos:
                lido = {**principal, **contexto, "github.run_attempt": 1}
                obtido = tuple(vale(passos[um]["if"], lido) for um in ("pedido", "liberar", "reserva"))
                self.assertEqual(esperado, obtido, (nome, contexto))

    def test_o_laco_ouve_a_pr_ou_o_sino_e_nunca_os_dois(self):
        jobs = fluxo("loop")["jobs"]
        run = "github.event.workflow_run"
        direto = {"github.event_name": "pull_request", "github.event.pull_request.head.repo.full_name": REPO}
        toque = {
            "github.event_name": "workflow_run",
            f"{run}.path": sino.FLUXO,
            f"{run}.event": "pull_request",
            f"{run}.conclusion": "success",
            f"{run}.head_repository.full_name": REPO,
        }
        for ambiente in ("", "fabrica"):
            comum = {**self.ligada, "vars.FABRICA_AMBIENTE": ambiente}
            self.assertEqual(not ambiente, vale(jobs["next-step"]["if"], {**comum, **direto}))
            for job in jobs.values():
                self.assertEqual(bool(ambiente), vale(job["if"], {**comum, **toque}))
                self.assertFalse(vale(job["if"], {**comum, **toque, f"{run}.head_repository.full_name": "fora/repo"}))
            self.assertEqual(bool(ambiente), vale(jobs["disparar"]["if"], {**comum, "github.event_name": "schedule"}))
            self.assertFalse(vale(jobs["next-step"]["if"], {**comum, "github.event_name": "schedule"}))

    def test_todo_job_com_chave_usa_o_environment_e_quem_dispara_nao_tem_chave(self):
        for caminho in sorted(FLUXOS.glob("agent-*.yml")):
            for nome, job in yaml.safe_load(caminho.read_text(encoding="utf-8"))["jobs"].items():
                if "uses" in job or caminho.name == "agent-chaves.yml":
                    continue
                com_chave = bool(re.search(r"secrets\.(FACTORY_PAT|CLAUDE_CODE_OAUTH_TOKEN)", json.dumps(job)))
                esperado = "${{ vars.FABRICA_AMBIENTE }}" if com_chave else None
                with self.subTest(fluxo=caminho.name, job=nome):
                    self.assertEqual(esperado, job.get("environment"))
        disparar = fluxo("loop")["jobs"]["disparar"]
        self.assertNotIn("secrets", json.dumps(disparar))
        self.assertNotIn("head", json.dumps(disparar["steps"][0]))

    def test_o_sino_nao_tem_permissao_chave_nem_codigo(self):
        dados = fluxo("sino")
        self.assertEqual({}, dados["permissions"])
        self.assertNotRegex((FLUXOS / "agent-sino.yml").read_text(encoding="utf-8"), r"secrets|uses:|environment")
        self.assertEqual(list(sino.ACOES), dados[True]["pull_request"]["types"])

    def test_quem_confere_as_chaves_so_diz_se_existem(self):
        dados = fluxo("chaves")
        self.assertEqual({"actions": "read", "contents": "read"}, dados["permissions"])
        job = dados["jobs"]["conferir"]
        self.assertNotIn("environment", job)
        passo = job["steps"][-1]
        usos = re.findall(r"secrets\.\w+ != ''", json.dumps(job))
        self.assertEqual(2, len(usos))
        self.assertEqual(2, json.dumps(job).count("secrets."))
        self.assertEqual("python3 -m scripts.fabrica.fluxos", passo["run"])

    def test_a_pasta_so_abre_pela_conferencia_das_chaves(self):
        for nome in ("implement", "review", "implement-pr"):
            jobs = fluxo(nome)["jobs"]
            self.assertNotIn("environment", jobs["chaves"])
            self.assertEqual("./.github/workflows/agent-chaves.yml", jobs["chaves"]["uses"])
            for usa in (nome, "publish"):
                self.assertIn("chaves", jobs[usa]["needs"])
                self.assertEqual("${{ needs.chaves.outputs.abertos }}", jobs[usa]["env"]["FLUXOS_ABERTOS"])
            leitor = re.findall(r".*leitor_de_fluxo\.sh", "\n".join(p.get("run", "") for p in jobs["publish"]["steps"]))
            self.assertEqual(['[ "${FLUXOS_ABERTOS:-}" != sim ] || bash scripts/fabrica/leitor_de_fluxo.sh'], leitor)


if __name__ == "__main__":
    unittest.main()
