import json

Fail = None
crew = None

PASSO = "em_execucao"
ATIVA = "agent:in-progress"
OPCAO = "--mesmo-em-execucao"
EVENTO = "pr_em_execucao_forcada"
VIVAS = ("requested", "waiting", "pending", "queued", "in_progress")
FLUXOS = {
    "agent-review.yml": "agent:review",
    "agent-implement-pr.yml": "agent:implement",
    "agent-update-branch.yml": "agent:update-branch",
}
AJUDA = "emergência: mexe na PR mesmo com o robô trabalhando nela; o motivo fica no registro de eventos"


def pelo_gh(argumentos):
    return crew.module("crew_uma_revisao").chamar_gh(argumentos)


def linhas(consultar, rota, filtro, *opcoes):
    return consultar([rota, *opcoes, "--jq", filtro]).splitlines()


def e_da_pr(execucao, numero, ramo):
    pedido = FLUXOS.get(execucao["path"].split("@")[0].rsplit("/", 1)[-1])
    if pedido is None:
        return False
    if execucao["event"] == "pull_request":
        return execucao["head_branch"] == ramo
    return (execucao["display_title"] + " ").startswith("%s #%d " % (pedido, numero))


def execucoes_vivas(consultar, repo, numero, ramo):
    vivas = []
    for situacao in VIVAS:
        rota = "repos/%s/actions/runs?status=%s&per_page=100" % (repo, situacao)
        lidas = map(json.loads, linhas(consultar, rota, ".workflow_runs[] | @json", "--paginate"))
        vivas += [um["html_url"] for um in lidas if e_da_pr(um, numero, ramo)]
    return list(dict.fromkeys(vivas))


def recusa(alvo, consultar, etiquetas=None, ramo=None):
    repo, numero = alvo
    try:
        if etiquetas is None:
            etiquetas = linhas(consultar, "repos/%s/issues/%d/labels" % (repo, numero), ".[].name")
        if ATIVA not in etiquetas:
            return None
        ramo = ramo or consultar(["repos/%s/pulls/%d" % (repo, numero), "--jq", ".head.ref"]).strip()
        vivas = execucoes_vivas(consultar, repo, numero, ramo)
    except (Fail, ValueError, KeyError, TypeError) as e:
        motivo = getattr(e, "error", e)
        return "não consegui conferir se há execução viva na PR #%d: %s" % (numero, motivo)
    if not vivas:
        return None
    return "a PR #%d está em %s: espere terminar a execução %s" % (numero, ATIVA, ", ".join(vivas))


def conferir(chave, emergencia, achado):
    if achado is None:
        return
    motivo = (emergencia or "").strip()
    if not motivo:
        raise Fail(PASSO, '%s. Emergência: repita com %s "motivo" (fica registrado)' % (achado, OPCAO))
    crew.emit(EVENTO, chave, motivo=motivo, recusa=achado)


def argumento(s):
    s.add_argument(OPCAO, metavar="MOTIVO", help=AJUDA)
