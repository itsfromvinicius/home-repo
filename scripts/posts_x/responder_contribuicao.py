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
    return motivo if len(motivo) <= MAXIMO_MOTIVO else ""


def _fontes(registro, url_post):
    try:
        posts = guarda.ler(registro)
    except (OSError, OverflowError, RecursionError):
        return set()
    return {
        link
        for post in posts
        if post["fonte"] == "x-meu" and isinstance(link := post.get("link"), str) and url_post.fullmatch(link)
    }


def confirmar(pasta, itens, url_post):
    if not any("contribuicao" in item for item in itens):
        return itens
    fontes = _fontes(pasta / "meus-posts.jsonl", url_post)
    for item in itens:
        if motivo := _motivo(item, item.pop("contribuicao", None), fontes):
            item["contribuicao"] = motivo
    return itens
