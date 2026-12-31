import os
import sys
from itertools import batched

from scripts.fabrica.entrega import git


def apagados(base):
    partes = git("diff", "--raw", "--no-abbrev", "--no-renames", "--diff-filter=D", "-z", base, "HEAD").split("\0")[:-1]
    for dados, caminho in batched(partes, 2):
        modo, _, blob, *_ = dados[1:].split()
        if modo.startswith("100"):
            yield caminho, blob


def passa_por_link_simbolico(caminho):
    return os.path.realpath(caminho) != os.path.join(os.path.realpath("."), caminho)


def sobra_intacta(caminho, blob):
    if passa_por_link_simbolico(caminho) or not os.path.isfile(caminho):
        return False
    if git("--literal-pathspecs", "ls-files", "-z", "--", caminho):
        return False
    return git("hash-object", "--no-filters", "--", caminho).strip() == blob


def limpar(base):
    for caminho, blob in apagados(base):
        if sobra_intacta(caminho, blob):
            os.remove(caminho)


if __name__ == "__main__":
    limpar(sys.argv[1])
