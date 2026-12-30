from collections import Counter
from itertools import chain, islice

TETO_POR_AUTOR = 2


def autor(post):
    return str(post.get("autor") or "").strip().lstrip("@").casefold()


def intercalar(novos, vistos_hoje, registros, limite):
    tentados = set(vistos_hoje)
    anteriores = {
        numero: autor(r)
        for r in registros
        if r.get("secao") == "marcados" and (numero := r["id"].rsplit(":", 1)[-1]) in tentados
    }
    usados = Counter(anteriores.values())
    voltas = [[] for _ in range(TETO_POR_AUTOR)]
    for post in novos:
        chave = autor(post)
        if chave and usados[chave] < TETO_POR_AUTOR:
            voltas[usados[chave]].append(post)
            usados[chave] += 1
    return list(islice(chain.from_iterable(voltas), max(0, limite)))
