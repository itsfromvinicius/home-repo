import hashlib
import json
import re

from scripts.fabrica.achado import DA_CASA
from scripts.fabrica.entrega import Recusa, exigir_sem_segredo

DECISOES = ("decisoes", "testes", "costuras")
LISTAS = (*DECISOES, "historias", "perguntas_dono", "perguntas_chief")
CAMPOS = {"problema", "solucao", "fora_do_escopo", "notas", *LISTAS}


def robo(item):
    autor = item.get("user") or {}
    return autor.get("id") == 41898282 and autor.get("login") == "github-actions[bot]"


def exigir(corpo, comentarios):
    if marca := re.search(r"<!-- perguntas-da-spec:([a-f0-9]{64}) -->", corpo):
        for c in comentarios:
            if robo(c) and selo(c["body"]) == marca[1]:
                return c
        raise Recusa("Falta o comentário de perguntas desta versão da spec.")
    return None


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


def bloco(valor):
    if not isinstance(valor, str) or not valor.strip():
        raise Recusa("texto da spec ausente")
    if re.search(r"<!--|://|\]\(|^\s*#|<[/a-zA-Z]", valor, re.MULTILINE):
        raise Recusa("a síntese precisa de texto simples")
    exigir_sem_segredo("spec", valor)
    return valor.strip()


def linha(valor):
    historia = bloco(valor)
    if len(valor.splitlines()) != 1 or not re.fullmatch(r"Como .+ quero .+ para .+", historia):
        raise Recusa("história fora do formato Como … quero … para …")
    return historia


def citacoes(itens, origens, confirmadas, perguntas):
    linhas = []
    for item in itens:
        if not isinstance(item, dict):
            raise Recusa("decisão sem origem")
        if set(item) == {"proposta"}:
            linhas.append(bloco(item["proposta"]) + " (proposta)")
            continue
        if set(item) != {"origem", "trecho", "sintese"}:
            raise Recusa("decisão sem origem")
        url, trecho = item["origem"], bloco(item["trecho"])
        resumo = bloco(item["sintese"])
        if resumo == trecho:
            raise Recusa("a decisão precisa de síntese própria")
        if not isinstance(url, str) or not url.strip() or len(url.splitlines()) != 1:
            raise Recusa("formato inválido da origem")
        exigir_sem_segredo("origem", url)
        if url not in origens or trecho not in origens[url][1]:
            fonte = f"[Fonte]({url})" if url in origens else "Falta confirmar a fonte."
            perguntas.append(f"Qual foi a decisão? {fonte}")
            continue
        numero = origens[url][0]
        confirmadas.add((numero, trecho))
        linhas.append(f"{resumo} [#{numero}]({url})")
    return linhas


def conferir(repo, dados, texto):
    if not isinstance(texto, dict) or set(texto) != CAMPOS:
        raise Recusa("formato inválido da spec")
    if not all(isinstance(texto[k], list) for k in LISTAS) or not texto["historias"]:
        raise Recusa("listas da spec incompletas")
    mapa = dados["mapa"]
    origens = {c["origem"]: (i["numero"], c["texto"]) for i in [mapa, *dados["filhas"]] for c in i["comentarios"]}
    origens[f"https://github.com/{repo}/issues/{mapa['numero']}"] = (mapa["numero"], mapa["body"])
    confirmadas = set()
    chief = [bloco(p) for p in texto["perguntas_chief"]]
    resultado = {"decisoes": citacoes(texto["decisoes"], origens, confirmadas, chief)}
    if not confirmadas:
        chief.append("A síntese de implementação não tem nenhuma decisão com link. O que já foi decidido?")
    for campo in ("testes", "costuras"):
        resultado[campo] = citacoes(texto[campo], origens, confirmadas, chief)
    if not confirmadas:
        raise Recusa("nenhuma citação confere com a fonte")
    if not all(texto[k] for k in DECISOES):
        raise Recusa("listas da spec incompletas")
    resultado.update({k: bloco(texto[k]) for k in CAMPOS.difference(LISTAS)})
    resultado["historias"] = "\n".join(f"{i}. {linha(h)}" for i, h in enumerate(texto["historias"], 1))
    resultado["perguntas_dono"] = [bloco(p) for p in texto["perguntas_dono"]]
    resultado["perguntas_chief"] = chief
    return resultado, confirmadas
