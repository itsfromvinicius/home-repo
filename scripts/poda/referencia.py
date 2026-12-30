import os
import posixpath
import shutil
import subprocess
from pathlib import Path


class Recusa(Exception):
    pass


def _git(raiz, *args, ambiente=None):
    comando = ["git", "-c", "core.quotepath=off", *args]
    resposta = subprocess.run(comando, cwd=raiz, env=ambiente, capture_output=True, check=False)
    if resposta.returncode != 0:
        raise Recusa(f"git {' '.join(args)}: {resposta.stderr.decode('utf-8', errors='replace').strip()}")
    return resposta.stdout.decode("utf-8", errors="replace")


def raiz_do_repositorio(inicio):
    return Path(_git(inicio, "rev-parse", "--show-toplevel").strip()).resolve()


def _ambiente_com_a_frente(raiz, frente, pasta):
    indice, objetos = (raiz / _git(raiz, "rev-parse", "--git-path", nome).strip() for nome in ("index", "objects"))
    copia, novos = Path(pasta) / "indice", Path(pasta) / "objetos"
    novos.mkdir()
    if indice.exists():
        shutil.copy2(indice, copia)
    ambiente = os.environ | {
        "GIT_INDEX_FILE": str(copia),
        "GIT_OBJECT_DIRECTORY": str(novos),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(objetos.resolve()),
    }
    _git(raiz, "update-index", "--add", "--remove", "--", *frente, ambiente=ambiente)
    return ambiente


def _com_pastas(arquivos):
    caminhos = set(arquivos)
    for arquivo in arquivos:
        partes = arquivo.split("/")[:-1]
        caminhos.update("/".join(partes[: i + 1]) for i in range(len(partes)))
    return caminhos


class Arvore:
    def __init__(self, raiz, ref, frente, pasta):
        self.raiz = raiz
        self.ref = ref
        self.arquivos_antes = set(filter(None, _git(raiz, "ls-tree", "-r", "--name-only", "-z", ref).split("\0")))
        self.antes = _com_pastas(self.arquivos_antes)
        self.ambiente = _ambiente_com_a_frente(raiz, frente, pasta)
        self.arquivos_agora = set(filter(None, _git(raiz, "ls-files", "-z", ambiente=self.ambiente).split("\0")))
        self.agora = _com_pastas(self.arquivos_agora)

        self.renomeados = self._renomeados(frente)

    def _renomeados(self, frente):
        pares = _git(
            self.raiz,
            "diff",
            "--cached",
            "--find-renames",
            "--diff-filter=R",
            "--name-status",
            "-z",
            self.ref,
            "--",
            *frente,
            ambiente=self.ambiente,
        )
        campos = iter(pares.rstrip("\0").split("\0"))
        return {novo: antigo for _, antigo, novo in zip(campos, campos, campos)}

    def bytes_antes(self, caminho):
        return int(_git(self.raiz, "cat-file", "-s", f"{self.ref}:{caminho}")) if caminho in self.arquivos_antes else 0

    def linhas_com(self, termos):
        comando = ["git", "-c", "core.quotepath=off", "grep", "-I", "-z", "-F"]
        comando += [parte for termo in termos for parte in ("-e", termo)]
        resposta = subprocess.run(comando, cwd=self.raiz, env=self.ambiente, capture_output=True, check=False)
        if resposta.returncode > 1:
            raise Recusa(f"git grep: {resposta.stderr.decode('utf-8', errors='replace').strip()}")
        for achado in resposta.stdout.decode("utf-8", errors="replace").split("\n"):
            if achado:
                yield tuple(achado.split("\0", 1))

    def texto_antes(self, caminho):
        return _git(self.raiz, "show", f"{self.ref}:{caminho}") if caminho in self.arquivos_antes else ""

    def texto_agora(self, caminho):
        arquivo = self.raiz / caminho
        return arquivo.read_text(encoding="utf-8", errors="replace") if arquivo.is_file() else None

    def existe(self, caminho):
        real = (self.raiz / caminho).resolve()
        return real.exists() and real.is_relative_to(self.raiz) and real.relative_to(self.raiz).as_posix() in self.agora

    def ignorado(self, caminho):
        comando = ["git", "check-ignore", "-q", "--", caminho]
        return subprocess.run(comando, cwd=self.raiz, capture_output=True, check=False).returncode == 0


def candidatos_de_caminho(origem, citado):
    ao_lado = posixpath.normpath(posixpath.join(posixpath.dirname(origem), citado))
    da_raiz = posixpath.normpath(citado)
    return [da_raiz, ao_lado]
