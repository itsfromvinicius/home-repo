import os
import re
import subprocess
import time
from typing import NamedTuple, Optional
from urllib.parse import quote

from scripts.fabrica import entrada, laco, mescla_provada, porteiro, resultado_mescla
from scripts.fabrica.porta import IDA_E_VOLTA, porta_do_autor, vetos
from scripts.freios.github_api import Cliente, ler_pr
from scripts.freios.registro_da_pr import com_veredito, conferir, pr_lida, prova_depois_de_entrar, veredito_que_reprova
from scripts.freios.registro_texto import falta_do_head

TENTATIVAS_DO_REGISTRO = 3
ESPERA_DO_GITHUB = 5
ETIQUETA = {laco.REVISAR: "agent:review", laco.CORRIGIR: "agent:implement"}
CONFLITO = "a PR tem conflito com a main"
MERGE_DO_DONO = "a PR diz Prova depois de entrar, e esse merge é do dono"


class Vez(NamedTuple):
    cliente: Cliente
    numero: int
    head: str
    estado: laco.Estado
    merge: Optional[str]


def gh(*args):
    feito = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    return feito.returncode, (feito.stderr or feito.stdout).strip()


def exigir(*args):
    codigo, dito = gh(*args)
    if codigo:
        raise SystemExit(f"o gh recusou {' '.join(args[:2])}: {dito[:300]}")


def autorizada(cliente, pr):
    repo = cliente.repositorio
    if not porteiro.no_laco(pr, repo) or entrada.permissao_por_id(repo, pr["user"]) not in entrada.PERMISSOES:
        return False
    for evento in reversed(cliente.todas(f"issues/{pr['number']}/events")):
        if evento["event"] == "labeled" and evento["label"]["name"] in porteiro.DE_PR:
            pessoa = evento.get("actor")
            return bool(pessoa) and entrada.permissao_por_id(repo, pessoa) in entrada.PERMISSOES
    return False


def pr_do_ramo(cliente, ramo):
    if not ramo:
        return None
    dono = cliente.repositorio.split("/")[0]
    abertas = cliente.pedir("GET", f"pulls?state=open&head={dono}:{quote(ramo)}&per_page=2")
    if len(abertas) != 1 or abertas[0]["head"]["ref"] != ramo or not autorizada(cliente, abertas[0]):
        return None
    return abertas[0]["number"]


def ler_com_conflito(cliente, numero):
    for _ in range(ESPERA_DO_GITHUB):
        pr = cliente.pedir("GET", f"pulls/{numero}")
        if pr.get("mergeable") is not None:
            return pr
        time.sleep(ESPERA_DO_GITHUB)
    return pr


def execucoes(cliente, fluxo, ramo):
    caminho = f"actions/workflows/{fluxo}/runs?branch={quote(ramo)}&event=pull_request&per_page=100"
    total, pagina = 0, 1
    while total <= laco.VOLTAS:
        lote = cliente.pedir("GET", f"{caminho}&page={pagina}")["workflow_runs"]
        total += sum(uma["conclusion"] != "skipped" for uma in lote)
        if len(lote) < 100:
            break
        pagina += 1
    return total


def veredito_do_head(registros, head):
    todos = com_veredito(registros)
    reprovado = veredito_que_reprova(todos, head)
    if reprovado:
        return reprovado
    return laco.LIMPO if any(not falta_do_head(textos, head, "") for textos in todos) else None


def veto_da_porta(cru, repo):
    faixa = f"origin/{cru['base']['ref']}...{cru['head']['sha']}"
    feito = subprocess.run(["git", "diff", "--raw", "--no-renames", "-z", faixa, "--"], capture_output=True, check=True)
    motivos = vetos(repo, feito.stdout.decode("utf-8", errors="replace"))
    return "a Porta pede conferência manual: " + "; ".join(motivos) if motivos else None


def preso(cru, arquivos, cliente):
    repositorio = cliente.repositorio
    fora = porteiro.da_pr({"pull_request": cru, "repository": cru["base"]["repo"]}, repositorio)

    def confirmar_origem():
        return porteiro.da_implementacao(cru, repositorio, lambda caminho: cliente.pedir("GET", caminho))

    motivo = fora or porteiro.dos_arquivos([{"filename": arquivo} for arquivo in arquivos], confirmar_origem)
    if motivo:
        return motivo
    if cru.get("mergeable") is None:
        return "o GitHub ainda não conseguiu verificar conflitos"
    if not cru["mergeable"]:
        return CONFLITO
    return veto_da_porta(cru, repositorio)


def risco_ou_porta(pr, lote):
    if prova_depois_de_entrar(pr.corpo):
        return MERGE_DO_DONO
    recusa = mescla_provada.recusa(pr)
    if recusa:
        return recusa
    checks = lote["check_runs"]
    if lote.get("total_count", len(checks)) > len(checks):
        return "lista incompleta de checks"
    extras = [c for c in checks if c["name"] not in (*laco.DO_CODIGO, laco.REGISTRO)]
    if any(c["conclusion"] != "skipped" and laco.situacao(c) != laco.VERDE for c in extras):
        return "há checks sem sucesso"
    porta, motivo = porta_do_autor(pr.corpo)
    return None if porta == IDA_E_VOLTA else motivo


def resumo(mensagem):
    return re.sub(r"\s+", " ", " ".join(re.findall(r"(?m)^    - (.+)$", mensagem)))


def ler_estado(cliente, numero):
    cru = ler_com_conflito(cliente, numero)
    pr = pr_lida(ler_pr(cliente, numero), cliente.repositorio, ".")
    head = cru["head"]["sha"]
    if pr.head != head:
        return head, laco.Estado(frozenset(laco.OCUPADA), {}, armada=bool(cru["auto_merge"]))
    lote = cliente.pedir("GET", f"commits/{head}/check-runs?per_page=100")
    checks = lote["check_runs"]
    ok, mensagem = conferir(pr)
    return head, laco.Estado(
        etiquetas=frozenset(etiqueta["name"] for etiqueta in cru["labels"]),
        checks=laco.situacoes(checks),
        veredito=veredito_do_head(pr.registros, head),
        revisoes=execucoes(cliente, "agent-review.yml", cru["head"]["ref"]),
        consertos=execucoes(cliente, "agent-implement-pr.yml", cru["head"]["ref"]),
        preso=preso(cru, pr.arquivos, cliente),
        risco_ou_porta=risco_ou_porta(pr, lote),
        corpo=pr.corpo,
        falta_no_registro=None if ok else resumo(mensagem),
        registros_velhos=laco.registros_velhos(checks),
        armada=bool(cru["auto_merge"]),
    )


def desarmar(vez):
    if vez.estado.armada:
        exigir("pr", "merge", str(vez.numero), "--disable-auto")


def entregar_a_pessoa(vez, motivo, falha=False):
    desarmar(vez)
    etiqueta = "agent:blocked" if falha else "needs-a-human"
    exigir("pr", "edit", str(vez.numero), "--add-label", etiqueta)
    proximo = "O chief deve conferir o motivo e encaminhar a correção ou a revisão manual."
    if vez.estado.risco_ou_porta and motivo == vez.estado.risco_ou_porta:
        proximo = "O chief confere a revisão e a prova; a autorização do merge é do dono."
    exigir("pr", "comment", str(vez.numero), "--body", f"A Fábrica parou aqui: {motivo}. {proximo}")


def veto_da_prova_depois(vez, atual):
    if not prova_depois_de_entrar(atual.get("body")):
        return False
    estado = vez.estado._replace(armada=bool(atual["auto_merge"]))
    entregar_a_pessoa(vez._replace(estado=estado), MERGE_DO_DONO)
    return True


def reexecutar(vez):
    execucoes_velhas = {re.search(r"/runs/(\d+)", um["details_url"])[1] for um in vez.estado.registros_velhos}
    for execucao in sorted(execucoes_velhas):
        if vez.cliente.pedir("GET", f"actions/runs/{execucao}")["run_attempt"] >= TENTATIVAS_DO_REGISTRO:
            entregar_a_pessoa(vez, "o Registro da PR continua vermelho depois de rodar de novo", falha=True)
            return False
        vez.cliente.pedir("POST", f"actions/runs/{execucao}/rerun")
    return True


def juntar(vez):
    if vez.merge != porteiro.LIGADA or vez.estado.armada:
        return
    numero = str(vez.numero)
    atual = vez.cliente.pedir("GET", f"pulls/{numero}")
    if atual["head"]["sha"] != vez.head or atual["state"] != "open" or veto_da_prova_depois(vez, atual):
        return
    if atual["draft"] or atual.get("body") != vez.estado.corpo or not autorizada(vez.cliente, atual):
        return
    if atual["auto_merge"] or any(item["name"] in laco.OCUPADA for item in atual["labels"]):
        return
    alvo = resultado_mescla.vinculo(vez.cliente, atual)
    if alvo and alvo[0] == "invalido":
        return entregar_a_pessoa(vez, "Closes sem entrega integral neste head")
    codigo, dito = gh("pr", "merge", numero, "--auto", "--merge", "--match-head-commit", vez.head)
    depois = vez.cliente.pedir("GET", f"pulls/{numero}")
    if not codigo or depois.get("merged") or depois["auto_merge"]:
        print(resultado_mescla.recibo(vez.cliente, atual, depois))
    elif depois["state"] == "open" and depois["head"]["sha"] == vez.head:
        motivo = dito.splitlines()[-1][:200] if dito else codigo
        entregar_a_pessoa(vez, f"o GitHub recusou o merge automático ({motivo})", falha=True)


def fazer(vez, passo):
    if passo.acao == laco.PESSOA:
        return entregar_a_pessoa(vez, passo.motivo)
    if vez.merge != porteiro.LIGADA or not laco.pode_seguir_armada(vez.estado, passo):
        desarmar(vez)
    if passo.acao in ETIQUETA:
        exigir("pr", "edit", str(vez.numero), "--add-label", ETIQUETA[passo.acao])
    elif passo.acao == laco.REEXECUTAR:
        reexecutar(vez)
    elif passo.acao == laco.JUNTAR:
        juntar(vez)
    return None


def desarmar_saida(cliente, atual, ramo):
    evento = {"pull_request": atual, "repository": atual["base"]["repo"]}
    if porteiro.da_pr(evento, cliente.repositorio) or atual["head"]["ref"] != ramo:
        return
    if atual["auto_merge"] and not any(item["name"] == "agent:loop" for item in atual["labels"]):
        exigir("pr", "merge", str(atual["number"]), "--disable-auto")


def proximo_passo(estado, ambiente):
    passo = laco.decidir(estado)
    if passo.motivo == CONFLITO and ambiente.get("FABRICA_ATUALIZA") == "tudo":
        return laco.Passo(laco.ESPERAR, "aguardando a atualização da branch em conflito")
    return passo


def main(ambiente):
    cliente = Cliente(ambiente)
    if ambiente.get("SAIDA"):
        atual = cliente.pedir("GET", f"pulls/{ambiente['SAIDA']}")
        return desarmar_saida(cliente, atual, ambiente["BRANCH"])
    numero = pr_do_ramo(cliente, ambiente["BRANCH"])
    if numero is None:
        print("Nenhuma PR autorizada neste ramo.")
        return
    head, estado = ler_estado(cliente, numero)
    passo = proximo_passo(estado, ambiente)
    print(f"PR {numero} em {head}: {passo.acao} ({passo.motivo})")
    atual = cliente.pedir("GET", f"pulls/{numero}")
    if not autorizada(cliente, atual):
        return desarmar_saida(cliente, atual, ambiente["BRANCH"])
    if atual["head"]["sha"] == head and atual["head"]["ref"] == ambiente["BRANCH"]:
        vez = Vez(cliente, numero, head, estado, ambiente.get("FABRICA_MERGE"))
        if passo.acao == laco.JUNTAR:
            if veto_da_prova_depois(vez, atual):
                return
            if atual.get("body") != estado.corpo:
                passo = laco.Passo(laco.PESSOA, "o corpo da PR mudou durante a conferência")
        fazer(vez, passo)


if __name__ == "__main__":
    main(dict(os.environ))
