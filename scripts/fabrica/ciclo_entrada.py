import json
import re

from scripts.fabrica import medicao
from scripts.freios.instalar import Falha

ETAPAS = ("implement", "review", "fix")
FONTES = ("reabertura", "reversao")
OBRIGATORIOS = {
    "issue_aberta": ("issue",),
    "issue_fechada": ("issue",),
    "issue_reaberta": ("issue",),
    "criterio": ("issue", "versao"),
    "pr_aberta": ("pr", "sha"),
    "commit": ("pr", "sha"),
    "mudancas_pedidas": ("pr", "sha"),
    "pr_fechada": ("pr",),
    "pr_reaberta": ("pr",),
    "pr_mesclada": ("pr", "sha"),
    "reversao": ("pr",),
    "entrega_integral": ("issue", "pr"),
    "prova": ("issue", "sha", "versao", "resultado"),
    "etapa": ("nome", "execucao", "tentativa", "resultado"),
}
OPCIONAIS = {"pr_aberta": ("issues",), "etapa": ("issues", "pr", "sha", "inicio")}
RESULTADOS = {"etapa": ("sucesso", "falha", "mudancas", "cancelado"), "prova": ("passou", "falhou")}


def natural(valor):
    return type(valor) is int and valor > 0


def casa(padrao):
    return lambda valor: isinstance(valor, str) and re.fullmatch(padrao, valor) is not None


CAMPOS = {
    "issue": natural,
    "pr": natural,
    "execucao": natural,
    "tentativa": natural,
    "issues": lambda valor: isinstance(valor, list) and all(map(natural, valor)),
    "sha": casa("[0-9a-f]{40}"),
    "versao": casa("[A-Za-z0-9._-]{1,40}"),
    "nome": lambda valor: valor in ETAPAS,
}


def exigir(condicao, mensagem):
    if not condicao:
        raise Falha(mensagem)


def data(texto, onde):
    try:
        return medicao.instante(texto)
    except (AttributeError, TypeError, ValueError):
        raise Falha(f"{onde}: data inválida") from None


def evento(bruto, posicao):
    onde = f"evento {posicao}"
    exigir(isinstance(bruto, dict) and bruto.get("tipo") in tuple(OBRIGATORIOS), f"{onde}: tipo desconhecido")
    tipo = bruto["tipo"]
    pedidos = {"tipo", "quando", *OBRIGATORIOS[tipo]}
    aceitos = pedidos | set(OPCIONAIS.get(tipo, ()))
    exigir(pedidos <= bruto.keys(), f"{onde} ({tipo}): falta {', '.join(sorted(pedidos - bruto.keys()))}")
    exigir(bruto.keys() <= aceitos, f"{onde} ({tipo}): só aceita {', '.join(sorted(aceitos))}")
    for campo, valor in bruto.items():
        if campo == "resultado":
            exigir(valor in RESULTADOS[tipo], f"{onde} ({tipo}): resultado inválido")
        elif campo in CAMPOS:
            exigir(CAMPOS[campo](valor), f"{onde} ({tipo}): {campo} inválido")
    lido = {**bruto, "quando": data(bruto["quando"], onde)}
    if "inicio" in bruto:
        lido["inicio"] = data(bruto["inicio"], onde)
        exigir(lido["inicio"] <= lido["quando"], f"{onde} ({tipo}): início depois do fim")
    return lido


def validar(dados):
    chaves = {"observado_ate", "prazo_sem_avanco_horas", "eventos"}
    exigir(
        isinstance(dados, dict) and chaves <= dados.keys() <= chaves | {"fontes_completas"},
        "a entrada pede observado_ate, prazo_sem_avanco_horas, eventos e, se houver, fontes_completas",
    )
    exigir(natural(dados["prazo_sem_avanco_horas"]), "prazo_sem_avanco_horas precisa ser inteiro maior que zero")
    fontes = dados.get("fontes_completas", [])
    exigir(isinstance(fontes, list) and all(um in FONTES for um in fontes), "fontes_completas: reabertura, reversao")
    exigir(isinstance(dados["eventos"], list), "eventos precisa ser uma lista")
    corte = data(dados["observado_ate"], "observado_ate")
    lidos = [evento(bruto, posicao) for posicao, bruto in enumerate(dados["eventos"], 1)]
    dentro = sorted((um for um in lidos if um["quando"] <= corte), key=lambda um: um["quando"])
    return {
        "corte": corte,
        "prazo_h": dados["prazo_sem_avanco_horas"],
        "fontes": set(fontes),
        "eventos": dentro,
        "depois_do_corte": len(lidos) - len(dentro),
    }


def ler(caminho):
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            return validar(json.load(arquivo))
    except (OSError, ValueError) as erro:
        raise Falha(f"não li a entrada: {type(erro).__name__}") from None
