import hashlib
import json
import re

from scripts.fabrica.entrega import Recusa, exigir_sem_segredo
from scripts.fabrica.issue_comum import criterios, tem_secao

REFERENCIA = re.compile(
    r"[<>\x00-\x1f]|#\d|\]\(|github\.com/"
    r"|://(?![\"'`»”’](?!\w)|[.,;:!?)\]}\"'`*»”’…–—]*(?:\s|\Z))",
    re.I,
)
SINAIS_RECUSADOS = (
    "A conferência recusa endereço completo em qualquer esquema, github.com/, link em Markdown, "
    "cerquilha seguida de número, os sinais de menor e maior e caracteres de controle, como quebra de linha."
)
MARCA_DO_MAPA = re.compile(r"<!-- spec-do-mapa:(\d+) -->\s*\Z")
CABECA_DO_MAPA = re.compile(r"# Especificação · (\d+)\n")
DE_SPEC = re.compile(r"^## (?:Histórias(?: de usuário)?|Decisões de implementação)\s*$", re.M)


def comum(spec):
    corpo = spec.get("body") or ""
    if MARCA_DO_MAPA.search(corpo) or CABECA_DO_MAPA.match(corpo) or corpo.startswith("Saiu do mapa ["):
        return False
    return tem_secao(spec) or not DE_SPEC.search(corpo)


def conferir_comum(spec):
    if any(etiqueta["name"] == "wayfinder:map" for etiqueta in spec["labels"]):
        raise Recusa("A issue é um mapa. Peça a divisão na spec que saiu dele.")
    if spec.get("parent_issue_url") or "<!-- tarefa-da-spec:" in (spec.get("body") or ""):
        raise Recusa("A issue já é filha de outra, e a Fábrica não divide uma tarefa de novo.")


def conferir_do_mapa(cliente, spec):
    corpo = spec.get("body") or ""
    mapa = MARCA_DO_MAPA.search(corpo) or CABECA_DO_MAPA.match(corpo)
    if "## Decisões de implementação" not in corpo or not mapa:
        raise Recusa("A issue não tem o formato de spec de um mapa.")
    if pai := spec.get("parent_issue_url"):
        caminho = f"issues/{mapa[1]}"
        if pai != f"https://api.github.com/repos/{cliente.repositorio}/{caminho}" or not any(
            r["name"] == "wayfinder:map" for r in cliente.pedir("GET", caminho)["labels"]
        ):
            raise Recusa("A spec só pode ser filha do mapa de origem, não de outra spec.")


def conferir_forma(cliente, spec):
    if comum(spec):
        conferir_comum(spec)
    else:
        conferir_do_mapa(cliente, spec)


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


def pedir_confirmacao(spec, etiqueta):
    entregas = historias(spec)
    lista = "\n".join(f"- {h}" for h in entregas[:5])
    alvo, itens = ("issue", "critérios de pronto") if comum(spec) else ("spec", "histórias")
    return (
        f"Você confirma a {alvo} #{spec['number']} — {spec['title']}? "
        f"São {len(entregas)} {itens}. A confirmação vale para o texto completo, incluindo decisões e limites. "
        f"Ela permite dividir em tarefas, sem iniciar a construção.\n\n{lista}\n\n"
        "Se estiver de acordo, use o botão de copiar do bloco abaixo, cole como único texto de um novo "
        f"comentário e reaplique a etiqueta `{etiqueta}`.\n\n```text\n{confirmacao(spec)}\n```"
    )


def citar(trecho):
    visivel = "".join(c if c >= " " else repr(c)[1:-1] for c in trecho)
    return "`" + visivel.replace("`", "'").replace("<!--", "<! --") + "`"


def conferir_texto_da_fatia(texto, local):
    if not isinstance(texto, str) or not texto.strip():
        raise Recusa(f"{local}: escreva um texto.")
    if achado := REFERENCIA.search(texto):
        exigir_sem_segredo(local, texto)
        trecho = texto[max(achado.start() - 20, 0) : achado.end() + 20]
        raise Recusa(f"{local}: tire ou reescreva o trecho {citar(trecho)}.")


def referencias(fatia, indice, fonte):
    campos = {"historias", "depende", "titulo", "entrega", "criterios"}
    if not isinstance(fatia, dict) or set(fatia) != campos:
        raise Recusa(f"{fonte}\n\nFatia {indice}: confira os campos da tarefa.")
    criterios = fatia["criterios"]
    if not isinstance(criterios, list) or not criterios:
        raise Recusa(f"{fonte}\n\nFatia {indice} sem critérios de aceite.")
    textos = [("título", fatia["titulo"]), ("entrega", fatia["entrega"])]
    textos.extend((f"critério {n}", texto) for n, texto in enumerate(criterios, 1))
    for campo, texto in textos:
        conferir_texto_da_fatia(texto, f"{fonte}\n\nFatia {indice}, campo {campo}")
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
