import hashlib
import json
import re


DECISAO = re.compile(r"\n\n- [^\n]* \[Resposta\]\(https://github\.com/[\w.-]+/[\w.-]+/issues/\d+#issuecomment-\d+\)")
TITULOS = {"research": "Pesquisa completa", "benchmark": "Medição completa", "prototype": "Baixe o protótipo"}


def rodape(tipo, fonte):
    ver = " e abra no navegador. Aguardo sua escolha." if tipo == "prototype" else ""
    return f"\n\n[{TITULOS[tipo]}]({fonte}){ver}"


def versao(issue):
    return hashlib.sha256(json.dumps(issue, sort_keys=True).encode()).hexdigest()


def contexto(mapa):
    return {"number": mapa["number"], "body": mapa["body"] or ""}


def mapa_inalterado(mapa, selo):
    corpo = mapa["body"]
    novas = range(1, len(DECISAO.findall(corpo)) + 1)
    corpos = [corpo, *(DECISAO.sub("", corpo, count=n) for n in novas)]
    return any(versao({**mapa, "body": um}) == selo for um in corpos)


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
