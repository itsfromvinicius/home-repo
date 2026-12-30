import subprocess
import sys

ATIVA = "agent:in-progress"
BLOQUEIO = "agent:blocked"
PESSOA = "needs-a-human"
ESTADOS = {ATIVA, BLOQUEIO, PESSOA, "agent:queued", "agent:explore", "agent:implement", "agent:review"}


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
        gh(tipo, "edit", str(numero), "--add-label" if adicionar else "--remove-label", nome)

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


def main(tipo, numero, novo, *retirar):
    atuais = set(gh(tipo, "view", numero, "--json", "labels", "--jq", ".labels[].name").splitlines())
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
