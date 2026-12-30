import sys

from scripts.robo_facebook import apagar, marcar, pedido, postar

USO = """Robô do perfil pessoal do Facebook.

O post fica em ~/video-dados/robo-facebook/posts/<nome>.json: texto, publico e anexos.

python -m scripts.robo_facebook menu                          lê opções e fecha sem escolher
python -m scripts.robo_facebook ver <nome>                     mostra o que vai sair e o selo
python -m scripts.robo_facebook ensaio <nome>                  monta e confere, sem publicar
python -m scripts.robo_facebook agora <nome> <selo> [--esperar]
python -m scripts.robo_facebook marcar <nome> <selo> <hora com fuso>
python -m scripts.robo_facebook desmarcar <nome>
python -m scripts.robo_facebook apagar <nome> <selo>          só pelo recibo, uma tentativa
"""


def _ver(robo, nome):
    post = pedido.ler(robo.casa, nome)
    anexos = ", ".join(a.name for a in post.anexos) or "nenhum"
    return f"público: {post.publico}\nanexos: {anexos}\nselo: {pedido.selo(post)}\n\n{post.texto}"


def main(argumentos):
    robo = postar.Robo()
    comandos = {
        ("menu", 1): lambda: apagar.menu(robo),
        ("ver", 2): lambda nome: _ver(robo, nome),
        ("ensaio", 2): lambda nome: postar.ensaiar(robo, nome),
        ("agora", 3): lambda nome, selo: postar.enviar(robo, nome, selo),
        ("marcado", 4): lambda nome, selo, hora: marcar.disparar(robo, nome, selo, hora),
        ("marcar", 4): lambda nome, selo, hora: marcar.marcar(robo, nome, selo, hora),
        ("desmarcar", 2): lambda nome: marcar.desmarcar(robo, nome),
        ("apagar", 3): lambda nome, selo: apagar.remover(robo, nome, selo),
    }
    if argumentos[-1:] == ["--esperar"] and len(argumentos) == 4:
        _, nome, selo, _ = argumentos
        return postar.enviar(robo, nome, selo, postar.PRAZO_DA_ESPERA_S) if argumentos[0] == "agora" else USO
    comando = comandos.get((argumentos[0], len(argumentos))) if argumentos else None
    return comando(*argumentos[1:]) if comando else USO


def executar():
    try:
        resultado = main(sys.argv[1:])
        print(resultado)
        if resultado.startswith("NADA FEITO:"):
            return sys.exit(1)
        if sys.argv[1:2] == ["apagar"] and not resultado.startswith("APAGADO"):
            sys.exit(2 if resultado.startswith("NÃO SEI") else 1)
    except pedido.Recusado as erro:
        sys.exit(f"RECUSADO: {erro}")


if __name__ == "__main__":
    executar()
