import datetime
import re
import unicodedata

REFERENCIA = re.compile(r"#[1-9]\d*|https://[^/\s]+/\S+")


def data_br(dia):
    return dia.strftime("%d/%m/%Y")


def prova_de_uso(mapa, hoje):
    uso = mapa.get("uso") or {}
    try:
        dia = datetime.date.fromisoformat(uso.get("data") or "")
    except (TypeError, ValueError):
        return None
    ref = uso.get("ref")
    valida = isinstance(ref, str) and REFERENCIA.fullmatch(ref)
    return (dia, ref) if valida and dia <= hoje else None


def situacao(mapa, hoje):
    pr = mapa.get("pr") or {}
    if pr.get("aberta"):
        return "PR aberta", "PR aberta: %s" % pr["ref"]
    prova = prova_de_uso(mapa, hoje)
    if prova:
        return "Entrega em uso", "Em uso em %s, prova: %s" % (data_br(prova[0]), prova[1])
    if pr or mapa.get("uso"):
        return "Falta prova", "Sem prova datada, com referência válida, de que está em uso"
    return "Mapa resolvido", "Ainda sem PR"


def do_mapa(mapa, hoje):
    nome, prova = situacao(mapa, hoje)
    aberto = ", ".join(mapa.get("trabalho_aberto") or []) or "nenhum"
    detalhes = ["Mapa %s · spec %s" % (mapa["ref"], mapa["spec"]), "Trabalho aberto: " + aberto, prova]
    return dict(chave=mapa["ref"], titulo=mapa["titulo"], situacao=nome, detalhes=detalhes, quando=mapa["quando"])


def da_pergunta(d):
    respondida = d.get("status") == "answered"
    quando = d.get("answered_at") if respondida else d.get("nao_sei_at")
    if not quando:
        return None
    nome = "Respondida" if respondida else "Sem resposta"
    dito = "Sua resposta: " + d["answer"] if respondida else "Você tocou em Não sei"
    detalhes = [dito, "Em " + data_br(datetime.datetime.fromisoformat(quando))]
    return dict(chave=d["id"], titulo=d["titulo"], situacao=nome, detalhes=detalhes, quando=quando)


def simples(texto):
    solto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in solto if not unicodedata.combining(c))


def itens(decisoes, mapas, hoje, busca=""):
    perguntas = (da_pergunta(d) for d in decisoes)
    todos = {i["chave"]: i for i in [do_mapa(m, hoje) for m in mapas] + [p for p in perguntas if p]}
    palavras = simples(busca).split()

    def serve(item):
        texto = simples(" ".join([item["titulo"], item["situacao"], *item["detalhes"]]))
        return all(p in texto for p in palavras)

    ordem = sorted(todos.values(), key=lambda i: datetime.datetime.fromisoformat(i["quando"]), reverse=True)
    return [i for i in ordem if serve(i)]
