import datetime
import functools
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import (
    achado,
    dependencia_de_pr,
    divisao,
    estado,
    laco,
    medidas_do_ticket,
    pedido_da_pr,
    porteiro,
    recibo,
    rigor,
    rodadas,
    segunda,
    selecao,
)
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.contexto_mapa import incluir_mapa, versao, versoes_do_lote
from scripts.freios.github_api import Cliente, ErroDoGitHub, corpos_em_ordem

FLUXOS = (
    "agent-implement.yml",
    "agent-review.yml",
    estado.FLUXO,
    "agent-spec.yml",
    "agent-implement-pr.yml",
    "agent-tickets.yml",
)
PASTA = Path(__file__).resolve().parents[2] / ".github/workflows"
AVISO = "<!-- factory:status -->"
SEM_SPEC = "No spec available: this PR does not say which ticket it closes.\n"


def gh(caminho, *args):
    feito = subprocess.run(["gh", "api", caminho, *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if feito.returncode:
        sys.stderr.write(feito.stderr)
        feito.check_returncode()
    return json.loads(feito.stdout)


def paginas(caminho):
    return [item for pagina in gh(caminho, "--paginate", "--slurp") for item in pagina]


def permissao_confirmada(repo, pessoa):
    dado = gh(f"repos/{repo}/collaborators/{pessoa['login']}/permission")
    usuario, permissao = dado["user"], dado["permission"]
    return permissao if usuario is not None and usuario["id"] == pessoa["id"] else ""


def permissao_por_id(repo, pessoa):
    try:
        return permissao_confirmada(repo, pessoa)
    except (subprocess.CalledProcessError, KeyError, TypeError):
        return ""


def contou(execucao, fluxo, ler, *, uso="dia"):
    if execucao["conclusion"] == "skipped":
        return False
    if not execucao.get("id") or not execucao["conclusion"]:
        return True
    try:
        dados = ler(f"actions/runs/{execucao['id']}/jobs?per_page=100")
        if uso == "reposicao" and dados["total_count"] != len(dados["jobs"]):
            raise ErroDoGitHub("lista de jobs incompleta")
        if (
            uso in ("pr", "reposicao")
            and fluxo == "agent-review.yml"
            and execucao["conclusion"] == "cancelled"
            and execucao.get("run_attempt") == 1
            and dados.get("total_count") == 0
            and dados["jobs"] == []
        ):
            return False
        nome = fluxo.removeprefix("agent-").removesuffix(".yml")
        jobs = [j["conclusion"] for j in dados["jobs"] if j["name"] == nome]
        return jobs != ["skipped"] or dados.get("total_count", 0) > len(dados["jobs"])
    except (ErroDoGitHub, subprocess.CalledProcessError, OSError, KeyError, TypeError, ValueError):
        if uso == "reposicao":
            raise
        return True


def gastou(repo, execucao):
    fluxo = execucao.get("path", "").split("/")[-1]
    if fluxo in ("agent-review.yml", "agent-implement-pr.yml", "agent-spec.yml", "agent-tickets.yml"):
        return contou(execucao, fluxo, lambda rota: gh(f"repos/{repo}/{rota}"))
    if execucao["conclusion"] == "success" and fluxo in (estado.FLUXO, *estado.FLUXOS_ANTIGOS):
        jobs = gh(f"repos/{repo}/actions/runs/{execucao['id']}/jobs")["jobs"]
        return not any(
            passo["name"] == "Quota only" and passo["conclusion"] == "success"
            for job in jobs
            if job["name"] == "etapa / apply"
            for passo in job["steps"]
        )
    if execucao["conclusion"] == "cancelled":
        return gh(f"repos/{repo}/actions/runs/{execucao['id']}/jobs")["total_count"] > 0
    return execucao["conclusion"] != "skipped"


def gastou_implementacao(repo, execucao):
    if execucao["conclusion"] == "skipped":
        return False
    dados = gh(f"repos/{repo}/actions/runs/{execucao['id']}/jobs?per_page=100")
    return any(reservou_trabalho(job) for job in dados["jobs"])


def reservou_trabalho(job):
    if job["name"] == "implement":
        return job["conclusion"] != "skipped"
    return any(passo["name"] == "Transition labels" and passo["conclusion"] == "success" for passo in job["steps"])


def fluxos_da_casa():
    presentes = [fluxo for fluxo in FLUXOS if (PASTA / fluxo).is_file()]
    return [*presentes, *estado.FLUXOS_ANTIGOS] if estado.FLUXO in presentes else presentes


def paginas_do_dia(repo, fluxo, hoje):
    caminho = f"repos/{repo}/actions/workflows/{fluxo}/runs?created=%3E%3D{hoje}&per_page=100"
    try:
        return gh(caminho, "--paginate", "--slurp")
    except subprocess.CalledProcessError as erro:
        if fluxo in estado.FLUXOS_ANTIGOS and "(HTTP 404)" in (erro.stderr or ""):
            return []
        raise


def execucoes_de_hoje(repo, fila_ligada=False, teto=None, vagas=1):
    repo = rt.da_fabrica(repo)
    hoje = datetime.datetime.now(datetime.UTC).date().isoformat()
    candidatas = []
    for fluxo in fluxos_da_casa():
        conta = gastou_implementacao if fila_ligada and fluxo == "agent-implement.yml" else gastou
        for pagina in paginas_do_dia(repo, fluxo, hoje):
            candidatas.extend((conta, uma) for uma in pagina["workflow_runs"] if uma["conclusion"] != "skipped")
    usadas = 0
    for indice, (conta, uma) in enumerate(candidatas):
        if teto is not None and (usadas >= teto or usadas + len(candidatas) - indice <= teto - vagas):
            break
        usadas += conta(repo, uma)
    return usadas


historico = rodadas.historico


def encerradas(cliente, pr, fluxo):
    cliente = rt.cliente_da_fabrica(cliente)
    caminho = historico(fluxo, pr["head"]["ref"])
    dados = cliente.pedir("GET", f"{caminho}&page=1")
    runs = dados["workflow_runs"]
    if dados["total_count"] != len(runs):
        return None
    runs = [*runs, *rodadas.despachadas(cliente, fluxo, pr, runs)]
    return runs if all(run["status"] == "completed" for run in runs) else None


def execucoes(cliente, fluxo, pr, fora=()):
    cliente = rt.cliente_da_fabrica(cliente)
    ler = functools.cache(functools.partial(cliente.pedir, "GET"))
    cobradas = []
    for uma in rodadas.todas(cliente, fluxo, pr):
        if not laco.fora_do_teto(uma, fluxo, ler, fora) and contou(uma, fluxo, ler, uso="pr"):
            cobradas.append(laco.Rodada(uma.get("head_sha"), laco.publicou(uma, fluxo, ler)))
        if laco.acabou(cobradas):
            break
    return cobradas


REPETIDA = "revisão já iniciada sem CLEAN válido neste commit"


def teto_da_pr(cliente, pr, pedido, atual):
    motivo = teto_sem(cliente, pr, pedido, (atual, ()))
    if motivo and (perdoadas := recibo.perdoadas(cliente, pr["number"])):
        return teto_sem(cliente, pr, pedido, (atual, perdoadas))
    return motivo


def teto_sem(cliente, pr, pedido, descontos):
    atual, perdoadas = descontos
    fora = {atual, *map(laco.PERDOADA.format, perdoadas)}
    revisoes = execucoes(cliente, "agent-review.yml", pr, fora)
    consertos = execucoes(cliente, "agent-implement-pr.yml", pr, fora)
    if pedido == "agent:review":
        if atual is None and laco.no_commit(revisoes, pr):
            return REPETIDA
        if laco.acabou(revisoes):
            return f"teto de rodadas da PR atingido: {laco.SEM_TERCEIRA}"
        com_parecer = any(rodada.publicada for rodada in revisoes)
        return segunda.SEM_MOTIVO if com_parecer and segunda.motivo(cliente, pr) is None else None
    return "teto de rodadas da PR atingido; confira o último parecer" if laco.acabou(consertos) else None


clean = rigor.clean


def revisada(repo, pr):
    fontes = (f"issues/{pr['number']}/comments", f"pulls/{pr['number']}/reviews")
    dados = [item for fonte in fontes for item in paginas(f"repos/{repo}/{fonte}?per_page=100")]
    registros, head = corpos_em_ordem(dados), pr["head"]["sha"]
    if not clean(registros, head, pr["user"]["login"]):
        return False
    arquivos = paginas(f"repos/{repo}/pulls/{pr['number']}/files?per_page=100")
    nomes = [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]
    if rigor.falta_independente(registros, nomes, head, pr["user"]["login"]):
        return False
    cliente = Cliente({**os.environ, "GITHUB_REPOSITORY": repo})
    return not rigor.falta_a_prova(cliente, pr, registros, nomes)


def rascunho_externo(repo, pr):
    return bool(pr.get("draft")) and not da_implementacao(repo, pr)


def da_implementacao(repo, pr):
    return porteiro.da_implementacao(pr, repo, lambda caminho: gh(f"repos/{rt.da_fabrica(repo)}/{caminho}"))


def conferir_lista(repo, caminho, pr, pedido):
    atual = gh(caminho)
    if porteiro.parada(atual):
        return "a PR está bloqueada; a pessoa responsável precisa liberar antes de pedir trabalho"
    if atual["head"]["sha"] != pr["head"]["sha"]:
        return "a PR mudou depois da etiqueta; ponha a etiqueta de novo"
    if pedido != "agent:implement":
        return None
    arquivos = paginas(f"{caminho}/files?per_page=100")
    if len(arquivos) >= porteiro.LISTA_CHEIA:
        return "a PR tem arquivos demais para conferir; o conserto é manual"
    fontes = (f"issues/{pr['number']}/comments", f"pulls/{pr['number']}/reviews")

    def registros():
        return corpos_em_ordem([item for f in fontes for item in paginas(f"repos/{repo}/{f}?per_page=100")])

    return rigor.para_antes_do_conserto(arquivos, registros, atual)


def revisao_manual(repo, pr, pedido):
    if (pr.get("draft") and pedido == "agent:implement") or rascunho_externo(repo, pr):
        return "tire a PR do rascunho antes de etiquetar"
    return conferir_lista(repo, f"repos/{repo}/pulls/{pr['number']}", pr, pedido)


def implementando(repo, numero):
    fluxo = f"repos/{rt.da_fabrica(repo)}/actions/workflows/agent-implement.yml"
    caminho = f"{fluxo}/runs?event=issues&status=in_progress&per_page=100"
    lotes = gh(caminho, "--paginate", "--slurp")
    atual = os.environ.get("GITHUB_RUN_ID")
    return any(
        item["display_title"] == f"Implementar issue #{numero}"
        and str(item["id"]) != atual
        and item["status"] == "in_progress"
        for lote in lotes
        for item in lote["workflow_runs"]
    )


def duplicada(repo, numero):
    atual = gh(f"repos/{repo}/issues/{numero}")
    nomes = {item["name"] for item in atual["labels"]}
    if "agent:implement" not in nomes or atual["state"] != "open":
        return "o pedido não está mais ativo"
    if "agent:in-progress" in nomes and implementando(repo, numero):
        return "já há trabalho em andamento nesta issue"
    for pr in paginas(f"repos/{repo}/pulls?state=open&per_page=100"):
        origem = pr["head"].get("repo") or {}
        ramo = re.fullmatch(r"agent/issue-([0-9]+)-[0-9]+(?:-[0-9]+)?", pr["head"]["ref"])
        if ramo and int(ramo[1]) == numero and origem.get("full_name") == repo:
            return f"a implementação já tem uma PR aberta: #{pr['number']}"
    return None


def resultado(evento, repo, motivo):
    if not motivo and "issue" in evento and evento["label"]["name"] == "agent:implement":
        motivo = duplicada(repo, evento["issue"]["number"])
    if not motivo and "pull_request" in evento:
        motivo = revisao_manual(repo, evento["pull_request"], evento["label"]["name"])
        if not motivo and evento["label"]["name"] == "agent:review" and revisada(repo, evento["pull_request"]):
            return "limpo=sim"
    if motivo:
        print(f"::warning::Recusado: {motivo}.")
        return f"liberado=\nmotivo={motivo}"
    return "liberado=sim"


def falta_no_achado(repo, issue):
    estado, numero = achado.situacao(
        repo,
        issue.get("body") or "",
        lambda pr: gh(f"repos/{repo}/pulls/{pr}"),
        lambda: paginas(f"repos/{repo}/issues/{issue['number']}/comments?per_page=100"),
    )
    if estado == achado.ESPERA:
        return f"o achado espera a PR #{numero} entrar; ponha a etiqueta de novo depois"
    return f"a PR #{numero} do achado fechou sem entrar; feche a issue" if estado == achado.ABANDONADO else None


def falta_para_implementar(repo, issue):
    if motivo := falta_no_achado(repo, issue):
        return motivo
    falta = dependencia_de_pr.impedimento(issue.get("body"), lambda pr: gh(f"repos/{repo}/pulls/{pr}"))
    return falta and falta.motivo


def liberar(ambiente):
    evento, repo = pedido_da_pr.com_quem_pediu(ambiente), ambiente["GITHUB_REPOSITORY"]
    autor = (evento.get("pull_request") or evento["issue"])["user"]
    conferir = permissao_confirmada if "pull_request" in evento else permissao_por_id
    permissoes = {"quem_etiquetou": conferir(repo, evento["sender"]), "autor": conferir(repo, autor)}
    fila_ligada = ambiente.get("FABRICA_FILA") == porteiro.LIGADA
    vai_reservar = fila_ligada and "issue" in evento and evento["label"]["name"] == "agent:implement"
    limite = porteiro.numero_do_teto(ambiente.get("FABRICA_TETO")) + 1 - vai_reservar
    uso = {
        "estado": ambiente.get("FABRICA_AGENTES"),
        "teto": ambiente.get("FABRICA_TETO"),
        "tentativa": ambiente["GITHUB_RUN_ATTEMPT"],
        "hoje": execucoes_de_hoje(repo, fila_ligada, limite) + vai_reservar,
    }
    motivo = porteiro.recusa(evento, repo, permissoes, uso)
    if not motivo and "pull_request" in evento and ambiente.get("GITHUB_RUN_ID"):
        motivo = teto_da_pr(
            Cliente(ambiente), evento["pull_request"], evento["label"]["name"], ambiente["GITHUB_RUN_ID"]
        )
    if not motivo and "issue" in evento and evento["label"]["name"] == "agent:implement":
        motivo = porteiro.onde_vedado(evento["issue"].get("body"), ambiente)
    if not motivo and not fila_ligada and "issue" in evento and evento["label"]["name"] == "agent:implement":
        motivo = falta_para_implementar(repo, evento["issue"])
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(resultado(evento, repo, motivo) + "\n")


def ler_issue(repo, numero):
    issue, vistos = gh(f"repos/{repo}/issues/{numero}"), {}

    def escreve(pessoa):
        chave = (pessoa or {}).get("id")
        if chave not in vistos:
            vistos[chave] = permissao_por_id(repo, pessoa) in PERMISSOES
        return vistos[chave]

    if not escreve(issue["user"]):
        return None
    comentarios = [
        {"author": um["user"]["login"], "createdAt": um["created_at"], "body": um["body"] or ""}
        for um in paginas(f"repos/{repo}/issues/{numero}/comments?per_page=100")
        if escreve(um["user"]) and AVISO not in (um["body"] or "")
    ]
    return {
        "number": issue["number"],
        "title": issue["title"],
        "body": issue["body"] or "",
        "createdAt": issue["created_at"],
        "comments": comentarios,
    }


def em_texto(issue):
    texto = f"# {issue['title']}\n\n{issue['body']}"
    if issue["comments"]:
        texto += "\n\n## Comments\n" + "".join(
            f"\n### {um['author']} ({um['createdAt']})\n\n{um['body']}\n" for um in issue["comments"]
        )
    return texto + "\n"


def ticket(ambiente):
    issue = ler_issue(ambiente["GITHUB_REPOSITORY"], ambiente["ISSUE_NUMBER"])
    if issue is None:
        raise SystemExit("quem escreveu a issue não tem escrita no repositório")
    texto = em_texto(issue)
    motivo = porteiro.onde_vedado(texto, ambiente)
    if (
        not motivo
        and ambiente.get("FABRICA_FILA") != porteiro.LIGADA
        and not divisao.livre(Cliente(ambiente), issue["body"], issue["number"])
    ):
        motivo = "a divisão não terminou ou a dependência ainda não foi mesclada"
    if not motivo:
        destino = Path("/tmp/ticket.md")
        texto = medidas_do_ticket.anexar(texto, ambiente["GITHUB_REPOSITORY"], destino.parent)
        destino.write_text(texto, encoding="utf-8")
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"motivo={motivo}\n" if motivo else "liberado=sim\n")


def destino(item, etapa):
    marcas = {um["name"] for um in item["labels"]}
    if marcas & estado.ESTADOS != {etapa}:
        return None
    return estado.etapa_do_tipo(marcas) or etapa


def livre(repo, numero):
    deps = paginas(f"repos/{repo}/issues/{numero}/dependencies/blocked_by?per_page=100")
    return not (selecao.ilegivel(deps) or selecao.pendencia(numero, deps) or selecao.sem_resolucao(deps))


def vigente(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], int(ambiente["NUMERO"])
    atual = gh(f"repos/{repo}/issues/{numero}")
    marcas = {um["name"] for um in atual["labels"]}
    if atual["state"] != "open" or marcas & estado.ESTADOS != {estado.ATIVA}:
        raise SystemExit("a reserva não está mais ativa")
    estado.conferir_tipo(marcas, ambiente.get("SAIDA", ""), ambiente.get("ETAPA"))
    if versao(ler_issue(repo, numero)) != json.loads(ambiente["VERSOES"])[str(numero)] or not livre(repo, numero):
        raise SystemExit("o pedido ou as dependências mudaram")


def candidatas(repo, etapa):
    vistas = set()
    for item in paginas(f"repos/{repo}/issues?state=open&labels={etapa}&per_page=100"):
        numero = item["number"]
        if not item.get("pull_request") and numero not in vistas:
            vistas.add(numero)
            yield numero


def entregue(repo, numero):
    ramo = f"heads/etapa/{numero}"
    return any(ref["ref"] == f"refs/{ramo}" for ref in gh(f"repos/{repo}/git/matching-refs/{ramo}"))


def pedidos_livres(repo, etapa):
    for numero in candidatas(repo, etapa):
        atual = gh(f"repos/{repo}/issues/{numero}")
        rota = destino(atual, etapa)
        if not rota or atual["state"] != "open" or not livre(repo, numero):
            print(f"::warning::#{numero}: pedido inativo, ocupado ou com dependências.")
            continue
        if rota != etapa:
            yield rota, {"number": numero}
            continue
        if entregue(repo, numero):
            print(f"::warning::#{numero}: já existe etapa/{numero}. Confira o ramo e o comentário.")
            continue
        if issue := ler_issue(repo, numero):
            incluir_mapa(repo, atual, issue, gh)
            yield rota, issue
        else:
            print(f"::warning::#{numero}: autoria sem permissão.")


def lote(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    etapa = ambiente.get("ETAPA", "agent:explore")
    if etapa not in estado.ETAPAS:
        raise SystemExit("etapa desconhecida")
    issues, recusas = [], []
    for rota, item in pedidos_livres(repo, etapa):
        if rota == etapa:
            issues.append(item)
        else:
            recusas.append([item["number"], rota])
    versoes = versoes_do_lote(issues)
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"versoes={json.dumps(versoes)}\n")
    Path("/tmp/explore").mkdir(exist_ok=True)
    Path("/tmp/explore/recusas.json").write_text(json.dumps(recusas), encoding="utf-8")
    Path("/tmp/explore/issues.json").write_text(json.dumps(issues, ensure_ascii=False, indent=2), encoding="utf-8")


def numero_do_ticket(repo, ramo, corpo):
    da_fabrica = porteiro.RAMO.fullmatch(ramo)
    fecha = re.search(
        rf"(?i)\b(?:closes|fixes|resolves) (?:#|https://github\.com/{re.escape(repo)}/issues/)([0-9]+)", corpo
    )
    achado = da_fabrica or fecha
    return int(achado.group(1)) if achado else None


def spec(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    corpo = gh(f"repos/{repo}/pulls/{ambiente['PR_NUMBER']}")["body"] or ""
    numero = numero_do_ticket(repo, ambiente["BRANCH"], corpo)
    issue = ler_issue(repo, numero) if numero else None
    texto = SEM_SPEC
    if issue:
        texto = f"# Ticket #{issue['number']}: {issue['title']}\n\n{issue['body']}\n"
    Path("/tmp/review-spec.md").write_text(texto, encoding="utf-8")


PASSOS = {"liberar": liberar, "ticket": ticket, "lote": lote, "vigente": vigente, "spec": spec}

if __name__ == "__main__":
    PASSOS[sys.argv[1]](rt.entrar(os.environ))
