import posixpath
import re
from collections import defaultdict
from fnmatch import fnmatchcase

from scripts.guias.comandos import CLI, arquivo_do_modulo

VIDEO = "scripts/video"
EXTENSOES = (".py", ".html", ".js", ".mjs", ".cjs", ".jsx", ".json", ".md")
URL = re.compile(r"\b[a-z]+://[^\s`)]*")
EXTERNO = re.compile(r"(?<![\w>.\-/])(?:~/|/(?:tmp|home|Users|etc|var|opt|mnt|private)/)[^\s`)\"']*")
TOKEN = re.compile(r"[A-Za-z0-9_.*/-]+")
TRECHO = re.compile(r"`([^`]+)`")
USA_A_CLI = re.compile(r"-m scripts\.video(?![.\w])")
COMANDO_COMPLETO = re.compile(r"-m scripts\.video +([a-z][a-z-]*)")


def _casa(caminho, padrao):
    partes, moldes = caminho.split("/"), padrao.split("/")
    return len(partes) == len(moldes) and all(map(fnmatchcase, partes, moldes))


class Citacoes:
    def __init__(self, pastas):
        self.pastas = pastas
        self.por_arquivo = defaultdict(set)
        self.comandos = set()
        self.ambiguos = set()
        self.externos = set()

    def anotar(self, arquivos, onde, motivo):
        for arquivo in arquivos:
            self.por_arquivo[arquivo].add((*onde, motivo))

    def _caminho(self, arvore, token, onde):
        bases = ("", self.pastas[onde[0]], posixpath.dirname(onde[0]))
        tentativas = [posixpath.normpath(posixpath.join(base, token)) for base in bases]
        if tentativas[-1].startswith(".."):
            self.externos.add((*onde, token))
            return
        for alvo in tentativas:
            if "*" in alvo:
                self.anotar([a for a in arvore.arquivos if _casa(a, alvo)], onde, "cita o padrão")
            elif alvo in arvore.arquivos:
                self.anotar([alvo], onde, "cita o arquivo")
            elif alvo.count("/") >= 2:
                self.anotar([a for a in arvore.arquivos if a.startswith(alvo + "/")], onde, "cita a pasta")

    def _nome(self, arvore, token, onde):
        perto = (VIDEO + "/", self.pastas[onde[0]] + "/")
        achados = [a for a in arvore.arquivos if a.startswith(perto) and fnmatchcase(posixpath.basename(a), token)]
        if len(achados) == 1:
            self.anotar(achados, onde, "cita o arquivo")
        else:
            self.ambiguos.update(achados)

    def _modulo(self, arvore, token, onde):
        nome = token if token.startswith("scripts.") else f"scripts.video.{token}"
        arquivo = arquivo_do_modulo(arvore, nome)
        if arquivo and not arquivo.endswith("/__init__.py"):
            self.anotar([arquivo], onde, "cita o módulo")

    def token(self, arvore, token, onde):
        token = token.rstrip("./").removeprefix("/")
        if "/" in token:
            self._caminho(arvore, token, onde)
        elif token.endswith(EXTENSOES):
            self._nome(arvore, token, onde)
        elif "." in token:
            self._modulo(arvore, token, onde)

    def linha(self, arvores, texto, onde, ignorados):
        texto = URL.sub(" ", texto)
        self.externos.update((*onde, achado) for achado in EXTERNO.findall(texto))
        texto = EXTERNO.sub(" ", texto)
        ditos = set(COMANDO_COMPLETO.findall(texto))
        if ignorados is not None:
            ditos.update({trecho.split()[0] for trecho in TRECHO.findall(texto) if trecho.split()} - ignorados)
        for arvore, comandos in arvores:
            for nome in ditos & set(comandos):
                self.comandos.add(nome)
                self.anotar(comandos[nome], onde, f"cita o comando {nome}")
                if nome not in arvores[-1][1]:
                    self.anotar([CLI], onde, f"cita o comando {nome}, que saiu")
            for achado in TOKEN.findall(texto):
                self.token(arvore, achado, onde)


def guias_em(arvore, pastas):
    return {a: pasta for pasta in pastas for a in arvore.arquivos if a.startswith(pasta + "/") and a.endswith(".md")}


def _soltos_ignorados(guia, com_cli, vivos):
    if guia in com_cli:
        return set()
    pasta = posixpath.dirname(guia)
    if posixpath.basename(guia) == "README.md" and any(posixpath.dirname(outro) == pasta for outro in com_cli):
        return set(vivos)
    return None


def ler(arvores, pastas):
    cabeca = arvores[-1][0]
    guias = guias_em(cabeca, pastas)
    citacoes = Citacoes(guias)
    textos = {guia: cabeca.ler(guia) for guia in guias}
    com_cli = {guia for guia, texto in textos.items() if USA_A_CLI.search(texto)}
    for guia, texto in textos.items():
        ignorados = _soltos_ignorados(guia, com_cli, arvores[-1][1])
        for numero, linha in enumerate(texto.splitlines(), 1):
            citacoes.linha(arvores, linha, (guia, numero), ignorados)
    return set(guias), citacoes
