import os
import sys
from itertools import batched

from scripts.fabrica import prova_do_revisor
from scripts.fabrica.entrega import git


def apagados(base):
    partes = git("diff", "--raw", "--no-abbrev", "--no-renames", "--diff-filter=D", "-z", base, "HEAD").split("\0")[:-1]
    for dados, caminho in batched(partes, 2):
        modo, _, blob, *_ = dados[1:].split()
        if modo.startswith(("100", "120")):
            yield caminho, blob, modo


def passa_por_link_simbolico(caminho):
    pasta = os.path.dirname(caminho)
    return os.path.realpath(pasta) != os.path.normpath(os.path.join(os.path.realpath("."), pasta))


def igual_ao_apagado(caminho, blob, modo):
    if modo == "120000":
        return os.path.islink(caminho) and os.readlink(caminho) == git("cat-file", "blob", blob)
    if os.path.islink(caminho):
        return False
    return os.path.isfile(caminho) and git("hash-object", "--no-filters", "--", caminho).strip() == blob


def sobra_intacta(caminho, blob, modo):
    if passa_por_link_simbolico(caminho):
        return False
    if git("--literal-pathspecs", "ls-files", "-z", "--", caminho):
        return False
    return igual_ao_apagado(caminho, blob, modo)


def limpar(base):
    for caminho, blob, modo in apagados(base):
        if sobra_intacta(caminho, blob, modo):
            os.remove(caminho)


if __name__ == "__main__":
    for origem in sys.argv[1:]:
        limpar(origem)
    if len(sys.argv) > 2:
        prova_do_revisor.anotar(sys.argv[1])
