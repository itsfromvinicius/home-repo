import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import sleep

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import limpar_texto
from scripts.fabrica.porteiro import da_pr
from scripts.freios.github_api import caminhos_dos_arquivos, corpos_em_ordem
from scripts.freios.registro_da_pr import falta_da_revisao, grave

ROTULO = "agent:update-branch"
BOT = "github-actions[bot]"
TRAVADA = {"do-not-merge", "needs-a-human", "agent:chief"}
OCUPADA = {"agent:in-progress", "agent:review", "agent:implement"} | TRAVADA
CAMPOS = "number,headRefOid,mergeStateStatus,reviewDecision"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, stdout=subprocess.PIPE).stdout


def api(*args):
    return json.loads(gh("api", *args))


def etiquetas(pr):
    return {item["name"] for item in pr["labels"]}


def impedimento(pr, detalhe, ramo, repo):
    if motivo := da_pr({"pull_request": pr, "repository": {"default_branch": ramo}}, repo):
        return motivo
    if pr.get("draft"):
        return "a PR está em rascunho"
    if pr["head"]["ref"] == ramo or detalhe["headRefOid"] != pr["head"]["sha"]:
        return "o ramo é a própria principal ou o head mudou na leitura"
    if travas := etiquetas(pr) & OCUPADA:
        return f"a PR está ocupada ou travada ({', '.join(sorted(travas))})"
    estado = detalhe["mergeStateStatus"]
    if estado == "CLEAN":
        return "o GitHub já considera a PR em dia e pronta para merge"
    if estado == "UNKNOWN":
        return "o GitHub ainda não calculou a situação do merge"
    if "agent:blocked" in etiquetas(pr) and estado != "DIRTY":
        return "a PR está bloqueada e não tem conflito indicado"
    return None


def recente(head, agora):
    segundos = int(arvore.git("show", "-s", "--format=%ct", head))
    return agora.timestamp() - segundos < timedelta(minutes=30).total_seconds()


def pular(numero, motivo):
    print(f"#{numero}: atualização pulada: {motivo}")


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

    def caso_grave(self, numero):
        paginas = api("--paginate", "--slurp", f"{self.raiz}/pulls/{numero}/files?per_page=100")
        arquivos = [item for pagina in paginas for item in pagina]
        return len(arquivos) >= 3000 or grave(caminhos_dos_arquivos(arquivos))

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

    def despachar(self, numero):
        return gh(
            "workflow", "run", "agent-update-branch.yml", "--repo", self.repo, "--ref", self.ramo, "-f", f"pr={numero}"
        )

    def pedido_por_etiqueta(self, numero):
        rota = f"{self.raiz}/issues/{numero}/events?per_page=100"
        paginas = api("--paginate", "--slurp", rota)
        for pagina in reversed(paginas):
            for evento in reversed(pagina):
                if evento.get("event") in {"labeled", "unlabeled"} and evento.get("label", {}).get("name") == ROTULO:
                    pessoa = (evento.get("actor") or {}).get("login")
                    return evento["event"] == "labeled" and bool(pessoa) and self.autorizar(pessoa)
        return False

    def autorizar(self, pessoa):
        dados = api(f"{self.raiz}/collaborators/{pessoa}/permission")
        return dados["permission"] in PERMISSOES


def preparar(cliente, agora=None, conflitos=True):
    prs = cliente.listar()
    base = cliente.principal()
    agora = agora or datetime.now(timezone.utc)
    fila = []
    for item in prs:
        n = item["number"]
        evento = {"pull_request": item, "repository": {"default_branch": cliente.ramo}}
        if motivo := da_pr(evento, cliente.repo):
            pular(n, motivo)
            continue
        try:
            plano = planejar(cliente, n, base, agora)
        except (arvore.Recusa, subprocess.CalledProcessError) as erro:
            print(f"::warning::#{n} não foi preparada: {erro}")
            continue
        if plano:
            if plano["novo"] or conflitos:
                fila.append(plano)
            else:
                pular(n, "há conflito e o modo limpas não chama o agente")
    return fila


def planejar(cliente, numero, base, agora):
    pr, detalhe = cliente.ler(numero)
    if motivo := impedimento(pr, detalhe, cliente.ramo, cliente.repo):
        return pular(numero, motivo)
    head = pr["head"]["sha"]
    cliente.tomar(numero, head)
    if ROTULO not in etiquetas(pr) and recente(head, agora):
        return pular(numero, "o último commit do ramo tem menos de 30 minutos")
    novo = arvore.merge_limpo(head, base)
    if novo is None:
        return pular(numero, "o ramo já contém a principal")
    if cliente.ja_falhou(numero, head, base):
        return pular(numero, "a atualização já falhou para este head e esta base")
    if preservar_clean(cliente, pr, detalhe, novo):
        return pular(numero, "há revisão CLEAN e não há conflito confirmado")
    if novo:
        if detalhe["reviewDecision"] == "APPROVED":
            return pular(numero, "o merge limpo invalidaria uma aprovação do GitHub")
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


def base_na_principal(cliente, base):
    if arvore.remoto(cliente.url, cliente.ramo) == base:
        return True
    atual = cliente.principal()
    return arvore.rodar("merge-base", "--is-ancestor", base, atual).returncode == 0


def preservar_clean(cliente, pr, detalhe, resultado):
    return (resultado is not False or detalhe["mergeStateStatus"] != "DIRTY") and cliente.clean_registrado(pr)


def plano_atual(cliente, plano):
    numero, head, base = (plano[chave] for chave in ("numero", "head", "base"))
    pr, detalhe = cliente.ler(numero)
    if motivo := impedimento(pr, detalhe, cliente.ramo, cliente.repo):
        return pular(numero, motivo)
    if pr["head"]["sha"] != head or not base_na_principal(cliente, base):
        return pular(numero, "o head mudou ou a base deixou de pertencer à principal")
    if preservar_clean(cliente, pr, detalhe, plano["novo"]):
        return pular(numero, "há revisão CLEAN e não há conflito confirmado")
    return detalhe


def aplicar_um(cliente, plano, token):
    if not plano["novo"] or not (detalhe := plano_atual(cliente, plano)):
        return False
    if detalhe["reviewDecision"] == "APPROVED":
        pular(plano["numero"], "o merge limpo invalidaria uma aprovação do GitHub")
        return False
    arvore.empurrar((cliente.url, plano["ramo"]), plano["head"], plano["novo"], token)
    return True


def despachar_conflitos(cliente, fila):
    for plano in fila:
        numero = plano["numero"]
        try:
            if not plano["novo"] and plano_atual(cliente, plano):
                cliente.despachar(numero)
        except (arvore.Recusa, subprocess.CalledProcessError) as erro:
            print(f"::warning::#{numero} não foi despachada: {erro}")


def despacho_autorizado(cliente, pedido, conflitos):
    pessoa, evento, ref = pedido
    if evento != "workflow_dispatch" or ref != "refs/heads/main" or cliente.ramo != "main":
        return False
    return conflitos if pessoa == BOT else cliente.autorizar(pessoa)


def selecionar(cliente, numero, pedido, conflitos=True):
    if not despacho_autorizado(cliente, pedido, conflitos):
        raise arvore.Recusa("quem pediu a atualização não tem escrita no repositório")
    pr, detalhe = cliente.ler(numero)
    if motivo := impedimento(pr, detalhe, cliente.ramo, cliente.repo):
        return pular(numero, motivo)
    plano = preparar_etiquetada(cliente, pr, detalhe, conflitos)
    if plano and ROTULO in etiquetas(pr):
        try:
            if cliente.pedido_por_etiqueta(numero):
                saida(consumir="true")
        except subprocess.CalledProcessError:
            print(f"::warning::#{numero} seguiu pela atualização normal, sem consumir a etiqueta")
    return plano


def preparar_etiquetada(cliente, pr, detalhe, conflitos):
    numero = pr["number"]
    head, base = pr["head"]["sha"], cliente.principal()
    if cliente.ja_falhou(numero, head, base):
        return pular(numero, "a atualização já falhou para este head e esta base")
    cliente.tomar(numero, head)
    novo = arvore.merge_limpo(head, base)
    if novo is None:
        return pular(numero, "o ramo já contém a principal")
    if novo and detalhe["reviewDecision"] == "APPROVED":
        return pular(numero, "o merge limpo invalidaria uma aprovação do GitHub")
    if preservar_clean(cliente, pr, detalhe, novo):
        return pular(numero, "há revisão CLEAN e não há conflito confirmado")
    if not novo and not conflitos:
        return pular(numero, "há conflito e o modo limpas não chama o agente")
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


def conferir_pr_antes_do_push(cliente, ramo, head, base):
    pr, detalhe = cliente.ler(int(os.environ["PR_NUMBER"]))
    evento = {"pull_request": pr, "repository": {"default_branch": cliente.ramo}}
    if motivo := da_pr(evento, cliente.repo):
        raise arvore.RamoAndou(motivo)
    if (pr["head"]["ref"], pr["head"]["sha"]) != (ramo, head) or detalhe["headRefOid"] != head:
        raise arvore.RamoAndou("a PR mudou durante a atualização")
    if pr.get("draft") or etiquetas(pr) & TRAVADA:
        raise arvore.RamoAndou("a PR está travada ou em rascunho")
    if not cliente.clean_registrado(pr):
        return False
    if detalhe["mergeStateStatus"] not in {"DIRTY", "UNKNOWN"} or arvore.merge_limpo(head, base) is not False:
        raise arvore.RamoAndou("a PR já tem revisão CLEAN e não há conflito confirmado")
    return True


def publicar(cliente, ramo, pais, novo):
    head, base = pais
    token = os.environ.get("FACTORY_PAT")
    if not token:
        raise arvore.Recusa("falta a credencial FACTORY_PAT")
    try:
        revisar = conferir_pr_antes_do_push(cliente, ramo, head, base)
        if not base_na_principal(cliente, base):
            raise arvore.RamoAndou("a base resolvida não é ancestral da principal atual")
        arvore.empurrar((cliente.url, ramo), head, novo, token)
    except arvore.RamoAndou as erro:
        print(erro)
        saida(adiado="true")
    else:
        saida(enviado="true")
        if revisar:
            saida(revisar="true")


def head_publicado(pr, detalhe, ramo, novo):
    return (pr["head"]["ref"], pr["head"]["sha"], detalhe["headRefOid"]) == (ramo, novo, novo)


def impedimento_da_revisao(cliente, pr):
    evento = {"pull_request": pr, "repository": {"default_branch": cliente.ramo}}
    if motivo := da_pr(evento, cliente.repo):
        return motivo
    if pr.get("draft") or etiquetas(pr) & ((OCUPADA - {"agent:in-progress"}) | {"agent:blocked"}):
        return "a PR está em rascunho, ocupada ou travada"
    return None


def tentar_pedir_revisao(cliente, numero, ramo, novo):
    pr, detalhe = cliente.ler(numero)
    if motivo := impedimento_da_revisao(cliente, pr):
        print(f"#{numero}: revisão não solicitada: {motivo}")
        return None
    if not head_publicado(pr, detalhe, ramo, novo):
        return "o GitHub ainda não informa o head publicado"
    if cliente.clean_registrado(pr):
        print(f"#{numero}: o head publicado já tem CLEAN")
        return None
    if "agent:in-progress" in etiquetas(pr):
        return "agent:in-progress ainda não saiu"
    if cliente.caso_grave(numero):
        gh("pr", "edit", str(numero), "--add-label", "agent:review")
    return None


def pedir_revisao(cliente, numero, ramo, novo):
    for tentativa in range(4):
        if tentativa:
            sleep(3)
        try:
            motivo = tentar_pedir_revisao(cliente, numero, ramo, novo)
        except subprocess.CalledProcessError:
            motivo = "a chamada ao GitHub falhou"
        if motivo is None:
            return
        print(f"#{numero}: revisão de {novo}, tentativa {tentativa + 1}: {motivo}")
    raise arvore.Recusa(f"#{numero}: não foi possível pedir revisão de {novo}: {motivo}")


def avisar_falha_da_revisao(cliente, numero, ramo, novo):
    pr, detalhe = cliente.ler(numero)
    if impedimento_da_revisao(cliente, pr) or arvore.remoto(cliente.url, ramo) != novo:
        return
    if head_publicado(pr, detalhe, ramo, novo):
        if cliente.clean_registrado(pr):
            return
        gh("pr", "edit", str(numero), "--add-label", "agent:blocked")
    corpo = f"A atualização publicou `{novo}`, mas não conseguiu pedir revisão. O chief deve conferir o head e encaminhar a revisão."
    gh("pr", "comment", str(numero), "--body", corpo)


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


def cancelar_enviados(cliente, enviados):
    for plano in enviados:
        try:
            cancelar(cliente, plano["numero"], plano["head"])
        except subprocess.CalledProcessError as erro:
            print(f"::warning::#{plano['numero']}: não foi possível ler os checks antigos: {erro}")


def main(acao, *args):
    cliente = GitHub(os.environ["GH_REPO"], os.environ["BASE_REF"])
    conflitos = os.environ.get("FABRICA_ATUALIZA") == "tudo"
    if acao == "preparar":
        Path(args[0]).write_text(json.dumps(preparar(cliente, conflitos=conflitos)), encoding="utf-8")
    elif acao == "aplicar":
        plano = Path(args[0])
        fila = json.loads(plano.read_text())
        Path(args[1]).write_text(json.dumps(aplicar(cliente, fila, os.environ["GH_TOKEN"])), encoding="utf-8")
    elif acao == "despachar":
        if conflitos:
            despachar_conflitos(cliente, json.loads(Path(args[0]).read_text()))
    elif acao == "cancelar-rodada":
        cancelar_enviados(cliente, json.loads(Path(args[0]).read_text()))
    elif acao == "selecionar":
        numero, pessoa = args
        pedido = (pessoa, os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"])
        plano = selecionar(cliente, int(numero), pedido, conflitos)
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
    elif acao == "revisar":
        pedir_revisao(cliente, numero, os.environ["BRANCH"], os.environ["NOVO"])
    elif acao == "avisar-falha-da-revisao":
        avisar_falha_da_revisao(cliente, numero, os.environ["BRANCH"], os.environ["NOVO"])
    elif acao == "cancelar":
        cancelar(cliente, numero, head)
    elif acao == "bloqueado":
        bloquear(numero, pasta, head, base)
    else:
        raise ValueError(acao)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
