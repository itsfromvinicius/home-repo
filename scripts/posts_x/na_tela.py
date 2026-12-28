from collections import namedtuple
from pathlib import Path

from scripts.posts_x import fila, revisar, saiu, texto

PARTES_NA_TELA = 2
TITULO = 60
JA_NA_TELA = "a tela já tem este texto"
Tela = namedtuple("Tela", "pasta dados agora")


def _imagem(pasta, rascunho):
    if not rascunho.get("anexo"):
        return ""
    if Path(rascunho["anexo"]).suffix != ".png":
        raise ValueError("a tela só mostra imagem PNG. Para vídeo, use incluir-video")
    try:
        return revisar.guardar_imagem(pasta, fila.anexo_de(rascunho, pasta))
    except revisar.Recusa as erro:
        raise ValueError(str(erro)) from None


def _escritos(post):
    return {texto.igual(frase) for versao in post["versoes"] for frase in (versao["texto"], versao.get("pt", ""))}


def _conferir(tela, rascunho, pedido):
    partes = [texto.composto(parte) for parte in pedido.get("partes") or rascunho["partes"]]
    if rascunho["estado"] != "rascunho":
        raise ValueError(f"está {rascunho['estado']}, só rascunho vai para a tela")
    if not isinstance(pedido.get("pt", ""), str):
        raise ValueError("o português precisa vir num texto só")
    if not 0 < len(partes) <= PARTES_NA_TELA:
        raise ValueError(f"tem {len(partes)} partes e a tela mostra até {PARTES_NA_TELA}")
    chaves = {texto.igual(parte) for parte in (partes[0], rascunho["partes"][0])}
    for post in tela.dados["posts"]:
        mesmo = post["id"] in (rascunho["id"], rascunho.get("revisao"))
        if mesmo or chaves & _escritos(post):
            raise ValueError(f"{JA_NA_TELA}, em {post['id']} ({post['estado']})")
    if saiu.repetido(tela.pasta, tela.agora, chaves, rascunho.get("peca")):
        raise ValueError("já saiu no X")
    return partes


def por(tela, rascunho, pedido):
    partes = _conferir(tela, rascunho, pedido)
    imagem = _imagem(tela.pasta, rascunho)
    post = {
        "id": rascunho["id"],
        "titulo": partes[0].split("\n")[0][:TITULO],
        "estado": "",
        "versoes": [],
        "comentarios": [],
    }
    post |= {"peca": rascunho.get("peca"), "opcoes": {"textos": [], "imagens": [imagem] if imagem else []}}
    if rascunho.get("origem") == fila.PRIVADA:
        post["marca"] = fila.MARCA
    revisar.nova_versao(post, partes[0], imagem, "ideia nova")
    post["versoes"][-1]["pt"] = pedido.get("pt", "")
    if partes[1:]:
        post["versoes"][-1]["resposta"] = {"texto": partes[1], "imagem": ""}
    tela.dados["posts"].append(post)
    faltando = {"enviados": [], "criado_em": tela.agora.isoformat()}
    rascunho |= faltando | rascunho | {"revisao": post["id"]}


def incluir(estado, pedidos, pasta, agora):
    tela, novos = Tela(pasta, revisar.ler(pasta), agora), []
    for pedido in pedidos:
        novos.append(fila.incluir(estado, pedido, pasta, agora))
        por(tela, novos[-1], pedido)
    revisar.gravar(pasta, tela.dados)
    return novos


def _cada(tela, estado, pedidos, fazer):
    avisos = []
    for pedido in pedidos:
        try:
            fazer(tela, fila.achar(estado, pedido["id"]), pedido)
            avisos.append(f"{pedido['id']}: {'na tela, para revisar' if fazer is por else 'iria para a tela'}")
        except ValueError as erro:
            avisos.append(f"{pedido['id']}: fica fora, {erro}")
    return avisos


def olhar(estado, pedidos, pasta, agora):
    return _cada(Tela(pasta, revisar.ler(pasta), agora), estado, pedidos, _conferir)


def trazer(estado, pedidos, pasta, agora):
    tela = Tela(pasta, revisar.ler(pasta), agora)
    avisos = _cada(tela, estado, pedidos, por)
    revisar.gravar(pasta, tela.dados)
    return avisos
