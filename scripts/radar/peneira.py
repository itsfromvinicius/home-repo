import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from scripts.coletor import guarda

FUSO = ZoneInfo("America/Fortaleza")
FRESCA = timedelta(hours=3)
MEMORIA = timedelta(days=7)
POR_DIA = 5
ORDEM = ("noticia", "changelog", "modelo", "release", "post_x", "mercado")
NICHO = re.compile(
    r"\b(agents?|agentic|models?|code|coding|codex|claude|gpt|gemini|gemma|kimi|qwen|glm|deepseek|grok|llms?|api|sdk|cli|mcp)\b",
    re.I,
)
MODELO = re.compile(r"(claude|gpt|gemini|gemma|kimi|qwen|glm|deepseek|grok)[\s\-_]*(?:[a-z]{1,8}[\s\-_]*)?(\d+(?:\.\d+)?)", re.I)


def assunto(item):
    if item["tipo"] == "mercado":
        return item["id"].rsplit(":", 1)[0]
    if item["tipo"] == "release":
        return f"{item['fonte']}:{guarda.momento(item['data'], FUSO):%Y-%m-%d}"
    achado = MODELO.search(item["texto"])
    if achado:
        return f"{achado[1]}-{achado[2]}".lower()
    return " ".join(re.findall(r"\w+", item["texto"].lower()))


def do_nicho(item):
    if item["empresa"] == "SpaceX" or item["tipo"] not in ORDEM:
        return False
    return item["tipo"] in ("release", "modelo") or bool(NICHO.search(item["texto"]))


def fresca(item, agora):
    publicada = guarda.momento(item["data"])
    if not item.get("so_dia"):
        return -timedelta(minutes=10) <= agora - publicada < FRESCA
    if item.get("inicio") or (agora.date() - publicada.date()).days > 1:
        return False
    return agora - guarda.momento(item["visto_em"]) < FRESCA


def escolher(itens, ideias, agora):
    hoje = agora.astimezone(FUSO).date()
    vaga = POR_DIA - sum(guarda.momento(i["criada_em"], FUSO).date() == hoje for i in ideias)
    usados = {i["assunto"] for i in ideias if agora - guarda.momento(i["criada_em"]) < MEMORIA}
    usados_ids = {i["id"] for i in ideias}
    candidatos = [i for i in itens if do_nicho(i) and fresca(i, agora) and i["id"] not in usados_ids]
    candidatos.sort(key=lambda i: guarda.momento(i["data"]), reverse=True)
    candidatos.sort(key=lambda i: ORDEM.index(i["tipo"]))
    novas = []
    for item in candidatos:
        chave = assunto(item)
        if len(novas) >= vaga or chave in usados:
            continue
        usados.add(chave)
        novas.append({**item, "assunto": chave, "criada_em": agora.isoformat(), "para": "home-posts-novos"})
    return novas
