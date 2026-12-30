from scripts.coletor import guarda

MAXIMO_MOTIVO = 120


def _motivo(item, ficha, fontes):
    if not isinstance(ficha, dict) or not isinstance(ficha.get("motivo"), str):
        return ""
    tipo, fonte = ficha.get("tipo"), ficha.get("fonte")
    if tipo not in ("reply", "quote") or not isinstance(fonte, str) or fonte not in fontes:
        return ""
    if tipo in item["abertos"] or not item["rascunhos"].get(tipo, "").strip():
        return ""
    motivo = " ".join(ficha["motivo"].split())
    return motivo if 0 < len(motivo) <= MAXIMO_MOTIVO else ""


def confirmar(pasta, itens, url_post):
    if not any("contribuicao" in item for item in itens):
        return itens
    fontes = {
        link
        for post in guarda.ler(pasta / "meus-posts.jsonl")
        if post["fonte"] == "x-meu" and isinstance(link := post.get("link"), str) and url_post.fullmatch(link)
    }
    for item in itens:
        if motivo := _motivo(item, item.pop("contribuicao", None), fontes):
            item["contribuicao"] = motivo
    return itens
