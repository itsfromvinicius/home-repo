import sys

from scripts.robo_facebook import marcar, pedido, postar

USO = """Robô do perfil pessoal do Facebook.

O post fica em ~/video-dados/robo-facebook/posts/<nome>.json: texto, publico e anexos.

python -m scripts.robo_facebook ver <nome>                     mostra o que vai sair e o selo
python -m scripts.robo_facebook ensaio <nome>                  monta e confere, sem publicar
python -m scripts.robo_facebook agora <nome> <selo> [--esperar]
python -m scripts.robo_facebook marcar <nome> <selo> <hora com fuso>
python -m scripts.robo_facebook desmarcar <nome>
"""


def _ver(robo, nome):
    post = pedido.ler(robo.casa, nome)
    anexos = ", ".join(a.name for a in post.anexos) or "nenhum"
    return f"público: {post.publico}\nanexos: {anexos}\nselo: {pedido.selo(post)}\n\n{post.texto}"


def main(argumentos):
    robo = postar.Robo()
    match argumentos:
        case ["ver", nome]:
            return _ver(robo, nome)
        case ["ensaio", nome]:
            return postar.ensaiar(robo, nome)
        case ["agora", nome, selo]:
            return postar.enviar(robo, nome, selo)
        case ["agora", nome, selo, "--esperar"]:
            return postar.enviar(robo, nome, selo, postar.PRAZO_DA_ESPERA_S)
        case ["marcar", nome, selo, hora]:
            return marcar.marcar(robo, nome, selo, hora)
        case ["desmarcar", nome]:
            return marcar.desmarcar(nome)
    return USO


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:]))
    except pedido.Recusado as erro:
        sys.exit(f"RECUSADO: {erro}")
