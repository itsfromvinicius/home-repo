import re
from pathlib import Path

from scripts.fabrica import laco, recibo
from scripts.freios.github_api import QUEM_REGISTRA

PARECER = re.compile(r"<!-- factory:reviewed ([0-9a-f]{40}) -->")
EXECUCAO = re.compile(r"/actions/runs/(\d+)")
MARCA = "<!-- fabrica:segunda {} -->"
PEDIDA = re.compile(r"<!-- fabrica:segunda ([0-9a-f]{40}) -->")
PEDE_SEGUNDA = "- Pede segunda revisão: "
REPETIDA = "revisão já iniciada sem CLEAN válido neste commit"
SEM_MOTIVO = (
    "segunda revisão sem motivo: nenhum código mudou depois da primeira; "
    "prove o conserto com um teste ou leve uma pergunta ao dono"
)
CHEIA = 300
TESTES_DE_TELA = (".test.cjs", ".test.mjs", ".test.ts")


def de_teste(nome):
    return nome.startswith("scripts/") and Path(nome).name.startswith("test_") and nome.endswith(".py")


def e_codigo(nome):
    return not (nome.lower().endswith((".md", *TESTES_DE_TELA)) or de_teste(nome))


def da_casa(comentarios):
    for item in comentarios:
        do_robo = (item.get("user") or {}).get("login") == recibo.BOT
        if do_robo or item.get("author_association") in QUEM_REGISTRA:
            yield item


def lidos_pela_revisao(comentarios):
    vistos, revisoes = [], set()
    for item in comentarios:
        texto = item.get("body") or ""
        if lidos := PARECER.findall(texto):
            revisoes.update(EXECUCAO.findall(texto))
        guardadas = recibo.esperam_sim_do_fluxo([item])
        vistos += lidos + [achada[1] for achada in guardadas if achada[3] in revisoes]
    return vistos


def so_o_mudado(patch):
    return [linha for linha in patch.splitlines() if linha.startswith(("+", "-"))]


def codigo_da_proposta(cliente, base, sha):
    arquivos = cliente.pedir("GET", f"compare/{base}...{sha}")["files"]
    if len(arquivos) >= CHEIA:
        return None
    return {
        um["filename"]: so_o_mudado(um["patch"]) if "patch" in um else um.get("sha")
        for um in arquivos
        if e_codigo(um["filename"])
    }


def codigo_novo(cliente, pr, lido):
    base = (pr.get("base") or {}).get("ref") or "main"
    antes = codigo_da_proposta(cliente, base, lido)
    depois = codigo_da_proposta(cliente, base, pr["head"]["sha"])
    if antes is None or depois is None:
        return "a proposta tem arquivos demais para comparar com a primeira revisão"
    mudados = sorted(nome for nome in antes.keys() | depois.keys() if antes.get(nome) != depois.get(nome))
    return f"código novo sem prova depois da primeira, em {mudados[0]}" if mudados else None


def pedida_pela_primeira(itens):
    textos = [item.get("body") or "" for item in da_casa(itens)]
    return any(PEDIDA.search(t) or any(um.startswith(PEDE_SEGUNDA) for um in t.splitlines()) for t in textos)


def motivo(cliente, pr):
    comentarios = list(da_casa(cliente.todas(f"issues/{pr['number']}/comments")))
    head = pr["head"]["sha"]
    if pedida_pela_primeira([*comentarios, *cliente.todas(f"pulls/{pr['number']}/reviews")]):
        return "conserto sério na primeira revisão"
    vistos = lidos_pela_revisao(comentarios)
    if not vistos:
        return ""
    return None if head in vistos else codigo_novo(cliente, pr, vistos[-1])


def recusa(cliente, pr, revisoes, manual):
    if manual and laco.no_commit(revisoes, pr):
        return REPETIDA
    if laco.acabou(revisoes):
        return f"teto de rodadas da PR atingido: {laco.SEM_TERCEIRA}"
    com_parecer = any(rodada.publicada for rodada in revisoes)
    return SEM_MOTIVO if com_parecer and motivo(cliente, pr) is None else None


def anunciar(cliente, pr):
    if dito := motivo(cliente, pr):
        corpo = {"body": f"Segunda e última revisão. Motivo: {dito}."}
        cliente.pedir("POST", f"issues/{pr['number']}/comments", corpo)
