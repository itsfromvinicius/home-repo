from scripts.posts_x import fila, marcas_do_robo, revisar, vps_partes


def anotacoes(pasta, numero, ficha):
    try:
        notas = revisar.selo_da_barra(pasta, numero)
    except (OSError, ValueError):
        return "não consegui ler as suas anotações da barra"
    if notas != ficha.get("barra"):
        return "você anotou na barra depois do seu sim: o post mudou, confirme de novo"
    return ""


def mudou(pasta, numero, ficha):
    post = revisar._achar(revisar.ler(pasta), numero)
    if post["estado"] != "aprovado" or revisar.aviso_texto(post["versoes"][-1]):
        return "o post mudou e precisa de nova aprovação"
    if motivo := anotacoes(pasta, numero, ficha):
        return motivo
    if revisar.selo_do_cartao(pasta, post) != ficha["selo"]:
        return "o post mudou depois do seu toque"
    return ""


def impedimento(pasta, numero, partes):
    estado = fila.ler(pasta)
    if fila.em_duvida(pasta, estado, executor=numero) or fila.com(estado, "enviando"):
        return "há um post em dúvida, e nada sai até a gente conferir"
    ficha = marcas_do_robo.ler(pasta).get(numero)
    if ficha:
        if ficha["fase"] != "chamando" or ficha.get("selo_robo") != vps_partes.selo(partes):
            return "a reserva do robô mudou"
        return mudou(pasta, numero, ficha)
    post = revisar._achar(revisar.ler(pasta), numero)
    if "ideia_id" in post or post.get("revogacao") or revisar.tem_comentario(post) or post["estado"] != "aprovado":
        return "sem a aprovação do cartão"
    return anotacoes(pasta, numero, {"barra": revisar.SEM_NOTAS})
