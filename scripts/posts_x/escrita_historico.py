import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from scripts.posts_x import responder

ACOES = {"respostas": "Respostas", "salvos": "Salvamentos", "cliques_no_link": "Cliques no link", "reposts": "Reposts"}


def identidade(numero, versao, texto):
    return sha256(json.dumps([numero, versao, texto]).encode()).hexdigest()


def _linhas(arquivo, resultado):
    if not arquivo.is_file():
        resultado["incompleto"] = True
        return
    with arquivo.open("rb") as linhas:
        for linha in linhas:
            try:
                dado = json.loads(linha)
            except ValueError:
                dado = None
            if isinstance(dado, dict):
                yield dado
            else:
                resultado["incompleto"] = True


def _medidas(arquivo, acao, resultado):
    for linha in _linhas(arquivo, resultado):
        idade = linha.get("idade_h")
        if linha.get("marca") != "24h" or not isinstance(idade, (int, float)) or not 24 <= idade <= 27:
            continue
        metricas = linha.get("metricas")
        if not isinstance(metricas, dict):
            continue
        vistas, valor = metricas.get("visualizacoes"), metricas.get(acao)
        if type(vistas) is int and vistas > 0 and type(valor) is int and valor >= 0:
            yield str(linha.get("post")), (vistas, valor)


@dataclass(frozen=True)
class Recorte:
    formato: str
    imagem: bool
    acao: str


def _publicacao(linha, metas, recorte):
    no_ar = linha.get("no_ar")
    if linha.get("decisao") != "aprovou" or not isinstance(no_ar, dict) or not no_ar.get("id"):
        return None
    if linha.get("imagem") is not recorte.imagem or not isinstance(linha.get("texto"), str):
        return None
    chave = identidade(linha.get("post"), linha.get("versao"), linha["texto"])
    meta = metas.get(chave, linha)
    if meta.get("acao_pedida") != recorte.acao or meta.get("formato") != recorte.formato:
        return None
    try:
        data = datetime.fromisoformat(no_ar["quando"])
        if not data.tzinfo or (meta is not linha and datetime.fromisoformat(meta["quando"]) >= data):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    return f"x:{no_ar['id']}", data.year


def _somar(publicados, medidas, resultado):
    anos = {}
    for numero, ano in publicados.items():
        if numero not in medidas:
            resultado["incompleto"] = True
            continue
        vistas, valor = medidas[numero]
        grupo = anos.setdefault(ano, {"ano": ano, "amostra": 0, "observadas": 0, "vistas": 0})
        grupo["amostra"] += 1
        grupo["observadas"] += valor
        grupo["vistas"] += vistas
        resultado["amostra"] += 1
    if len(anos) > 1:
        for ano in sorted(anos):
            grupo = anos[ano]
            resultado["anos"].append(grupo | {"por_mil": round(1000 * grupo["observadas"] / grupo["vistas"], 2)})


def _respostas(pasta, numero, formato, resultado):
    for linha in _linhas(pasta.parent / responder.PASTA / "retorno.jsonl", resultado):
        if linha.get("id") == numero and linha.get("tipo", formato) == formato:
            resultado["escolhas"].append({"decisao": linha.get("o_que"), "quando": linha.get("quando")})
    return resultado


def ler(pasta, numero, recorte, metas=None):
    formato, acao = recorte.formato, recorte.acao
    resultado = {"escolhas": [], "anos": [], "amostra": 0, "incompleto": False, "acao": acao}
    escolhas = resultado["escolhas"]
    if formato in responder.BOTOES:
        return _respostas(pasta, numero, formato, resultado)
    publicados = {}
    metas = {} if metas is None else metas
    for linha in _linhas(pasta / "caderno.jsonl", resultado):
        local = linha.get("post") == numero
        if local:
            escolhas.append({campo: linha.get(campo) for campo in ("decisao", "quando", "versao", "texto")})
        if par := _publicacao(linha, metas, recorte):
            publicados[par[0]] = par[1]
            if local:
                escolhas[-1]["publicacao"] = par[0]
    if publicados:
        _observar(pasta, publicados, resultado)
    return resultado


def _observar(pasta, publicados, resultado):
    acao = resultado["acao"]
    medidas = dict(_medidas(pasta.parent / "bruto/x-medicoes.jsonl", acao, resultado)) if acao in ACOES else {}
    _somar(publicados, medidas, resultado)
    for escolha in resultado["escolhas"]:
        if (par := medidas.get(escolha.pop("publicacao", None))) is not None:
            escolha.update(vistas=par[0], observadas=par[1])
