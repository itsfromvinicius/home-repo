import json
from datetime import UTC, datetime, timedelta

from scripts.coletor import guarda
from scripts.radar.fontes import FONTES
from scripts.radar.peneira import FUSO


def _limpo(texto):
    return texto.replace("|", "/").replace("[", "(").replace("]", ")").replace("<", "(").replace(">", ")")


def tabela(pasta, horas=72, agora=None):
    agora = agora or datetime.now(UTC)
    arquivo = pasta / "estado.json"
    fichas = json.loads(arquivo.read_text(encoding="utf-8")).get("fontes", {}) if arquivo.exists() else {}
    recentes = [
        i for i in guarda.ler(pasta / "novidades.jsonl")
        if agora - guarda.momento(i["data"]) < timedelta(hours=horas)
    ]
    linhas = [f"| Empresa | Fonte | Respondeu | Novidades em {horas} h |", "|---|---|---|---|"]
    for fonte in FONTES:
        ficha = fichas.get(fonte.nome, {})
        respondeu = ficha.get("erro") or ("sim" if ficha.get("ok_em") else "não visitada")
        quantas = sum(i["fonte"] == fonte.nome for i in recentes)
        linhas.append(f"| {fonte.empresa} | [{fonte.nome}]({fonte.url}) | {respondeu} | {quantas} |")
    linhas += ["", "Horas no fuso de Fortaleza; `(dia)` quando a fonte só dá a data.", ""]
    for item in sorted(recentes, key=lambda i: i["data"], reverse=True):
        quando = guarda.momento(item["data"])
        hora = f"{quando:%d/%m} (dia)" if item.get("so_dia") else f"{quando.astimezone(FUSO):%d/%m %H:%M}"
        linhas.append(f"- {hora} · {item['empresa']} · {item['tipo']} · [{_limpo(item['texto'])}]({item['link']})")
    return "\n".join(linhas) + "\n"
