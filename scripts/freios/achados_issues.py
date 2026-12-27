import hashlib
import re

from scripts.freios.achados import de_seguranca
from scripts.freios.registro_texto import sem_caixa_nem_acento

ETIQUETA = "bug P3"
PRS_PARA_VIRAR_TRAVA = 3

def marca(tipo, texto):
    return f"<!-- {tipo}:{hashlib.sha256(sem_caixa_nem_acento(texto).encode()).hexdigest()[:12]} -->"


def issues_com_etiqueta(cliente):
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"issues?labels=bug%20P3&state=all&sort=created&direction=asc&per_page=100&page={pagina}")
        yield from lote
        if len(lote) < 100:
            return
        pagina += 1


def com_a_marca(issues, procurada):
    return next((issue for issue in issues if procurada in (issue.get("body") or "")), None)


def descricao(achado, url_da_pr):
    if de_seguranca(achado):
        return f"PR: {url_da_pr}\n\nAchado de segurança: o detalhe fica fora do repositório público."
    return (
        f"PR: {url_da_pr}\nOnde: {achado.arquivo}:{achado.linha}\n"
        f"Conta: repetição {achado.repeticao} × perigo {achado.perigo} = {achado.nota}\n\n"
        f"{achado.oque}\n\nProva: {achado.prova}"
    )


def titulo(achado):
    return "Achado de segurança abaixo do corte" if de_seguranca(achado) else achado.oque[:120]


def criar(cliente, nome, corpo):
    return cliente.pedir("POST", "issues", {"title": nome, "body": corpo, "labels": [ETIQUETA]})


def virar_trava(cliente, issues, achado, textos):
    base = achado.classe or achado.oque
    prs = {url for texto in textos for url in re.findall(r"https://\S+/pull/\d+", texto)}
    procurada = marca("trava", base)
    if len(prs) < PRS_PARA_VIRAR_TRAVA or com_a_marca(issues, procurada):
        return None
    corpo = f"O mesmo erro apareceu em {len(prs)} PRs: {', '.join(sorted(prs))}\n\nVira freio ou regra.\n\n{procurada}"
    return criar(cliente, f"Virar trava: {titulo(achado)}", corpo)


def registrar_issue(cliente, issues, achado, url_da_pr):
    procurada = marca("achado", achado.classe or f"{achado.arquivo} {achado.oque}")
    existente = com_a_marca(issues, procurada)
    if not existente:
        nova = criar(cliente, titulo(achado), f"{descricao(achado, url_da_pr)}\n\n{procurada}")
        issues.append(nova)
        return [nova["html_url"]]
    caminho = f"issues/{existente['number']}/comments"
    textos = [existente.get("body") or "", *(c.get("body") or "" for c in cliente.todas(caminho))]
    if not any(re.search(re.escape(url_da_pr) + r"(?!\d)", texto) for texto in textos):
        textos.append(descricao(achado, url_da_pr))
        cliente.pedir("POST", caminho, {"body": textos[-1]})
    trava = virar_trava(cliente, issues, achado, textos)
    return [existente["html_url"], *([trava["html_url"]] if trava else [])]


def abrir_issues(cliente, achados, numero):
    abaixo = [achado for achado in achados if not achado.conserta]
    if not abaixo:
        return []
    url_da_pr = f"https://github.com/{cliente.repositorio}/pull/{numero}"
    issues = list(issues_com_etiqueta(cliente))
    return [url for achado in abaixo for url in registrar_issue(cliente, issues, achado, url_da_pr)]
