import html
import re
from datetime import UTC, timedelta
from hashlib import sha256

from scripts.coletor import filtro, guarda, segredo

IDADES = {"chegada": timedelta(0), "24h": timedelta(days=1), "7d": timedelta(days=7), "30d": timedelta(days=30)}
FOLGA = timedelta(hours=26)
HORA = timedelta(hours=1)
FOLGA_1H = HORA + timedelta(minutes=5)
METRICAS = {
    "visualizacoes": ("impression_count",),
    "curtidas": ("like_count",),
    "respostas": ("reply_count",),
    "reposts": ("repost_count", "retweet_count"),
    "citacoes": ("quote_count",),
    "salvos": ("bookmark_count",),
    "cliques_no_link": ("url_link_clicks",),
    "cliques_no_perfil": ("user_profile_clicks",),
}
OBRIGATORIAS = ("visualizacoes", "curtidas", "respostas", "reposts")
LINK_DE_POST = re.compile(r"https://(?:x|twitter)\.com/\w+/status/\d+")


def hora(quando):
    return f"{quando.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


def _texto(item):
    longo = item.get("note_post") or item.get("note_tweet") or {}
    return html.unescape(longo.get("text") or item["text"])


def _tipo(item):
    if item["conversation_id"] != item["id"]:
        return "resposta" if item["text"].startswith("@") else "fio"
    urls = item.get("entities", {}).get("urls", [])
    return "citacao" if any(LINK_DE_POST.match(url.get("expanded_url", "")) for url in urls) else "post"


def _tipo_retrato(item, tipo):
    referencias = {ref["type"] for ref in item.get("referenced_tweets", [])}
    if "replied_to" in referencias:
        return "fio" if item.get("author_id") and item["author_id"] == item.get("in_reply_to_user_id") else "resposta"
    return "citacao" if "quoted" in referencias else tipo


def registro(item):
    guarda.momento(item["created_at"])
    tipo = _tipo(item)
    return {
        "id": f"x:{item['id']}",
        "fonte": "x",
        "data": item["created_at"],
        "tipo": tipo,
        "tipo_retrato": _tipo_retrato(item, tipo),
        "texto": segredo.sem_segredo(_texto(item)),
        "link": f"https://x.com/i/status/{item['id']}",
        "midia": bool(item.get("attachments")),
        "video": item.get("video", False),
        "conversa": f"x:{item['conversation_id']}",
    }


def mencao(item):
    guarda.momento(item["created_at"])
    return {
        "id": f"x:mencao:{sha256(item['id'].encode()).hexdigest()[:20]}",
        "fonte": "x",
        "data": item["created_at"],
        "tipo": "mencao",
        "texto": filtro.sem_perfil(segredo.sem_segredo(_texto(item))),
    }


def _marca_e_idade(item, marca, agora):
    idade = agora - guarda.momento(item["created_at"])
    horas = int(idade / HORA)
    if marca == "1h":
        return (marca if HORA <= idade <= HORA + FOLGA_1H else f"atraso-{horas}h"), horas
    no_prazo = marca == "historico" or IDADES[marca] <= idade <= IDADES[marca] + FOLGA
    return (marca if no_prazo else f"{horas}h"), horas


def medicao(item, marca, agora):
    contagens = {**item.get("public_metrics", {}), **item.get("non_public_metrics", {})}
    numeros = {
        nome: next(contagens[chave] for chave in chaves if chave in contagens)
        for nome, chaves in METRICAS.items()
        if any(chave in contagens for chave in chaves)
    }
    faltam = [nome for nome in OBRIGATORIAS if nome not in numeros]
    if faltam:
        raise ValueError(f"o X não mandou {', '.join(faltam)}")
    marca, horas = _marca_e_idade(item, marca, agora)
    return {
        "id": f"x:{item['id']}:{marca}",
        "fonte": "x",
        "data": hora(agora),
        "texto": "",
        "post": f"x:{item['id']}",
        "marca": marca,
        "idade_h": horas,
        "metricas": numeros,
    }


def catalogo(posts, medicoes, trocar):
    por_post = {}
    for medida in medicoes:
        por_post.setdefault(medida["post"], {})[medida["marca"]] = medida
    for post in posts:
        medidas = por_post.get(post["id"])
        if medidas:
            ultima = max(medidas.values(), key=lambda medida: medida["data"])
            yield {
                "id": post["id"],
                "rede": "x",
                "url": post["link"],
                "data": post["data"],
                "formato": post["tipo"],
                "midia": post["midia"],
                "texto": trocar(filtro.sem_perfil(post["texto"])),
                "metricas": ultima["metricas"],
                "medido_em": ultima["data"],
                "por_idade": {
                    marca: {"idade_h": medida["idade_h"], **medida["metricas"]} for marca, medida in medidas.items()
                },
            }
