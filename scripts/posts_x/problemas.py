from datetime import timedelta
from typing import NamedTuple

from scripts.posts_x import destino, fila, marcas_do_robo, publicar, robo_pc, toque

PRAZO = timedelta(minutes=11)
PRESO = timedelta(minutes=10)
ANTES = timedelta(minutes=30)


class Problema(NamedTuple):
    chave: str
    frase: str
    grave: bool = False


class Quadro(NamedTuple):
    pasta: object
    estado: dict
    revisados: dict
    robo: dict
    agora: object


def ver(pasta, revisados, agora):
    estado = fila.ler(pasta)
    robo = {numero: robo_pc.ver(pasta, numero) for numero in marcas_do_robo.ler(pasta)}
    quadro = Quadro(pasta, estado, {p["id"]: p["estado"] for p in revisados["posts"]}, robo, agora)
    atuais = {(fila.rede_de(p), p.get("revisao") or p["id"]): p for p in estado["posts"]}
    achados = []
    for (_, nome), post in atuais.items():
        achados += [*_do_estado(quadro, nome, post), *_da_hora(quadro, nome, post)]
    for nome, ficha in robo.items():
        achados += [*_do_robo(quadro, nome, ficha), *_da_hora_do_robo(quadro, nome, ficha)]
    return achados


def _feito_por_fora(quadro, nome):
    return bool(quadro.estado.get("a_mao", {}).get(nome, {}).get("postei"))


def _encerrado(quadro, nome):
    return (
        quadro.revisados.get(nome) == "recusado"
        or _feito_por_fora(quadro, nome)
        or quadro.robo.get(nome, {}).get("fase") == "saiu"
    )


def _tentativa(quadro, post):
    return next((r["quando"] for r in reversed(quadro.estado["registro"]) if r["post"] == post["id"]), None)


def _achado(causa, nome, tentativa, frase):
    return Problema(f"{causa}|{nome}|{tentativa}", f"{nome}: {frase}", causa in ("duvida", "metade", "robo-duvida"))


def _do_estado(quadro, nome, post):
    tentativa = _tentativa(quadro, post)
    saidas, total = len(post.get("enviados", [])), len(post["partes"])
    onde = f"{saidas} de {total} no ar. {post.get('aviso', '')}".strip()
    if post["estado"] == "duvida":
        return [_achado("duvida", nome, tentativa, f"NÃO SEI se saiu e a fila espera conferir ({onde})")]
    if post["estado"] == "enviando":
        preso = not tentativa or quadro.agora - fila.momento(tentativa) >= PRESO
        return [_achado("preso", nome, tentativa, f"preso em enviando há mais de 10 min ({onde})")] if preso else []
    if _encerrado(quadro, nome):
        return []
    return _sem_sair(quadro, nome, post, onde)


def _sem_sair(quadro, nome, post, onde):
    saidas, situacao = len(post.get("enviados", [])), post["estado"]
    tentativa = _tentativa(quadro, post) or post["quando"]
    if 0 < saidas < len(post["partes"]) and situacao not in ("publicado", "recusado"):
        return [_achado("metade", nome, tentativa, f"saiu pela metade ({onde})")]
    if quadro.revisados.get(nome) == "postado":
        return []
    if situacao == "parado":
        return [_achado("parado", nome, tentativa, f"está parado sem sair ({onde})")]
    if situacao == "rascunho" and post.get("aviso"):
        return [_achado("voltou", nome, tentativa, f"voltou a rascunho sem sair ({onde})")]
    return []


def _em_duvida(quadro, rede=fila.DO_X):
    return [p.get("revisao") or p["id"] for p in fila.com(quadro.estado, "duvida", rede=rede)]


def _caminho(quadro, post):
    rede = fila.rede_de(post)
    return publicar.caminho_de(quadro.estado, post) if rede == fila.DO_X else rede


def _riscos(quadro, nome, post):
    caminho, pasta = _caminho(quadro, post), quadro.pasta
    solto = post.get("toque") == caminho or (pasta / f"LIGADO-{caminho}").exists()
    riscos = {
        "parar": (pasta / "PARAR").exists() and "está tudo parado (PARAR)",
        f"parado-{caminho}": (pasta / f"PARADO-{caminho}").exists() and f"o caminho {caminho} está parado",
        f"desligado-{caminho}": not solto and f"o envio por {caminho} está desligado",
        "fila-travada": any(outro != nome for outro in _em_duvida(quadro, fila.rede_de(post)))
        and "há outro post em dúvida travando a fila",
    }
    riscos["publicador"] = not toque.relogio_ligado() and "o publicador está desligado"
    return {causa: frase for causa, frase in riscos.items() if frase}


def _riscos_do_robo(quadro, nome, ficha):
    pasta = quadro.pasta
    riscos = {
        nome_do_arquivo: (pasta / nome_do_arquivo).exists() and f"o robô está parado ({nome_do_arquivo})"
        for nome_do_arquivo in ("PARAR", destino.PARADO, "PARADO-site")
    }
    em_duvida = _em_duvida(quadro) + [n for n, f in quadro.robo.items() if f["fase"] == "duvida"]
    riscos["fila-travada"] = any(outro != nome for outro in em_duvida) and "há outro post em dúvida travando a fila"
    riscos["nao-pronto"] = ficha.get("falta") and f"o robô não está pronto: {ficha['falta']}"
    return {causa: frase for causa, frase in riscos.items() if frase}


def _no_relogio(quadro, nome, quando, riscos):
    hora = fila.momento(quando)
    falta, marcada = hora - quadro.agora, f"{hora:%d/%m %H:%M %z}"
    if falta < -PRAZO:
        return [_achado("atraso", nome, quando, f"era para {marcada} e não saiu")]
    if falta > ANTES:
        return []
    return [
        _achado(f"risco-{causa}", nome, quando, f"HORA EM RISCO, sai {marcada} e {frase}")
        for causa, frase in riscos().items()
    ]


def _da_hora(quadro, nome, post):
    if post["estado"] != "aprovado":
        return []
    return _no_relogio(quadro, nome, post["quando"], lambda: _riscos(quadro, nome, post))


def _da_hora_do_robo(quadro, nome, ficha):
    if ficha["fase"] not in marcas_do_robo.PENDENTES or not ficha.get("quando"):
        return []
    return _no_relogio(quadro, nome, ficha["quando"], lambda: _riscos_do_robo(quadro, nome, ficha))


def _do_robo(quadro, nome, ficha):
    fase = ficha["fase"]
    publicado = any(p["estado"] == "publicado" for p in quadro.estado["posts"] if p.get("revisao") == nome)
    resolvido = quadro.revisados.get(nome) in ("recusado", "postado") or _feito_por_fora(quadro, nome) or publicado
    if fase not in ("duvida", "nao_saiu") or resolvido:
        return []
    tentativa = "/".join(str(ficha.get(campo)) for campo in ("quando", "desde", "chamada"))
    frase = "NÃO SEI se o robô postou" if fase == "duvida" else "o robô não postou"
    return [_achado(f"robo-{fase}", nome, tentativa, f"{frase}: {ficha['motivo']}")]
