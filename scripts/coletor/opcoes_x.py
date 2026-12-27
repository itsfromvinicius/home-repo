import hashlib
import re

VERSAO = re.compile(r"[a-z0-9-]{1,40}")
BOTOES = ("reply", "quote")


def _opcoes(item, tipo):
    lista = (item.get("opcoes") or {}).get(tipo) or ([{"texto": item[tipo]}] if item.get(tipo) else [])
    feitas = []
    for opcao in lista[:3]:
        versao = str(opcao.get("versao") or "")
        if not VERSAO.fullmatch(versao):
            versao = hashlib.sha256(opcao["texto"].encode()).hexdigest()[:12]
        feitas.append({"versao": versao, "texto": opcao["texto"]})
    return feitas


def _com(item, listas):
    espelhos = {tipo: listas[tipo][0]["texto"] if listas.get(tipo) else "" for tipo in BOTOES}
    return item | espelhos | {"opcoes": {tipo: lista for tipo, lista in listas.items() if lista}}


def montar(item, textos):
    listas = {
        tipo: [{"versao": f"r{n}", "texto": t} for n, t in enumerate(textos.get(tipo, [])[:3], 1)] for tipo in BOTOES
    }
    return _com(item, listas)


def refazer(item, devolvida, texto):
    tipo, versao = devolvida["tipo"], devolvida["versao"]
    listas = {t: _opcoes(item, t) for t in BOTOES}
    if devolvida["id"] != item["id"] or versao not in [o["versao"] for o in listas.get(tipo, [])]:
        return item
    usadas = [int(m[1]) for o in listas[tipo] if (m := re.fullmatch(r"r(\d+)", o["versao"]))]
    nova = {"versao": f"r{max(usadas, default=0) + 1}", "texto": texto}
    listas[tipo] = [nova if o["versao"] == versao else o for o in listas[tipo]]
    return _com(item, listas)
