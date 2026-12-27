import json
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from scripts.coletor import guarda
from scripts.radar import dados, leitores, peneira, rede
from scripts.radar.fontes import CONTAS_X, FONTES

PASTA = Path.home() / "video-dados/persona/radar"
POSTS_DO_X = Path.home() / "video-dados/persona/bruto/x-robo.jsonl"
GUARDA = timedelta(days=7)
PAGINAS_POR_VISITA = 10
ESPERA_MAXIMA = 86400


def _abrir(url, estado, baixar, guardado=None):
    if not rede.permitido(url, estado.setdefault("robots", {}), baixar):
        raise rede.Falhou("robots.txt não permite", 86400)
    return baixar(url, guardado)


def _faltam(fonte, corpo, vistas, agora):
    return [
        (link, mudou.isoformat())
        for link, mudou in leitores.sitemap(corpo, fonte.filtro)
        if rede.aceito(link, fonte.hosts()) and agora - mudou < GUARDA and vistas.get(link) != mudou.isoformat()
    ]


def _paginas(faltam, estado, baixar):
    achados, falha = [], None
    for link, mudou in faltam[:PAGINAS_POR_VISITA]:
        try:
            achado = leitores.pagina(_abrir(link, estado, baixar)[0] or "", link)
        except rede.Falhou as erro:
            falha = erro
            if erro.espera:
                return achados, True, falha
            continue
        estado["paginas"][link] = mudou
        if achado:
            achados.append(achado)
    return achados, len(faltam) > PAGINAS_POR_VISITA, falha


def _ler(fonte, estado, agora, baixar):
    ficha = estado.setdefault("fontes", {}).setdefault(fonte.nome, {})
    corpo, condicao = _abrir(fonte.url, estado, baixar, ficha.get("condicao"))
    if corpo is None:
        return [], False, None
    if fonte.leitor == "sitemap":
        faltam = _faltam(fonte, corpo, estado.setdefault("paginas", {}), agora)
        achados, sobrou, falha = _paginas(faltam, estado, baixar)
    elif fonte.tipo == "dado":
        achados, sobrou, falha = [dados.ler(corpo, fonte, agora)], False, None
    else:
        achados, sobrou, falha = getattr(leitores, fonte.leitor)(corpo, fonte), False, None
    ficha["condicao"] = {} if sobrou or falha else condicao
    return achados, sobrou, falha


def _anotar(ficha, erro, agora):
    ficha["erro"] = str(erro) if isinstance(erro, rede.Falhou) else f"formato inesperado ({type(erro).__name__})"
    ficha["espera_ate"] = (agora + timedelta(seconds=min(getattr(erro, "espera", 0), ESPERA_MAXIMA))).isoformat()


def _visitar_fonte(fonte, estado, agora, baixar):
    ficha = estado.setdefault("fontes", {}).setdefault(fonte.nome, {})
    if ficha.get("espera_ate", "") > agora.isoformat():
        return []
    try:
        achados, sobrou, falha = _ler(fonte, estado, agora, partial(baixar, hosts=fonte.hosts()))
        achados = [achado for achado in achados if rede.aceito(achado["link"], fonte.hosts())]
    except Exception as erro:
        _anotar(ficha, erro, agora)
        return []
    inicio = not ficha.get("iniciada")
    ficha.update(erro="", espera_ate="", ok_em=agora.isoformat(), iniciada=not (inicio and sobrou))
    if falha and falha.espera:
        _anotar(ficha, falha, agora)
    extra = {"fonte": fonte.nome, "empresa": fonte.empresa, "tipo": fonte.tipo}
    if fonte.tipo == "dado":
        extra["para"] = "home-posts-novos"
    else:
        extra["inicio"] = inicio
    return [{**achado, **extra} for achado in achados]


def _visitar_dado(fonte, estado, agora, baixar):
    ficha = estado.setdefault("fontes", {}).setdefault(fonte.nome, {})
    if ficha.get("rever_em", "") > agora.isoformat():
        return []
    ficha["rever_em"] = (agora + timedelta(days=1)).isoformat()
    return _visitar_fonte(fonte, estado, agora, baixar)


def visitar_dados(pasta=PASTA, fontes=dados.FONTES, agora=None, baixar=rede.baixar):
    agora = agora or datetime.now(UTC)
    with guarda.tranca(pasta):
        arquivo = pasta / "estado-dados.json"
        estado = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}
        achados = [a for fonte in fontes for a in _visitar_dado(fonte, estado, agora, baixar)]
        mudou = dados.guardar(pasta, achados)
        guarda.trocar(arquivo, json.dumps(estado))
    erros = {nome: f["erro"] for nome, f in estado.get("fontes", {}).items() if f.get("erro")}
    return {"dados": mudou, "erros": erros}


def _do_x(arquivo):
    if not arquivo.exists():
        return []
    return leitores.posts_x(arquivo.read_text(encoding="utf-8", errors="replace"), CONTAS_X)


def visitar(pasta=PASTA, fontes=FONTES, agora=None, baixar=rede.baixar):
    agora = agora or datetime.now(UTC)
    with guarda.tranca(pasta):
        arquivo = pasta / "estado.json"
        estado = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}
        achados = [a for fonte in fontes for a in _visitar_fonte(fonte, estado, agora, baixar)]
        achados += _do_x(POSTS_DO_X)
        recentes = [{**a, "visto_em": agora.isoformat()} for a in achados if agora - guarda.momento(a["data"]) < GUARDA]
        novas = guarda.acrescentar(pasta / "novidades.jsonl", recentes)
        ideias = guarda.ler(pasta / "ideias.jsonl")
        escolhidas = peneira.escolher(guarda.ler(pasta / "novidades.jsonl"), ideias, agora)
        guarda.acrescentar(pasta / "ideias.jsonl", escolhidas)
        guarda.trocar(arquivo, json.dumps(estado))
    erros = {nome: f["erro"] for nome, f in estado.get("fontes", {}).items() if f.get("erro")}
    return {"novidades": novas, "ideias": len(escolhidas), "erros": erros}
