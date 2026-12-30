import json
from datetime import timedelta
from statistics import median

from scripts.aprender import banco as leitura_diaria
from scripts.coletor import guarda, ideias

JANELA = timedelta(days=30)
FAIXAS = {
    "24h": ("24h", 24, 50),
    "24–27h": ("24h", 24, 27),
    "7d": ("7d", 168, 194),
    "30d": ("30d", 720, 746),
}
AMOSTRA_PEQUENA = 8
MOSTRADOS = 10
AVISO = "veio de conversa privada"


def _posts(catalogo):
    if not catalogo.exists():
        return []
    posts = [json.loads(linha) for linha in catalogo.read_text(encoding="utf-8").split("\n") if linha]
    return [post for post in posts if post.get("rede") == "x"]


def classificar(posts, faixa="24h"):
    if not posts:
        return {}
    marca, inicio, limite = FAIXAS[faixa]
    fim = max(guarda.momento(post["medido_em"]) for post in posts)
    tipos = {}
    for post in posts:
        marco = guarda.momento(post["data"]) + timedelta(hours=inicio)
        if not timedelta(0) <= fim - marco <= JANELA:
            continue
        grupo = tipos.setdefault(post["formato"], {"elegiveis": 0, "leituras": []})
        grupo["elegiveis"] += 1
        medida = post.get("por_idade", {}).get(marca, {})
        idade = medida.get("idade_h")
        if isinstance(idade, int) and inicio <= idade <= limite and isinstance(medida.get("visualizacoes"), int):
            ficha = {chave: post[chave] for chave in ("id", "data", "texto", "url", "formato") if chave in post}
            grupo["leituras"].append(ficha | {"metricas": medida})
    for grupo in tipos.values():
        leituras = grupo["leituras"]
        grupo["amostra"] = len(leituras)
        if len(leituras) >= AMOSTRA_PEQUENA:
            grupo.update(_separar(leituras))
    return tipos


def _vistas(post):
    return post["metricas"]["visualizacoes"]


def _separar(posts):
    ordem = sorted(posts, key=_vistas, reverse=True)
    quarto = -(-len(ordem) // 4)
    alto, baixo = _vistas(ordem[quarto - 1]), _vistas(ordem[-quarto])
    return {
        "mediana": median(map(_vistas, ordem)),
        "corte": alto,
        "certo": [post for post in ordem if _vistas(post) >= alto and alto > baixo],
        "errado": [post for post in reversed(ordem) if _vistas(post) <= baixo and alto > baixo],
    }


def _linha(post):
    texto = " ".join(post["texto"].split())[:140]
    medida = post["metricas"]
    nomes = {
        "curtidas": "curtidas",
        "salvos": "salvos",
        "respostas": "respostas",
        "reposts": "reposts",
        "citacoes": "citações",
    }
    sinais = [f"{medida[chave]} {nome}" for chave, nome in nomes.items() if medida.get(chave) is not None]
    if medida.get("seguidores_atribuidos") is not None:
        sinais.append(f"{medida['seguidores_atribuidos']} seguidores atribuídos")
    if medida.get("retencao") is not None:
        sinais.append(f"retenção: {medida['retencao']}")
    dados = ", ".join([f"{_vistas(post)} visualizações às {medida['idade_h']}h", *sinais])
    return f"- {dados}, {post['data'][:10]}: {texto} ({post.get('url', post['id'])})"


def pagina(faixas):
    linhas = [
        "# Resultados por formato e idade",
        "",
        "Entram os posts que atingiram cada marco nos últimos 30 dias do catálogo.",
        "Cobertura: leituras com visualizações / elegíveis. Idades em horas completas.",
        "A variação de seguidores da conta não é atribuída aos posts.",
    ]
    for faixa, tipos in faixas.items():
        _, inicio, limite = FAIXAS[faixa]
        linhas += ["", f"## {faixa} ({inicio} a {limite} horas)"]
        for tipo, grupo in sorted(tipos.items()):
            linhas += _grupo(tipo, grupo)
    return "\n".join(linhas) + "\n"


def _grupo(tipo, grupo):
    n = grupo["amostra"]
    linhas = ["", f"### {tipo} · cobertura {n}/{grupo['elegiveis']} · sem leitura válida: {grupo['elegiveis'] - n}", ""]
    if n < AMOSTRA_PEQUENA:
        return linhas + ["Poucos dados para classificar.", ""] + [_linha(p) for p in grupo["leituras"]]
    linhas.append(f"Mediana {grupo['mediana']:g}; entra nos 25% com {grupo['corte']} (corte superior).")
    for titulo, chave in (("Renderam mais", "certo"), ("Renderam menos", "errado")):
        linhas += ["", f"#### {titulo} ({len(grupo[chave])} de {n})", ""]
        linhas += [_linha(post) for post in grupo[chave][:MOSTRADOS]]
    return linhas


def banco(guardadas, da_voz=()):
    linhas = ["# Ideias guardadas"]
    guardadas = [ideia for ideia in guardadas if ideia.get("id") not in {nova["id"] for nova in da_voz}]
    if da_voz:
        linhas += ["", leitura_diaria.pagina(da_voz).rstrip()]
    for estado in ideias.SEGUINTES:
        deste = [ideia for ideia in guardadas if ideia["estado"] == estado]
        if deste:
            linhas += ["", f"## {estado.capitalize()} ({len(deste)})", ""]
        for ideia in reversed(deste):
            privada = any(fonte.startswith("whatsapp:") for fonte in ideia["fonte"])
            aviso = f" **[{AVISO}]**" if privada else ""
            linhas.append(
                f"- **{ideia['assunto']}** ({ideia['formato_sugerido']}, {ideia['privacidade']}){aviso}: {ideia['resumo']}"
            )
            linhas.append(f"  - fonte: {', '.join(ideia['fonte'])}")
    return "\n".join(linhas) + "\n"


def escrever(pasta):
    posts = _posts(pasta / "catalogo.jsonl")
    faixas = {faixa: classificar(posts, faixa) for faixa in FAIXAS}
    guarda.trocar(pasta / "ideias/ranking.md", pagina(faixas))
    guarda.trocar(pasta / "ideias/banco.md", banco(ideias.ler(pasta), leitura_diaria.ler(pasta)))
