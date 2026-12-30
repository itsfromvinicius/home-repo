import subprocess
import sys

ATIVA = "agent:in-progress"
BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
ETAPAS = {"agent:explore", "agent:research"}
PEDIDOS = ETAPAS | {etapa + "-queued" for etapa in ETAPAS}
ESTADOS = PEDIDOS | {ATIVA, BLOQUEIO, PESSOA, "agent:queued", "agent:implement", "agent:review"}


def trocar(atuais, novo, escrever, *, conflito=False):
    anteriores = ESTADOS & atuais
    if novo not in ESTADOS:
        raise ValueError(novo)
    if PESSOA in anteriores:
        novo = PESSOA
    elif BLOQUEIO in anteriores and not conflito:
        novo = BLOQUEIO
    if novo not in anteriores:
        escrever(True, novo)
    for nome in sorted(anteriores - {novo}):
        escrever(False, nome)
    return novo


def editar(gh, tipo, numero):
    def escrever(adicionar, nome):
        if adicionar:
            gh(tipo, "edit", str(numero), "--add-label", nome)
            return
        comando = (tipo, "edit", str(numero), "--remove-label", nome)
        try:
            gh(*comando)
        except subprocess.CalledProcessError:
            if nome != ATIVA:
                raise
            if nome in ler(gh, tipo, str(numero)):
                gh(*comando)

    return escrever


def na_pr(gh, pr, novo, *, conflito=False):
    atuais = {item["name"] for item in pr["labels"]}
    return trocar(atuais, novo, editar(gh, "pr", pr["number"]), conflito=conflito)


def via_api(pedir, numero, atuais, novo):
    rota = f"issues/{numero}/labels"

    def escrever(adicionar, nome):
        if adicionar:
            pedir("POST", rota, {"labels": [nome]})
        else:
            pedir("DELETE", f"{rota}/{nome}")

    return trocar(atuais, novo, escrever)


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def ler(gh, tipo, numero):
    return set(gh(tipo, "view", numero, "--json", "labels", "--jq", ".labels[].name").splitlines())


def soltar(gh, pr):
    if any(item["name"] == ATIVA for item in pr["labels"]):
        editar(gh, "pr", pr["number"])(False, ATIVA)


def finalizar(numero, head):
    atuais = ler(gh, "pr", numero)
    if ATIVA not in atuais:
        return
    escrever = editar(gh, "pr", numero)
    if head and gh("pr", "view", numero, "--json", "headRefOid", "--jq", ".headRefOid").strip() != head:
        escrever(False, ATIVA)
    else:
        trocar(atuais, BLOQUEIO, escrever)


def main(tipo, numero, novo, *retirar):
    if tipo == "pr" and novo == "falhou":
        return finalizar(numero, *retirar)
    if tipo == "pr" and novo == ATIVA:
        armado = gh("pr", "view", numero, "--json", "autoMergeRequest", "--jq", ".autoMergeRequest != null")
        if armado.strip() == "true":
            gh("pr", "merge", numero, "--disable-auto")
    atuais = ler(gh, tipo, numero)
    escrever = editar(gh, tipo, numero)
    if novo == "retirar":
        for nome in retirar:
            if nome in atuais and nome in ESTADOS - {PESSOA, BLOQUEIO}:
                escrever(False, nome)
        return
    final = trocar(atuais, novo, escrever)
    if novo != final and novo not in {PESSOA, BLOQUEIO}:
        raise SystemExit(f"parada mantida: {final}")


if __name__ == "__main__":
    main(*sys.argv[1:])
