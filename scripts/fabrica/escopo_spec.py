import hashlib
import json
import re

from scripts.fabrica.entrega import Recusa
from scripts.fabrica.issue_comum import comum, criterios

REFERENCIA = re.compile(r"[<>\x00-\x1f]|#\d|://|\]\(|github\.com/", re.I)


def versao(spec):
    dados = [spec["number"], spec["title"], spec["body"]]
    return hashlib.sha256(json.dumps(dados).encode()).hexdigest()


def confirmacao(spec):
    return "Confirmo a spec " + versao(spec)


def origem(repo, spec, comentarios):
    dono = repo.split("/")[0].casefold()
    frase = confirmacao(spec)
    for c in comentarios:
        pessoa = c.get("user") or {}
        if pessoa.get("login", "").casefold() == dono and c["body"].strip() == frase:
            link = f"https://github.com/{repo}/issues/{spec['number']}#issuecomment-{c['id']}"
            return f"[Confirmação do dono]({link}) · versão `{versao(spec)}`"
    raise Recusa(f"O dono confirma esta versão? Comente somente `{frase}` e reaplique a etiqueta.")


def historias(spec):
    if comum(spec):
        return criterios(spec)
    partes = re.split(r"^## Histórias(?: de usuário)?\s*$", spec.get("body") or "", flags=re.MULTILINE)
    if len(partes) != 2:
        raise Recusa("Pode conferir a seção de histórias da spec?")
    bloco = re.split(r"^## ", partes[1], maxsplit=1, flags=re.MULTILINE)[0]
    itens = [linha.strip() for linha in bloco.splitlines() if linha.strip()]
    if not itens or any(not linha.startswith(f"{n}. ") for n, linha in enumerate(itens, 1)):
        raise Recusa("Pode conferir a numeração das histórias?")
    return [linha.split(". ", 1)[1] for linha in itens]


def referencias(fatia, indice, fonte):
    campos = {"historias", "depende", "titulo", "entrega", "criterios"}
    if not isinstance(fatia, dict) or set(fatia) != campos:
        raise Recusa(f"{fonte}\n\nFatia {indice}: confira os campos da tarefa.")
    criterios = fatia["criterios"]
    if not isinstance(criterios, list) or not criterios:
        raise Recusa(f"{fonte}\n\nFatia {indice} sem critérios de aceite.")
    textos = (fatia["titulo"], fatia["entrega"], *criterios)
    if any(not isinstance(t, str) or not t.strip() or REFERENCIA.search(t) for t in textos):
        raise Recusa(f"{fonte}\n\nFatia {indice}: use texto simples sem referências.")
    if len(fatia["titulo"]) > 200:
        raise Recusa(f"{fonte}\n\nFatia {indice}: encurte o título.")
    for numeros in (fatia["historias"], fatia["depende"]):
        if not isinstance(numeros, list) or any(type(n) is not int for n in numeros):
            raise Recusa(f"{fonte}\n\nPode conferir os números da fatia {indice}?")
    deps = fatia["depende"]
    if any(not 1 <= n < indice for n in deps) or len(set(deps)) != len(deps):
        raise Recusa(f"{fonte}\n\nA fatia {indice} depende de quais fatias anteriores?")
    return fatia["historias"]


def cobertura(plano, fonte):
    primeiras = {}
    diferencas = []
    cobertas = set()
    for i, fatia in enumerate(plano, 1):
        cobertas.update(referencias(fatia, i, fonte))
        entrega = " ".join(fatia["entrega"].casefold().split()).rstrip(".!?")
        anterior = primeiras.setdefault(entrega, i)
        if anterior != i:
            diferencas.append(f"- A fatia {i} repete a entrega da fatia {anterior}.")
    return cobertas, diferencas


def conferir(repo, spec, comentarios, plano):
    fonte = origem(repo, spec, comentarios)
    itens = historias(spec)
    if not isinstance(plano, list) or len(plano) > 100:
        raise Recusa(f"{fonte}\n\nPode rever a divisão? São no máximo 100 filhas por spec.")
    cobertas, diferencas = cobertura(plano, fonte)
    for n, texto in enumerate(itens, 1):
        if n not in cobertas:
            diferencas.append(f"- Faltou ({n}): {texto}")
    for n in sorted(cobertas):
        if not 1 <= n <= len(itens):
            diferencas.append(f"- História ausente da spec: {n}")
    if diferencas:
        raise Recusa("\n".join([fonte, *diferencas, "Como ajustar essas diferenças antes de dividir?"]))
    return plano
