import re
from difflib import SequenceMatcher
from hashlib import sha256

from scripts.posts_x import responder, revisar


def inteiro(versao):
    partes = [versao.get("texto"), (versao.get("resposta") or {}).get("texto")]
    return "\n\n".join(texto.strip() for texto in partes if isinstance(texto, str) and texto.strip())


def diferencas(antes, atual):
    a, b = (re.findall(r"\w+|[^\w\s]|\s+", t) for t in (antes, atual))
    return [["".join(a[i:j]), "".join(b[k:m])] for _, i, j, k, m in SequenceMatcher(None, a, b).get_opcodes()]


def pecas(versao):
    campos = {"titulo": versao.get("titulo")}
    texto = "\n\n".join(t for t in (versao.get("texto"), (versao.get("resposta") or {}).get("texto")) if t)
    linhas = texto.split("\n")
    if len(linhas) > 1 and not linhas[-1].strip():
        linhas = texto.rstrip("\n").split("\n")
    if linhas:
        campos["gancho"] = linhas[0]
    if len(linhas) > 2:
        campos["corpo"] = "\n".join(linhas[1:-1])
    if len(linhas) > 1:
        campos["final"] = linhas[-1]
    campos.update(cta=versao.get("cta"), arte=versao.get("texto_arte"))
    return [
        {"id": tipo, "tipo": tipo, "texto": texto}
        for tipo, texto in campos.items()
        if isinstance(texto, str) and texto.strip()
    ]


def _variantes(post):
    opcoes = post.get("opcoes") or {}
    for i, opcao in enumerate(opcoes.get("textos", []), 1):
        if isinstance(opcao, dict) and opcao.get("text"):
            yield opcao | {
                "n": "opcao-" + sha256(repr((opcao["text"], opcao.get("text2"))).encode()).hexdigest()[:20],
                "rotulo": f"Opção {i}",
                "texto": opcao["text"],
                "resposta": {"texto": opcao.get("text2")},
            }
    for i, (nome, texto) in enumerate((opcoes.get("legendas") or {}).items(), 1):
        if texto:
            yield {"n": f"arte-{nome}", "rotulo": f"Legenda da arte {i}", "imagem": nome, "texto_arte": texto}


def _post(pasta, pedido):
    post = next((p for p in revisar.ler(pasta)["posts"] if p["id"] == pedido["id"]), None)
    if not post or not post.get("versoes"):
        raise revisar.Recusa("Este post não está mais disponível.")
    atual = post["versoes"][-1]
    if pedido.get("versao", atual["n"]) != atual["n"]:
        raise revisar.Recusa("O texto mudou. Atualize antes de avaliar.")
    formato = "fio" if atual.get("resposta") else "post"
    dados = {k: post[k] for k in ("titulo", "cta", "texto_arte", "acao_pedida") if k in post}
    antes = [dados | v for v in reversed(post["versoes"][:-1])]
    return post, formato, dados | atual, [*antes, *_variantes(post)]


def _resposta(pasta, pedido, tipo):
    item = next((i for i in responder.dados(pasta)["itens"] if i["id"] == pedido["id"]), None)
    base = item and item["rascunhos"].get(tipo)
    if not base or base != pedido.get("base", base):
        raise revisar.Recusa("O rascunho mudou. Reabra a resposta.")
    opcoes = (item.get("opcoes") or {}).get(tipo, [])
    texto = pedido.get("texto", base)
    if not isinstance(texto, str) or not 0 < len(texto.strip()) <= responder.MAIOR_TEXTO:
        raise revisar.Recusa("Confira o tamanho do rascunho.")
    variantes = [{"n": tipo, "rotulo": "Antes de editar", "texto": base}] if texto != base else []
    for i, op in enumerate(opcoes, 1):
        if isinstance(op, dict) and op.get("texto") and op["texto"] not in (base, texto):
            variantes.append(
                {"n": str(op.get("versao") or f"{tipo}-{i}"), "rotulo": f"Opção {i}", "texto": op["texto"]}
            )
    numero = tipo if texto == base else f"{tipo}-editada"
    return item, tipo, {"n": numero, "texto": texto}, variantes


def abrir(pasta, pedido):
    tipo = pedido.get("tipo", "post")
    if not isinstance(pedido.get("id"), str) or not pedido["id"]:
        raise revisar.Recusa("Escolha um texto.")
    if tipo in responder.BOTOES:
        return _resposta(pasta, pedido, tipo)
    if "texto" in pedido:
        raise revisar.Recusa("Texto avulso só para reply ou quote.")
    if tipo != "post":
        raise revisar.Recusa("Formato desconhecido.")
    return _post(pasta, pedido)
