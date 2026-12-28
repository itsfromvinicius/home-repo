import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

from scripts.coletor import guarda
from scripts.coletor.x_leitura import FUSO, SEGUIDORES

CLIQUE = "cliques_no_perfil"
VISTAS = "visualizacoes"
SININHO = "x-notificacoes.jsonl"
SEMANA = timedelta(days=7)
DIA = timedelta(days=1)
AMOSTRA = 8
TIPOS = {"resposta": "Reply", "citacao": "Quote", "fio": "Fio", "post": "Post"}
DIMENSOES = ("Tipo", "Tamanho", "Assunto", "Hora", "Abertura")
LINK = re.compile(r"https://x\.com/i/status/\d+")


def _local(item):
    return guarda.momento(item["data"], FUSO)


def _rotulos(pasta):
    try:
        dados = json.loads((pasta / "x-rotulos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _post(post):
    link = post.get("link", "")
    return {"texto": " ".join(post["texto"].split())[:100], "link": link if LINK.fullmatch(link) else ""}


def _seguidores(pasta, dia):
    serie = {_local(item).date(): item for item in guarda.ler(pasta) if type(item.get("total")) is int}
    hoje, ontem, anterior = (serie.get(dia - dias) for dias in (timedelta(0), DIA, SEMANA))
    if hoje is None:
        return {"hoje": None, "dia": None, "semana": None}, None, None
    resumo = {
        "hoje": hoje["total"],
        "dia": hoje["total"] - ontem["total"] if ontem else None,
        "semana": hoje["total"] - anterior["total"] if anterior else None,
        "hora": _local(hoje).strftime("%H:%M"),
    }
    return resumo, ontem, hoje


def _avisos(caminho, inicio, fim):
    try:
        linhas = caminho.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    vistos = {}
    for linha in linhas:
        try:
            aviso = json.loads(linha)
            if aviso["tipo"] != "seguidor":
                continue
            data = datetime.fromisoformat(aviso["data"])
            if data.tzinfo and inicio < data <= fim and isinstance(aviso["id"], str) and aviso["id"]:
                vistos.setdefault(aviso["id"], data.astimezone(FUSO))
        except (ValueError, KeyError, TypeError):
            continue
    return vistos.values()


def _hora(data):
    return data.replace(minute=0, second=0, microsecond=0)


def _coincidencias(caminho, ontem, hoje, posts):
    if not (ontem and hoje) or (avisos := _avisos(caminho, _local(ontem), _local(hoje))) is None:
        return None
    horas = Counter(map(_hora, avisos))
    por_hora = defaultdict(list)
    for post in posts:
        hora = _hora(_local(post))
        if hora in horas:
            por_hora[hora].append(_post(post))
    return {
        "liquido": hoje["total"] - ontem["total"],
        "avisos": sum(horas.values()),
        "inicio": _local(ontem).strftime("%d/%m %H:%M"),
        "fim": _local(hoje).strftime("%d/%m %H:%M"),
        "horas": [
            {"hora": hora.strftime("%d/%m %H:%M"), "avisos": qtd, "posts": por_hora[hora]}
            for hora, qtd in sorted(horas.items())
        ],
    }


def _total(pares, metrica):
    numeros = [medida[metrica] for _, medida in pares if type(medida.get(metrica)) is int]
    return {"total": sum(numeros) if numeros else None, "medidos": len(numeros), "casos": len(pares)}


def _do_dia(pares):
    replies = [(post, medida) for post, medida in pares if post["tipo"] == "resposta"]
    proprios = [(post, medida) for post, medida in pares if post["tipo"] != "resposta"]
    com_clique = [
        (post, medida[CLIQUE]) for post, medida in pares if type(medida.get(CLIQUE)) is int and medida[CLIQUE] > 0
    ]
    top = sorted(com_clique, key=lambda par: (-par[1], par[0]["id"]))[:3]
    return {
        "perfil": _total(pares, CLIQUE),
        "reply": _total(replies, VISTAS),
        "fora": _total(proprios, VISTAS),
        "top": [dict(_post(post), cliques=cliques) for post, cliques in top],
    }


def _abertura(texto):
    linha = next((linha.strip() for linha in texto.splitlines() if linha.strip()), "")
    if not linha:
        return "Sem texto"
    if "?" in linha.split(".", 1)[0]:
        return "Pergunta"
    if re.match(r"(?:\d+[.)]|[-•])\s", linha):
        return "Lista"
    return "Afirmação / outra"


def _dimensoes(post, raizes, etiquetas):
    tipo = TIPOS[post["tipo"]]
    if tipo == "Post":
        tipo = "Fio" if post["id"] in raizes else "Vídeo" if post.get("video") else tipo
    texto = post["texto"]
    tamanho = len(texto)
    etiqueta = etiquetas.get(post["id"])
    etiqueta = etiqueta if isinstance(etiqueta, dict) else {}
    assunto = re.search(r"(?<!\w)#(\w+)", texto)
    return (
        tipo,
        "Até 80" if tamanho <= 80 else "81–280" if tamanho <= 280 else "281 ou mais",
        etiqueta.get("assunto") or (f"#{assunto[1].casefold()}" if assunto else "Sem rótulo"),
        _local(post).strftime("%Hh"),
        etiqueta.get("abertura") or _abertura(texto),
    )


def _grupo(nome, pares):
    cliques = [medida[CLIQUE] for _, medida in pares if type(medida.get(CLIQUE)) is int]
    return {
        "grupo": nome,
        "casos": len(pares),
        "pista": len(pares) < AMOSTRA,
        "vistas": median(medida[VISTAS] for _, medida in pares),
        "cliques": median(cliques) if cliques else None,
        "casos_cli": len(cliques),
    }


def _semana(pares, posts, etiquetas):
    raizes = {post.get("conversa") for post in posts if post["tipo"] == "fio"}
    grupos = {nome: defaultdict(list) for nome in DIMENSOES}
    for post, medida in pares:
        for nome, grupo in zip(DIMENSOES, _dimensoes(post, raizes, etiquetas)):
            grupos[nome][str(grupo)].append((post, medida))
    return {nome: [_grupo(grupo, itens) for grupo, itens in sorted(dados.items())] for nome, dados in grupos.items()}


def _na_semana(arquivo, dia, posts):
    pares = []
    vistos = set()
    for item in guarda.ler(arquivo):
        ident = item.get("post")
        if ident not in posts or ident in vistos or item.get("marca") != "24h":
            continue
        metricas = item.get("metricas") or {}
        if not dia - SEMANA < _local(item).date() <= dia or type(metricas.get(VISTAS)) is not int:
            continue
        pares.append((posts[ident], metricas, _local(item).date()))
        vistos.add(ident)
    return pares


def retrato(pasta, dia):
    bruto = pasta / "bruto"
    posts = {item["id"]: item for item in guarda.ler(bruto / "x.jsonl") if item.get("tipo") in TIPOS}
    pares = _na_semana(bruto / "x-medicoes.jsonl", dia, posts)
    seguidores, ontem, hoje = _seguidores(bruto / SEGUIDORES, dia)
    return {
        "seguidores": seguidores,
        "dia": _do_dia([(post, medida) for post, medida, data in pares if data == dia]),
        "semana": _semana([(post, medida) for post, medida, _ in pares], posts.values(), _rotulos(pasta)),
        "coincidencias": _coincidencias(bruto / SININHO, ontem, hoje, posts.values()),
    }
