from datetime import timedelta
from zoneinfo import ZoneInfo

from scripts.coletor import guarda, seu_dia

VALIDADE_DO_BOOKMARK = timedelta(days=7)
MAXIMO_DE_BOOKMARKS = 3


def _salvos(registros, agora):
    salvos = [
        r
        for r in registros
        if r["secao"] == "bookmarks" and guarda.momento(r["visto_em"]) + VALIDADE_DO_BOOKMARK >= agora
    ]
    return [
        {
            "id": "salvo-" + r["id"].rsplit(":", 1)[1],
            "tipo": "bookmark",
            "pergunta": f"O que fez você salvar este post de @{r['autor']}?",
            "links": [r["link"]],
            "data": r["data"][:10],
            "validade": (guarda.momento(r["visto_em"]) + VALIDADE_DO_BOOKMARK).date().isoformat(),
        }
        for r in sorted(salvos, key=lambda r: r["visto_em"], reverse=True)[:MAXIMO_DE_BOOKMARKS]
    ]


def montar(persona, agora):
    registros = guarda.ler(persona / "bruto/x-robo.jsonl")
    if not registros:
        return 0
    dia = agora.astimezone(ZoneInfo((persona / "fuso.txt").read_text(encoding="utf-8").strip())).date()
    ganchos = _salvos(registros, agora)
    seu_dia.gravar(guarda.pasta_privada(persona / "seu-dia"), dia, {"ganchos": ganchos})
    return len(ganchos)
