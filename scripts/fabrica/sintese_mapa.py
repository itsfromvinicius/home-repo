import hashlib
import json
import re

from scripts.fabrica.achado import DA_CASA
from scripts.fabrica.entrega import Recusa, exigir_sem_segredo

CAMPOS = {"problema", "solucao", "historias", "decisoes", "testes", "perguntas"}


def fontes(cliente, mapa, filhas):
    def ler(issue):
        numero = issue["number"]
        url = f"https://github.com/{cliente.repositorio}/issues/{numero}"
        if issue.get("html_url", url) != url:
            raise Recusa("issue fora do repositório")
        comentarios = [
            {"origem": c["html_url"], "texto": c.get("body") or ""}
            for c in cliente.todas(f"issues/{numero}/comments")
            if c.get("author_association") in DA_CASA
            and re.fullmatch(re.escape(url) + r"#issuecomment-\d+", c["html_url"])
        ]
        return dict(numero=numero, titulo=issue["title"], body=issue.get("body") or "", comentarios=comentarios)

    dados = {"mapa": ler(mapa), "filhas": [ler(f) for f in filhas if f.get("state_reason") != "duplicate"]}
    for issue in [dados["mapa"], *dados["filhas"]]:
        for texto in (issue["titulo"], issue["body"], *(c["texto"] for c in issue["comentarios"])):
            exigir_sem_segredo("mapa", texto)
    return dados


def selo(dados):
    return hashlib.sha256(json.dumps(dados, sort_keys=True).encode()).hexdigest()


def linha(valor):
    if not isinstance(valor, str) or not valor.strip() or len(valor.splitlines()) != 1:
        raise Recusa("texto da spec ausente ou em mais de uma linha")
    if re.search(r"<!--|://|\]\(|^\s*#|<[/a-zA-Z]", valor):
        raise Recusa("a síntese precisa de texto simples")
    exigir_sem_segredo("spec", valor)
    return valor.strip()


def citacoes(itens, origens, cobertas, perguntas):
    linhas = []
    for item in itens:
        if not isinstance(item, dict) or set(item) != {"origem", "trecho"}:
            raise Recusa("decisão sem origem")
        url, trecho = item["origem"], linha(item["trecho"])
        if not isinstance(url, str) or not url.strip() or len(url.splitlines()) != 1:
            raise Recusa("formato inválido da origem")
        exigir_sem_segredo("origem", url)
        if url not in origens or trecho not in origens[url][1]:
            fonte = f"[Fonte]({url})" if url in origens else "Falta confirmar a fonte."
            perguntas.append(f"Qual foi a decisão? {fonte}")
            continue
        numero = origens[url][0]
        cobertas.add(numero)
        linhas.append(f"“{trecho}” [Fonte #{numero}]({url})")
    return linhas


def conferir(dados, texto):
    if not isinstance(texto, dict) or set(texto) != CAMPOS:
        raise Recusa("formato inválido da spec")
    if (
        not all(isinstance(texto[k], list) for k in ("historias", "decisoes", "testes", "perguntas"))
        or not texto["historias"]
    ):
        raise Recusa("listas da spec incompletas")
    origens = {
        c["origem"]: (issue["numero"], c["texto"])
        for issue in [dados["mapa"], *dados["filhas"]]
        for c in issue["comentarios"]
    }
    cobertas = set()
    perguntas = [linha(p) for p in texto["perguntas"]]
    decisoes = citacoes(texto["decisoes"], origens, cobertas, perguntas)
    testes = citacoes(texto["testes"], origens, cobertas, perguntas)
    if not decisoes and not testes:
        raise Recusa("nenhuma citação confere com a fonte")
    historias = "\n".join(f"{i}. {linha(h)}" for i, h in enumerate(texto["historias"], 1))
    secoes = [
        "## Problema\n\n" + linha(texto["problema"]),
        "## Solução\n\n" + linha(texto["solucao"]),
        "## Histórias de usuário\n\n" + historias,
    ]
    return secoes, decisoes, testes, cobertas, perguntas
