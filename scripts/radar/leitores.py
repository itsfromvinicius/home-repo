import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

PREVIA = re.compile(r"alpha|beta|nightly|preview|[-.]rc\.?\d|-dev\b", re.I)
SO_DIA = re.compile(r"\d{4}-\d\d-\d\d")
MUDOU = 0.10
VOLUME = 10_000
VOLUME_DE_SALTO = 50_000


def data_de(texto):
    texto = (texto or "").strip()
    try:
        if texto[:4].isdigit():
            quando = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        else:
            quando = parsedate_to_datetime(texto)
    except ValueError:
        return None
    return quando.replace(tzinfo=quando.tzinfo or UTC).astimezone(UTC)


def item(ident, titulo, link, data):
    quando = data_de(data)
    titulo = " ".join((titulo or "").split())[:300]
    if not (quando and titulo and str(link).startswith("https://")):
        return None
    f"{ident}{titulo}{link}".encode()
    return {"id": ident, "texto": titulo, "link": link, "data": quando.isoformat(), "so_dia": False}


def _filhos(no):
    return {filho.tag.rsplit("}", 1)[-1]: filho for filho in reversed(list(no))}


def _so_dia(achado):
    return achado and {**achado, "so_dia": True}


def feed(corpo, fonte):
    achados = []
    for no in ET.fromstring(corpo.strip()).iter():
        if no.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        campos = _filhos(no)
        texto = {nome: (campo.text or "").strip() for nome, campo in campos.items()}
        link = texto.get("link") or (campos["link"].get("href") if "link" in campos else "")
        titulo = texto.get("title", "")
        if fonte.tipo == "release":
            if PREVIA.search(titulo):
                continue
            titulo = f"{fonte.nome} {titulo}"
        data = texto.get("pubDate") or texto.get("published") or texto.get("updated")
        achados.append(item(f"{fonte.nome}:{texto.get('guid') or texto.get('id') or link}", titulo, link, data))
    return [achado for achado in achados if achado]


def hf(corpo, fonte):
    achados = [
        item(f"hf:{m['id']}", m["id"], f"https://huggingface.co/{m['id']}", m.get("createdAt"))
        for m in json.loads(corpo)
        if not m.get("private")
    ]
    return [achado for achado in achados if achado]


def spacex(corpo, fonte):
    achados = [
        _so_dia(item(f"spacex:{u['updateId']}", u.get("title"), f"https://www.spacex.com/updates#{u['updateId']}",
                     u.get("date")))
        for u in json.loads(corpo)
    ]
    return [achado for achado in achados if achado]


def sitemap(corpo, prefixos):
    paginas = []
    for no in ET.fromstring(corpo.strip()):
        texto = {nome: (campo.text or "").strip() for nome, campo in _filhos(no).items()}
        link, mudou = texto.get("loc", ""), data_de(texto.get("lastmod"))
        if mudou and any(prefixo in link for prefixo in prefixos):
            paginas.append((link, mudou))
    return paginas


def pagina(corpo, link):
    titulo = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', corpo)
    data = re.search(r'(?:datePublished|article:published_time)[^0-9<]{0,40}(\d{4}-\d\d-\d\d)', corpo)
    if not (titulo and data and SO_DIA.fullmatch(data[1])):
        return None
    return _so_dia(item(link, html.unescape(titulo[1]), link, data[1]))


def _mudanca(mercado):
    dia = float(mercado.get("volume24hr") or 0)
    semana = float(mercado.get("volume1wk") or 0)
    preco = abs(float(mercado.get("oneDayPriceChange") or 0)) >= MUDOU and dia >= VOLUME
    salto = dia >= VOLUME_DE_SALTO and semana > 0 and dia >= 3 * semana / 7
    return preco or salto


def _mercado(mercado, agora):
    nomes, precos = json.loads(mercado["outcomes"]), json.loads(mercado["outcomePrices"])
    ontem = float(mercado.get("oneDayPriceChange") or 0)
    texto = (
        f"{mercado['question']} O mercado dá {float(precos[0]):.0%} para \"{nomes[0]}\" "
        f"às {agora:%H:%M} UTC de {agora:%d/%m} ({ontem * 100:+.0f} pontos em 24 h, "
        f"US$ {float(mercado.get('volume24hr') or 0):,.0f} negociados)."
    )
    ident = f"polymarket:{mercado['id']}:{agora - timedelta(hours=3):%Y-%m-%d}"
    return item(ident, texto, f"https://gamma-api.polymarket.com/markets/{mercado['id']}", agora.isoformat())


def polymarket(corpo, fonte, agora=None):
    agora = agora or datetime.now(UTC)
    achados = [
        _mercado(mercado, agora)
        for evento in json.loads(corpo)
        for mercado in evento.get("markets", [])
        if not mercado.get("closed") and mercado.get("outcomePrices") and _mudanca(mercado)
    ]
    return [achado for achado in achados if achado]


def posts_x(corpo, contas):
    achados = []
    for linha in corpo.splitlines():
        try:
            post = json.loads(linha)
            if post["secao"] not in ("marcados", "seguindo") or post["autor"] not in contas:
                continue
            numero = post["link"].rstrip("/").rsplit("/", 1)[-1]
            achado = item(f"x:{numero}", post["texto"], post["link"], post["data"])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if achado:
            achados.append({**achado, "fonte": f"x-{post['autor']}", "empresa": contas[post["autor"]], "tipo": "post_x"})
    return achados
