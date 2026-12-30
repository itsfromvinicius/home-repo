import json
import os
from datetime import datetime
from pathlib import Path

from scripts.fabrica import estado, porteiro
from scripts.freios.github_api import Cliente


def mudou(evento, pr, repo):
    original = evento["pull_request"]
    if motivo := porteiro.da_pr(dict(evento, pull_request=pr), repo):
        return motivo
    if pr["base"]["ref"] != original["base"]["ref"]:
        return "a base mudou"
    if pr["head"]["sha"] != original["head"]["sha"]:
        return "o head mudou"
    if pr["draft"] != original["draft"]:
        return "o estado de rascunho mudou"
    if {m["name"] for m in pr["labels"]} & estado.ESTADOS != {evento["label"]["name"]}:
        return "o pedido saiu ou outra reserva assumiu"
    return None


def ultima(cliente, evento):
    numero = evento["pull_request"]["number"]
    historico = [
        item
        for item in cliente.todas(f"issues/{numero}/events")
        if item["event"] in ("labeled", "unlabeled") and item["label"]["name"] == evento["label"]["name"]
    ]
    if not historico:
        raise RuntimeError(f"Não encontrei a origem da reserva da PR #{numero}")
    atual = historico[-1]
    if any(item["event"] == "labeled" and item["created_at"] == atual["created_at"] for item in historico[:-1]):
        raise RuntimeError(f"Reservas da PR #{numero} indistinguíveis no mesmo segundo")
    return atual


def substituida(item, evento, inicio):
    return (
        item["event"] != "labeled"
        or item["actor"]["id"] != evento["sender"]["id"]
        or datetime.fromisoformat(item["created_at"]) > datetime.fromisoformat(inicio)
    )


def preparar(cliente, evento, env):
    if env["LIMPO"]:
        return None, None
    destino = estado.BLOQUEIO if env["MOTIVO"] else estado.ATIVA
    criar = destino not in {m["name"] for m in cliente.todas("labels")}
    if not env["MOTIVO"]:
        return criar, None
    pr = evento["pull_request"]
    texto = (
        f"<!-- fabrica:recusa {env['GITHUB_RUN_ID']} -->\n**Estado da PR** · `{pr['head']['sha']}`\n\n"
        f"- Motivo: {env['MOTIVO']}\n- Quem resolve: chief\n"
        "- Próxima ação: confira o último parecer e encaminhe o conserto ou a revisão manual."
    )
    comentarios = cliente.todas(f"issues/{pr['number']}/comments")
    return criar, None if any(c["body"] == texto for c in comentarios) else texto


def aplicar(cliente, pr, env, preparo):
    numero = str(pr["number"])
    if env["LIMPO"]:
        estado.editar(estado.gh, "pr", numero)(False, "agent:review")
        return
    criar, texto = preparo
    destino = estado.BLOQUEIO if env["MOTIVO"] else estado.ATIVA
    if criar:
        cliente.pedir("POST", "labels", dict(name=destino, color="B60205" if env["MOTIVO"] else "FBCA04"))
    if texto:
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    if pr.get("auto_merge"):
        estado.gh("pr", "merge", numero, "--disable-auto")
    estado.na_pr(estado.gh, pr, destino)
    if destino == estado.ATIVA:
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
            saida.write("liberado=sim\n")


def confirmar(cliente, evento, env):
    rota = f"pulls/{evento['pull_request']['number']}"
    if motivo := mudou(evento, cliente.pedir("GET", rota), cliente.repositorio):
        return motivo
    inicio = cliente.pedir("GET", f"actions/runs/{env['GITHUB_RUN_ID']}")["created_at"]
    pedido = ultima(cliente, evento)
    if substituida(pedido, evento, inicio):
        return "a etiqueta foi substituída"
    preparo = preparar(cliente, evento, env)
    if ultima(cliente, evento) != pedido:
        return "a reserva mudou durante a conferência"
    pr = cliente.pedir("GET", rota)
    if motivo := mudou(evento, pr, cliente.repositorio):
        return motivo
    aplicar(cliente, pr, env, preparo)
    return None


def main(env):
    evento = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if sum(bool(env[k]) for k in ("LIBERADO", "LIMPO", "MOTIVO")) != 1 or (env["LIBERADO"] or env["LIMPO"]) not in (
        "",
        "sim",
    ):
        raise ValueError("Resultado de admissão ausente ou ambíguo")
    motivo = porteiro.do_pedido(evento, env["GITHUB_REPOSITORY"]) or confirmar(Cliente(env), evento, env)
    if motivo:
        print(f"Aviso obsoleto: {motivo}; nenhuma ação.")


if __name__ == "__main__":
    main(os.environ)
