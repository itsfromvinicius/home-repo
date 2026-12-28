import subprocess


class Falha(Exception):
    pass


def git(raiz, *args):
    comando = ["git", "-c", "core.quotepath=off", *args]
    try:
        resposta = subprocess.run(comando, cwd=raiz, capture_output=True, check=False)
    except OSError as erro:
        raise Falha("não consegui rodar o git na pasta de --raiz") from erro
    if resposta.returncode != 0:
        raise Falha("o git não respondeu; confira --raiz, --base e --cabeca")
    return resposta.stdout.decode("utf-8", errors="replace")


def commit(raiz, ref):
    return git(raiz, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()


def comparar(raiz, base, cabeca):
    cabeca = commit(raiz, cabeca)
    antes = git(raiz, "merge-base", commit(raiz, base), cabeca).strip()
    return antes, cabeca


class Arvore:
    def __init__(self, raiz, ref):
        self.raiz = raiz
        self.arquivos = {}
        for registro in filter(None, git(raiz, "ls-tree", "-r", "-z", "--full-tree", ref).split("\0")):
            cabecalho, caminho = registro.split("\t", 1)
            modo, _, sha = cabecalho.split(" ")
            if modo.startswith("100"):
                self.arquivos[caminho] = sha

    def ler(self, caminho):
        sha = self.arquivos.get(caminho)
        return None if sha is None else git(self.raiz, "cat-file", "blob", sha)


def mudancas(raiz, antes, cabeca):
    saida = git(raiz, "diff", "--no-ext-diff", "--name-status", "-M", "-z", antes, cabeca)
    campos = iter(filter(None, saida.split("\0")))
    for estado in campos:
        antigo = next(campos) if estado.startswith("R") else None
        yield estado[0], next(campos), antigo
