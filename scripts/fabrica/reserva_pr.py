import os
import sys
import time
from datetime import datetime

from scripts.fabrica import entrega, estado, partida, pedido_da_pr, porteiro, segunda
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import Cliente, ErroDoGitHub


def contexto_mudou(evento, pr, repo, head=None):
    original = evento["pull_request"]
    if "auto_merge" not in pr:
        raise KeyError("auto_merge")
    if pr["head"]["repo"] is not None and not pr["head"]["repo"]["full_name"]:
        raise ValueError("Origem incompleta")
    if motivo := porteiro.da_pr(dict(evento, pull_request=pr), repo):
        return motivo
    if pr["base"]["ref"] != original["base"]["ref"]:
        return "a base mudou"
    if pr["head"]["sha"] != (head or original["head"]["sha"]):
        return "o head mudou"
    if pr["draft"] != original["draft"]:
        return "o estado de rascunho mudou"
    return None


def estados_da(pr):
    return {m["name"] for m in pr["labels"]} & estado.ESTADOS


def mudou(evento, pr, repo, head=None):
    if motivo := contexto_mudou(evento, pr, repo, head):
        return motivo
    if estados_da(pr) != {estado.ATIVA if head else evento["label"]["name"]}:
        return "o pedido saiu ou outra reserva assumiu"
    return None


def historico_da_marca(cliente, evento, marca):
    numero = evento["pull_request"]["number"]
    return [
        item
        for item in cliente.todas(f"issues/{numero}/events")
        if item["event"] in ("labeled", "unlabeled") and item["label"]["name"] == marca
    ]


def ultima(cliente, evento, marca=None):
    numero = evento["pull_request"]["number"]
    historico = historico_da_marca(cliente, evento, marca or evento["label"]["name"])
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


def sem_pedido_repetido(evento, pr, repo, head):
    pedido = evento["label"]["name"]
    if estados_da(pr) != {estado.ATIVA, pedido} or contexto_mudou(evento, pr, repo, head):
        return pr
    estado.editar(estado.gh, "pr", pr["number"])(False, pedido)
    print(f"#{pr['number']}: retirei {pedido} repetida; esta execução segue")
    return dict(pr, labels=[marca for marca in pr["labels"] if marca["name"] != pedido])


def conferir_ponta(cliente, evento, identidade, head):
    numero = evento["pull_request"]["number"]
    atual = ultima(cliente, evento, estado.ATIVA)
    pr = cliente.pedir("GET", f"pulls/{numero}")
    original = evento["pull_request"]["head"]["sha"]
    atrasada = head != original and pr["head"]["sha"] == original
    vista = original if atrasada else head
    nossa = head and identidade and atual["event"] == "labeled" and str(atual["id"]) == identidade
    if nossa:
        pr = sem_pedido_repetido(evento, pr, cliente.repositorio, vista)
    motivo = mudou(evento, pr, cliente.repositorio, vista)
    if not nossa or motivo:
        raise SystemExit(f"Sem escrita na PR #{numero}: {motivo or 'a reserva mudou'}")
    return None if atrasada else pr


def vigiar(cliente, evento, identidade, head):
    numero = evento["pull_request"]["number"]
    limite = time.monotonic() + 60
    for pausa in (0, 1, 2, 4, 8, 15, 20):
        if pausa:
            if time.monotonic() + pausa >= limite:
                break
            time.sleep(pausa)
        pr = conferir_ponta(cliente, evento, identidade, head)
        if pausa and time.monotonic() >= limite:
            break
        if pr is not None:
            return pr
    raise SystemExit(f"Sem escrita na PR #{numero}: o head mudou; prazo para confirmar a ponta esgotado")


def encerrada_com_bloqueio(cliente, evento, identidade, head):
    ocorrencias = historico_da_marca(cliente, evento, estado.ATIVA)[-2:]
    if [item["event"] for item in ocorrencias] != ["labeled", "unlabeled"] or str(ocorrencias[0]["id"]) != identidade:
        return False
    pr = cliente.pedir("GET", f"pulls/{evento['pull_request']['number']}")
    return estados_da(pr) == {estado.BLOQUEIO} and not contexto_mudou(evento, pr, cliente.repositorio, head)


def concluir(cliente, evento, env, anteriores):
    numero = evento["pull_request"]["number"]
    historico = historico_da_marca(cliente, evento, estado.ATIVA)
    if historico[:-1] != anteriores or not historico or historico[-1]["event"] != "labeled":
        raise RuntimeError("Não confirmei a origem da reserva")
    ativa = historico[-1]
    atual = cliente.pedir("GET", f"pulls/{numero}")
    if motivo := mudou(evento, atual, cliente.repositorio, evento["pull_request"]["head"]["sha"]):
        if ativa == ultima(cliente, evento, estado.ATIVA):
            estado.soltar(estado.gh, atual)
        return motivo
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"identidade={ativa['id']}\nliberado=sim\n")
    return None


def aplicar(cliente, evento, env, pr):
    destino = estado.BLOQUEIO if env["MOTIVO"] else estado.ATIVA
    numero = str(pr["number"])
    if env["LIMPO"]:
        estado.editar(estado.gh, "pr", numero)(False, "agent:review")
        return None
    if pr["auto_merge"]:
        estado.gh("pr", "merge", numero, "--disable-auto")
    anteriores = historico_da_marca(cliente, evento, estado.ATIVA) if destino == estado.ATIVA else []
    if anteriores and anteriores[-1]["event"] == "labeled":
        return "já há uma reserva no histórico"
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if motivo := mudou(evento, pr, cliente.repositorio):
        return motivo
    estado.na_pr(estado.gh, pr, destino, motivo=env["MOTIVO"])
    if destino == estado.BLOQUEIO:
        print("Recusa vigente; chief: confira o log de admissão.")
        return None
    return concluir(cliente, evento, env, anteriores)


def confirmar(cliente, evento, env):
    rota = f"pulls/{evento['pull_request']['number']}"
    if motivo := mudou(evento, cliente.pedir("GET", rota), cliente.repositorio):
        return motivo
    inicio = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{env['GITHUB_RUN_ID']}")["created_at"]
    pedido = ultima(cliente, evento)
    if substituida(pedido, evento, inicio):
        return "a etiqueta foi substituída"
    destino = estado.BLOQUEIO if env["MOTIVO"] else estado.ATIVA
    criar = not env["LIMPO"] and destino not in {m["name"] for m in cliente.todas("labels")}
    if ultima(cliente, evento) != pedido:
        return "a reserva mudou durante a conferência"
    pr = cliente.pedir("GET", rota)
    if motivo := mudou(evento, pr, cliente.repositorio):
        return motivo
    if criar:
        cliente.pedir("POST", "labels", dict(name=destino, color="B60205" if env["MOTIVO"] else "FBCA04"))
        pr = cliente.pedir("GET", rota)
        if motivo := mudou(evento, pr, cliente.repositorio):
            return motivo
    return aplicar(cliente, evento, env, pr)


def falhou(env, pr):
    if not partida.classificar(env, pr["number"]):
        estado.na_pr(estado.gh, pr, estado.BLOQUEIO)


def soltar_substituida(cliente, evento, env):
    if env.get("CANCELADA") != "true":
        return False
    pr = cliente.pedir("GET", f"pulls/{evento['pull_request']['number']}")
    if pr["head"]["sha"] in (env["PONTA"], evento["pull_request"]["head"]["sha"]):
        return False
    ativa = ultima(cliente, evento, estado.ATIVA)
    if ativa["event"] == "labeled" and str(ativa["id"]) == env["IDENTIDADE"]:
        estado.soltar(estado.gh, pr)
    print("Um commit mais novo substituiu a execução cancelada.")
    return True


def concluir_execucao(cliente, evento, env):
    if encerrada_com_bloqueio(cliente, evento, env["IDENTIDADE"], env["PONTA"]):
        print(f"Reserva já encerrada com {estado.BLOQUEIO} nesta execução; nada a soltar.")
        revincular(cliente, evento, env)
        return
    if soltar_substituida(cliente, evento, env):
        return
    pr = vigiar(cliente, evento, env["IDENTIDADE"], env["PONTA"])
    revincular(cliente, evento, env)
    if env["FAILED"] == "true" and env["PONTA"] == evento["pull_request"]["head"]["sha"]:
        falhou(env, pr)
    else:
        estado.soltar(estado.gh, pr)


def revincular(cliente, evento, env):
    if env["FAILED"] != "true":
        entrega.tentar_revincular(cliente, evento["pull_request"]["number"], env["GITHUB_RUN_ID"], env["PONTA"])


def depois_da_reserva(evento, env, etapa):
    cliente = Cliente(env)
    if env.get("LIBERAR", "success") != "success":
        partida.corrigir(cliente, partida.do_evento(env, evento))
        return
    if env.get("PRONTA") == "sim":
        evento["pull_request"]["draft"] = False
    if "fim" in etapa:
        concluir_execucao(cliente, evento, env)
    else:
        vigiar(cliente, evento, env["IDENTIDADE"], env["PONTA"])


def main(env, etapa=None):
    evento = (pedido_da_pr.ler if etapa else pedido_da_pr.com_quem_pediu)(env)
    if etapa:
        depois_da_reserva(evento, env, etapa)
        return
    saidas = [env[k] for k in ("LIBERADO", "LIMPO", "MOTIVO") if env[k]]
    if len(saidas) != 1 or (not env["MOTIVO"] and saidas[0] != "sim"):
        raise ValueError("Resultado de admissão ausente ou ambíguo")
    motivo = porteiro.do_pedido(evento, env["GITHUB_REPOSITORY"]) or confirmar(Cliente(env), evento, env)
    if motivo:
        print(f"Aviso obsoleto: {motivo}; sem despacho.")
    elif env["LIBERADO"] and evento["label"]["name"] == "agent:review":
        dizer_o_motivo_da_segunda(Cliente(env), evento["pull_request"])


def dizer_o_motivo_da_segunda(cliente, pr):
    try:
        segunda.anunciar(cliente, pr)
    except ErroDoGitHub as erro:
        print(f"::warning::não escrevi o motivo da segunda revisão: {erro}")


if __name__ == "__main__":
    main(rt.entrar(os.environ), sys.argv[1:])
