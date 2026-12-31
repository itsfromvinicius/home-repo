import hashlib
import json
import re


TITULOS = {"research": "Pesquisa completa", "benchmark": "Medição completa", "prototype": "Baixe o protótipo"}


def rodape(tipo, fonte):
    ver = " e abra no navegador. Aguardo sua escolha." if tipo == "prototype" else ""
    return f"\n\n[{TITULOS[tipo]}]({fonte}){ver}"


def versao(issue):
    return hashlib.sha256(json.dumps(issue, sort_keys=True).encode()).hexdigest()


def contexto(mapa):
    return {"number": mapa["number"], "body": mapa["body"] or ""}


def rota_do_mapa(repo, filha):
    pai = filha.get("parent_issue_url") or ""
    prefixo = f"https://api.github.com/repos/{repo}/issues/"
    if not re.fullmatch(re.escape(prefixo) + r"\d+", pai):
        return
    return "issues/" + pai.removeprefix(prefixo)


def incluir_mapa(repo, filha, pedido, ler):
    if not (rota := rota_do_mapa(repo, filha)):
        return
    mapa = ler(f"repos/{repo}/{rota}")
    if mapa["url"] == filha["parent_issue_url"] and any(m["name"] == "wayfinder:map" for m in mapa["labels"]):
        pedido["mapa"] = contexto(mapa)


def versoes_do_lote(issues):
    versoes = {}
    for item in issues:
        pedido = item.copy()
        if mapa := pedido.pop("mapa", None):
            versoes[f"mapa:{item['number']}"] = versao(mapa)
        versoes[item["number"]] = versao(pedido)
    return versoes
