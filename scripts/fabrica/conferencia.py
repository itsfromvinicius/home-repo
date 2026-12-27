import subprocess

from scripts.fabrica import foto, porta, veredito
from scripts.fabrica.comum import FEITO, ROBO, Recusa, git

ORDEM = """
Esta é a conferência de um conserto. Você recebe os achados da revisão anterior e só a diferença desde ela. A lista fica vazia se cada achado foi resolvido e o conserto não criou defeito. Não procure melhoria nem defeito que já estava lá na revisão anterior. Se o diff vier inteiro, só o corpo mudou: confira os achados contra ele. Se algum continua, repita-o com o mesmo oque; nota menor pede prova nova."""


def exigir_o_conserto(comentarios, anterior):
    if not anterior:
        raise Recusa("falta a revisão completa; ponha agent:review")
    meus = [um["body"] or "" for um in comentarios if (um["user"]["login"], um["user"]["id"]) == ROBO]
    partidas = [achado[1] for achado in map(FEITO.search, meus) if achado]
    if not partidas or partidas[-1] != anterior["head"]:
        raise Recusa("a conferência só vale depois de um conserto da Fábrica no commit revisado")


def a_foto(anterior, arquivos, do_conserto):
    if foto.muda_a_tela(do_conserto):
        return "falta"
    return anterior.get("foto", "falta" if foto.muda_a_tela(arquivos) else "")


def herdar(dado, anterior):
    velha = anterior.get("porta")
    riscos = [dado["risco"], anterior.get("risco", dado["risco"])]
    return {
        **dado,
        "risco": max(riscos, key=veredito.RISCOS.index),
        "muda_a_tela": dado["muda_a_tela"] or anterior.get("muda_a_tela", False),
        "porta": velha if velha and porta.falta_do_revisor(velha) else dado["porta"],
    }


def desde(antigo, principal, head):
    base = git("merge-base", principal, head).strip()
    junto = subprocess.run(
        ["git", "merge-tree", "--write-tree", antigo, base], capture_output=True, text=True, check=False
    )
    return antigo if junto.returncode else junto.stdout.split()[0]
