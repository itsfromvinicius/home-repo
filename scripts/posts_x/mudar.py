from scripts.coletor import guarda
from scripts.posts_x import fila, item, marcar, pacote, texto
from scripts.posts_x.revisar import Recusa
from scripts.video.publicar.envio import LINK

CAMPOS = ("id", "visto", "dia", "hora", "titulo", "texto")


def _hora_nova(post, tocado, pasta, agora):
    antes = fila.momento(post["quando"]).astimezone(agora.tzinfo)
    if (tocado["dia"], tocado["hora"]) == (f"{antes:%Y-%m-%d}", f"{antes:%H:%M}"):
        return post["quando"]
    return marcar.momento_escolhido(pasta, tocado["dia"], tocado["hora"]).isoformat()


def _escrito_novo(post, tocado):
    novo = {"titulo": post["titulo"], "partes": [texto.composto(tocado["texto"].replace("\r\n", "\n"))]}
    if post["rede"] == "youtube":
        novo["titulo"] = texto.composto(tocado["titulo"].strip())
    return novo


def _conferir(post, tocado, pasta):
    if post["estado"] not in fila.VOTAVEIS:
        raise Recusa(f"não dá para mudar: este post {pacote.FICOU[post['estado']]}")
    if pacote.refazendo(post):
        raise Recusa("as suas notas ainda não voltaram refeitas")
    if pacote._visto(post, item.selo(post, pasta)) != tocado["visto"]:
        raise Recusa("o conteúdo ou a hora mudou depois que a tela abriu. Veja o de agora")


def _soltar_a_subida(post, mudou_o_texto):
    if post["rede"] != "youtube":
        post.pop("midia", None)
    elif mudou_o_texto and post.get("midia"):
        post["aviso"] = f"o vídeo já tinha subido com o texto antigo. Antes do novo sim, apague no YouTube Studio {LINK}{post.pop('midia')}"


def _mudar(post, tocado, pasta, agora):
    _conferir(post, tocado, pasta)
    escrito = _escrito_novo(post, tocado)
    mudou_o_texto = any(post[campo] != valor for campo, valor in escrito.items())
    if mudou_o_texto and post.get("pacote"):
        raise Recusa("o texto do vídeo inteiro vem do pacote dele. Aqui só muda a hora")
    quando = _hora_nova(post, tocado, pasta, agora)
    if not mudou_o_texto and quando == post["quando"]:
        raise Recusa("nada mudou")
    novo = post | escrito | {"quando": quando}
    achados = pacote._problemas(novo)
    if achados:
        raise Recusa(", ".join(achados))
    fila._reprovar(post)
    post.pop("aviso", None)
    post.pop("visto", None)
    _soltar_a_subida(post, mudou_o_texto)
    post.update(escrito, quando=quando)
    post["mostrado"] = item.selo(post, pasta)
    fila._gastar_o_pedido(post)


def mudar(pasta, tocados, agora=None):
    certo = isinstance(tocados, list) and len(tocados) == 1 and isinstance(tocados[0], dict)
    if not certo or not all(isinstance(tocados[0].get(campo), str) for campo in CAMPOS):
        raise Recusa("pedido ilegível")
    tocado, agora = tocados[0], pacote._agora(pasta, agora)
    with guarda.tranca(pasta):
        estado = fila.ler(pasta)
        post = next((p for p in estado["posts"] if p["id"] == tocado["id"]), None)
        if not post or fila.rede_de(post) == fila.DO_X:
            raise Recusa("este item não muda por aqui")
        try:
            _mudar(post, tocado, pasta, agora)
        except pacote.ERROS as erro:
            raise Recusa(f"não consegui conferir o conteúdo ({item.motivo(erro)})") from erro
        fila.gravar(estado, pasta)
    return [post["id"]]
