import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import limpar_texto
from scripts.fabrica.porteiro import da_pr
from scripts.freios.github_api import corpos_em_ordem
from scripts.freios.registro_da_pr import falta_da_revisao

ROTULO = "agent:update-branch"
TRAVADA = {"do-not-merge", "needs-a-human"}
OCUPADA = {"agent:in-progress", "agent:review", "agent:implement"} | TRAVADA
TETO = 3
CAMPOS = "number,headRefOid,mergeStateStatus,updatedAt,reviewDecision"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, stdout=subprocess.PIPE).stdout


def api(*args):
    return json.loads(gh("api", *args))


def etiquetas(pr):
    return {item["name"] for item in pr["labels"]}


def elegivel(pr, detalhe, ramo, repo):
    if da_pr({"pull_request": pr, "repository": {"default_branch": ramo}}, repo):
        return False
    if pr["head"]["ref"] == ramo or detalhe["headRefOid"] != pr["head"]["sha"]:
        return False
    estado = detalhe["mergeStateStatus"]
    if estado in {"CLEAN", "UNKNOWN"} or etiquetas(pr) & OCUPADA:
        return False
    return "agent:blocked" not in etiquetas(pr) or estado == "DIRTY"


def recente(detalhe, agora):
    return agora - datetime.fromisoformat(detalhe["updatedAt"]) < timedelta(minutes=30)


def marca(head, base):
    return f"<!-- agent:update-branch {head} {base} -->"


class GitHub:
    def __init__(self, repo, ramo):
        self.repo, self.ramo = repo, ramo
        self.url = f"https://github.com/{repo}.git"
        self.raiz = f"repos/{repo}"

    def listar(self):
        return [
            pr for pagina in api("--paginate", "--slurp", f"{self.raiz}/pulls?state=open&per_page=100") for pr in pagina
        ]

    def ler(self, numero):
        pr = api(f"{self.raiz}/pulls/{numero}")
        detalhe = json.loads(gh("pr", "view", str(numero), "--json", CAMPOS))
        return pr, detalhe

    def clean_registrado(self, pr):
        numero = pr["number"]
        rotas = (f"issues/{numero}/comments", f"pulls/{numero}/reviews")
        registros = []
        for rota in rotas:
            paginas = api("--paginate", "--slurp", f"{self.raiz}/{rota}?per_page=100")
            registros.extend(item for pagina in paginas for item in pagina)
        return falta_da_revisao(corpos_em_ordem(registros), pr["head"]["sha"], pr["user"]["login"]) is None

    def ja_falhou(self, numero, head, base):
        paginas = api("--paginate", "--slurp", f"{self.raiz}/issues/{numero}/comments?per_page=100")
        return any(
            c["user"]["login"] == "github-actions[bot]" and marca(head, base) in c["body"].splitlines()
            for pagina in paginas
            for c in pagina
        )

    def principal(self):
        arvore.git("fetch", "--no-tags", "origin", f"refs/heads/{self.ramo}")
        return arvore.git("rev-parse", "FETCH_HEAD")

    def tomar(self, numero, sha):
        arvore.git("fetch", "--no-tags", "origin", f"refs/pull/{numero}/head")
        if arvore.git("rev-parse", "FETCH_HEAD") != sha:
            raise arvore.RamoAndou("a PR mudou durante a leitura")

    def autorizar(self, pessoa):
        dados = api(f"{self.raiz}/collaborators/{pessoa}/permission")
        return dados["permission"] in PERMISSOES


def preparar(cliente, agora=None, conflitos=True):
    prs = [
        pr
        for pr in cliente.listar()
        if not da_pr(
            {"pull_request": pr, "repository": {"default_branch": cliente.ramo}},
            cliente.repo,
        )
    ]
    base = cliente.principal()
    agora = agora or datetime.now(timezone.utc)
    fila = []
    for item in prs:
        n = item["number"]
        try:
            plano = planejar(cliente, n, base, agora)
        except (arvore.Recusa, subprocess.CalledProcessError) as erro:
            print(f"::warning::#{n} não foi preparada: {erro}")
            continue
        if plano and (plano["novo"] or conflitos):
            fila.append(plano)
        if len(fila) >= TETO:
            break
    return fila


def planejar(cliente, numero, base, agora):
    pr, detalhe = cliente.ler(numero)
    if not elegivel(pr, detalhe, cliente.ramo, cliente.repo) or ROTULO in etiquetas(pr):
        return None
    if recente(detalhe, agora):
        return None
    head = pr["head"]["sha"]
    cliente.tomar(numero, head)
    novo = arvore.merge_limpo(head, base)
    if novo is None or cliente.ja_falhou(numero, head, base) or cliente.clean_registrado(pr):
        return None
    if novo:
        if detalhe["reviewDecision"] == "APPROVED":
            return None
        arvore.conferir(head, base, novo)
    return dict(numero=numero, ramo=pr["head"]["ref"], head=head, base=base, novo=novo)


def aplicar(cliente, fila, token):
    if not token:
        raise arvore.Recusa("falta a credencial FACTORY_PAT")
    enviados = []
    for plano in fila:
        n = plano["numero"]
        try:
            if aplicar_um(cliente, plano, token):
                enviados.append(plano)
        except (arvore.Recusa, subprocess.CalledProcessError) as erro:
            print(f"::warning::#{n} não foi atualizada: {erro}")
    return enviados


def aplicar_um(cliente, plano, token):
    numero, head, base = (plano[chave] for chave in ("numero", "head", "base"))
    pr, detalhe = cliente.ler(numero)
    if not elegivel(pr, detalhe, cliente.ramo, cliente.repo) or ROTULO in etiquetas(pr):
        return
    if pr["head"]["sha"] != head or arvore.remoto(cliente.url, cliente.ramo) != base:
        return
    if cliente.clean_registrado(pr):
        return
    if plano["novo"]:
        if detalhe["reviewDecision"] != "APPROVED":
            arvore.empurrar((cliente.url, plano["ramo"]), head, plano["novo"], token)
            return True
    else:
        gh("pr", "edit", str(numero), "--add-label", ROTULO)
    return False


def selecionar(cliente, numero, pedido, conflitos=True):
    pessoa, rotulada = pedido
    if not cliente.autorizar(pessoa):
        raise arvore.Recusa("quem pediu a atualização não tem escrita no repositório")
    pr, detalhe = cliente.ler(numero)
    if rotulada and ROTULO not in etiquetas(pr):
        return None
    if da_pr({"pull_request": pr, "repository": {"default_branch": cliente.ramo}}, cliente.repo):
        return None
    if rotulada:
        saida(consumir="true")
    if not elegivel(pr, detalhe, cliente.ramo, cliente.repo):
        return None
    return preparar_etiquetada(cliente, pr, detalhe, conflitos)


def preparar_etiquetada(cliente, pr, detalhe, conflitos):
    numero = pr["number"]
    head, base = pr["head"]["sha"], cliente.principal()
    if cliente.ja_falhou(numero, head, base) or cliente.clean_registrado(pr):
        return None
    cliente.tomar(numero, head)
    novo = arvore.merge_limpo(head, base)
    if novo is None or (novo and detalhe["reviewDecision"] == "APPROVED"):
        return None
    if not novo and not conflitos:
        return None
    return dict(numero=numero, ramo=pr["head"]["ref"], head=head, base=base, conflito="" if novo else "true")


def saida(**campos):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as arquivo:
        for chave, valor in campos.items():
            print(f"{chave}={valor}", file=arquivo)


def conferir_entrega(pasta, head, base):
    for nome in ("comment.md", "failure_reason.txt"):
        texto = pasta / nome
        if texto.is_file() and not texto.is_symlink():
            limpar_texto(texto)
    pacote = pasta / "merge.bundle"
    if not pacote.is_file():
        if not (pasta / "comment.md").is_file():
            raise arvore.Recusa("o agente não entregou um resultado")
        return
    arvore.git("fetch", "--no-tags", str(pacote), "HEAD")
    novo = arvore.git("rev-parse", "FETCH_HEAD")
    arvore.conferir(head, base, novo)
    saida(novo=novo)


def conferir_pr_antes_do_push(cliente, ramo, head):
    pr, detalhe = cliente.ler(int(os.environ["PR_NUMBER"]))
    evento = {"pull_request": pr, "repository": {"default_branch": cliente.ramo}}
    if motivo := da_pr(evento, cliente.repo):
        raise arvore.RamoAndou(motivo)
    if (pr["head"]["ref"], pr["head"]["sha"]) != (ramo, head) or detalhe["headRefOid"] != head:
        raise arvore.RamoAndou("a PR mudou durante a atualização")
    if etiquetas(pr) & TRAVADA or cliente.clean_registrado(pr):
        raise arvore.RamoAndou("a PR está travada ou já tem revisão CLEAN")


def publicar(cliente, ramo, pais, novo):
    head, base = pais
    token = os.environ.get("FACTORY_PAT")
    if not token:
        raise arvore.Recusa("falta a credencial FACTORY_PAT")
    try:
        conferir_pr_antes_do_push(cliente, ramo, head)
        if arvore.remoto(cliente.url, cliente.ramo) != base:
            raise arvore.RamoAndou("a principal avançou")
        arvore.empurrar((cliente.url, ramo), head, novo, token)
    except arvore.RamoAndou as erro:
        print(erro)
        saida(adiado="true")
    else:
        saida(enviado="true")


def cancelar(cliente, numero, head):
    for estado in ("queued", "in_progress"):
        rota = f"{cliente.raiz}/actions/runs?head_sha={head}&status={estado}"
        paginas = api("--paginate", "--slurp", rota)
        rodadas = (rodada for pagina in paginas for rodada in pagina["workflow_runs"])
        for rodada in rodadas:
            if any(pr["number"] == numero for pr in rodada["pull_requests"]):
                cancelar_rodada(cliente, rodada["id"])


def cancelar_rodada(cliente, rodada):
    try:
        gh("api", "-X", "POST", f"{cliente.raiz}/actions/runs/{rodada}/cancel")
    except subprocess.CalledProcessError:
        print(f"::warning::Não foi possível cancelar a rodada {rodada}.")


def bloquear(numero, pasta, head, base):
    caminho = pasta / "failure_reason.txt"
    motivo = "(no reason file written — check workflow logs)"
    if caminho.is_file() and not caminho.is_symlink():
        limpar_texto(caminho)
        motivo = caminho.read_text(encoding="utf-8")[:1500]
    gh("pr", "edit", str(numero), "--add-label", "agent:blocked", "--add-label", "needs-a-human")
    corpo = (
        "`agent:update-branch` run failed.\n\n"
        f"**Reason:** {motivo}\n\n**Workflow run:** {os.environ['RUN_URL']}\n\n"
        f"{marca(head, base)}"
    )
    gh("pr", "comment", str(numero), "--body", corpo)


def main(acao, *args):
    cliente = GitHub(os.environ["GH_REPO"], os.environ["BASE_REF"])
    conflitos = os.environ.get("FABRICA_ATUALIZA") == "tudo"
    if acao == "preparar":
        Path(args[0]).write_text(json.dumps(preparar(cliente, conflitos=conflitos)), encoding="utf-8")
    elif acao == "aplicar":
        plano = Path(args[0])
        fila = json.loads(plano.read_text())
        plano.write_text(json.dumps(aplicar(cliente, fila, os.environ["GH_TOKEN"])), encoding="utf-8")
    elif acao == "cancelar-rodada":
        for plano in json.loads(Path(args[0]).read_text()):
            cancelar(cliente, plano["numero"], plano["head"])
    elif acao == "selecionar":
        numero, pessoa, evento = args
        plano = selecionar(cliente, int(numero), (pessoa, evento == "pull_request_target"), conflitos)
        if plano:
            saida(**plano)
    else:
        publicar_resultado(cliente, acao)


def publicar_resultado(cliente, acao):
    head, base = os.environ["HEAD_SHA"], os.environ["BASE_SHA"]
    numero = int(os.environ["PR_NUMBER"])
    pasta = Path(os.environ["OUTPUT_DIR"])
    if acao == "conferir":
        conferir_entrega(pasta, head, base)
    elif acao == "publicar":
        publicar(cliente, os.environ["BRANCH"], (head, base), os.environ["NOVO"])
    elif acao == "cancelar":
        cancelar(cliente, numero, head)
    elif acao == "bloqueado":
        bloquear(numero, pasta, head, base)
    else:
        raise ValueError(acao)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
