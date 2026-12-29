import ast
import posixpath
import re
from pathlib import Path

from scripts.mutar import diff

IMPORTA_EM_JS = re.compile(r"""(?:from\s+|import\s*\(\s*|require\s*\(\s*|import\s+)["'](\.[^"']+)["']""")
NOME_DE_ARQUIVO = re.compile(r"[\w./-]+\.(?:py|ts|mts|js|mjs|cjs)")
NOME_PONTUADO = re.compile(r"scripts(?:\.\w+)+")


def arquivos_do_repositorio(raiz):
    saida = diff.git(raiz, "ls-files", "-co", "--exclude-standard", "-z")
    return {caminho for caminho in saida.split("\0") if caminho and Path(raiz, caminho).is_file()}


def _modulo(partes, arquivos):
    caminho = "/".join(partes)
    return [c for c in (f"{caminho}.py", f"{caminho}/__init__.py") if c in arquivos][:1]


def _por_nome(nome, pasta, arquivos):
    partes = nome.split(".")
    for base in (pasta, "scripts", ""):
        achado = _modulo([base, *partes] if base else partes, arquivos)
        if achado:
            return achado
    return []


def _por_caminho(texto, pasta, arquivos):
    for base in (pasta, "scripts", ""):
        caminho = posixpath.normpath(posixpath.join(base, texto))
        if caminho in arquivos:
            return [caminho]
    abaixo = f"{pasta}/" if pasta else ""
    iguais = [c for c in arquivos if posixpath.basename(c) == texto and c.startswith(abaixo)]
    return iguais if len(iguais) == 1 else []


def _do_from(no, pasta, arquivos):
    partes = no.module.split(".") if no.module else []
    if no.level:
        acima = pasta.split("/")[: len(pasta.split("/")) - no.level + 1]
        partes = [*acima, *partes]
    modulo = _modulo(partes, arquivos) or (_por_nome(".".join(partes), pasta, arquivos) if partes else [])
    filhos = []
    for apelido in no.names:
        filhos += _modulo([*partes, apelido.name], arquivos) or _por_nome(
            ".".join([*partes, apelido.name]), pasta, arquivos
        )
    return filhos or modulo


def _carga_tardia(no, pasta, arquivos):
    nome = getattr(no.func, "id", getattr(no.func, "attr", ""))
    if nome not in ("module", "import_module") or not no.args:
        return []
    alvo = getattr(no.args[0], "value", None)
    return _por_nome(alvo, pasta, arquivos) if isinstance(alvo, str) and re.fullmatch(r"[\w.]+", alvo) else []


def _de_um_no(no, pasta, arquivos):
    if isinstance(no, ast.Call):
        return _carga_tardia(no, pasta, arquivos)
    if isinstance(no, ast.Import):
        return [c for apelido in no.names for c in _por_nome(apelido.name, pasta, arquivos)]
    if isinstance(no, ast.ImportFrom):
        return _do_from(no, pasta, arquivos)
    if not isinstance(no, ast.Constant) or not isinstance(no.value, str):
        return []
    if NOME_DE_ARQUIVO.fullmatch(no.value):
        return _por_caminho(no.value, pasta, arquivos)
    if NOME_PONTUADO.fullmatch(no.value):
        return _modulo(no.value.split("."), arquivos)
    return []


def referencias(raiz, caminho, arquivos):
    texto = Path(raiz, caminho).read_text(encoding="utf-8", errors="replace")
    pasta = posixpath.dirname(caminho)
    if not caminho.endswith(".py"):
        alvos = (posixpath.normpath(posixpath.join(pasta, alvo)) for alvo in IMPORTA_EM_JS.findall(texto))
        return {c for alvo in alvos for c in (alvo, f"{alvo}.ts", f"{alvo}.js", f"{alvo}.mjs") if c in arquivos}
    try:
        arvore = ast.parse(texto)
    except SyntaxError:
        return set()
    return {c for no in ast.walk(arvore) for c in _de_um_no(no, pasta, arquivos)}


def eh_modulo_de_teste(caminho):
    nome = posixpath.basename(caminho)
    return nome.startswith("test") or ".test." in nome or ".spec." in nome


def _homonimo(teste, arquivo):
    base = posixpath.splitext(posixpath.basename(arquivo))[0]
    nome = posixpath.basename(teste)
    mesma_pasta = posixpath.dirname(teste) == posixpath.dirname(arquivo)
    return mesma_pasta and (nome.startswith((f"test_{base}.", f"test_{base}_", f"{base}.test.", f"{base}.spec.")))


class Grafo:
    def __init__(self, raiz):
        self.raiz = raiz
        self.arquivos = arquivos_do_repositorio(raiz)
        extensoes = diff.PYTHON | diff.JS
        self.codigo = sorted(c for c in self.arquivos if posixpath.splitext(c)[1] in extensoes)
        self.testes = [c for c in self.codigo if diff.eh_teste(c) and eh_modulo_de_teste(c)]
        self._lidos = {}
        self._alcances = {}

    def de(self, caminho):
        if caminho not in self._lidos:
            self._lidos[caminho] = referencias(self.raiz, caminho, self.arquivos)
        return self._lidos[caminho]

    def alcanca(self, teste, seguir):
        vistos, fila = set(), [teste]
        while fila:
            for alvo in self.de(fila.pop()) - vistos:
                vistos.add(alvo)
                if seguir(alvo):
                    fila.append(alvo)
        return vistos

    def alcance(self, teste, fundo):
        chave = (teste, fundo)
        if chave not in self._alcances:
            self._alcances[chave] = self.alcanca(teste, (lambda _: True) if fundo else diff.eh_teste)
        return self._alcances[chave]

    def diretos(self, alvos):
        return [t for t in self.testes if self.alcance(t, fundo=False) & alvos]

    def pelo_nome(self, arquivo):
        return [t for t in self.testes if _homonimo(t, arquivo) and arquivo in self.alcance(t, fundo=True)]

    def pelos_importadores(self, arquivo):
        vistos, nivel = {arquivo}, {arquivo}
        while nivel:
            nivel = {c for c in self.codigo if not diff.eh_teste(c) and c not in vistos and self.de(c) & nivel}
            vistos |= nivel
            achados = self.diretos(nivel)
            if achados:
                return achados
        return []


def testes_ligados(raiz, mudados):
    grafo = Grafo(raiz)
    ligados = {}
    for arquivo in mudados:
        achados = grafo.diretos({arquivo}) or grafo.pelo_nome(arquivo) or grafo.pelos_importadores(arquivo)
        ligados[arquivo] = sorted(achados, key=lambda t: (not _homonimo(t, arquivo), t))
    return ligados


def testes_dos_importadores(raiz, mudados):
    grafo = Grafo(raiz)
    maiores = {}
    for arquivo in mudados:
        importadores = {c for c in grafo.codigo if not diff.eh_teste(c) and arquivo in grafo.de(c)}
        achados = grafo.diretos({arquivo} | importadores) + grafo.pelo_nome(arquivo)
        maiores[arquivo] = sorted(set(achados))
    return maiores
