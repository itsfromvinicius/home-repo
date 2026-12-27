import os
import shlex
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from scripts.freios.contexto import Achado
from scripts.freios.funcoes import funcoes_longas
from scripts.freios.git import caminhos_do_commit, git, ponto_de_comparacao
from scripts.freios.tamanho import contar_linhas

ID = "formatacao"
TITULO = "Os arquivos Python e JS/TS que a mudança toca estão formatados"
MARCA = "scripts/freios/formatacao.py"
AO_LADO = Path(__file__).resolve().parent / "node_modules/.bin"
CONSERTO = "Rode o comando acima na raiz do repositório e commite o resultado."
PASTAS_PULADAS = frozenset((".git", ".hg", ".jj", ".sl", ".svn"))
MODOS_DE_ARQUIVO = ("100644", "100755")
EM_ANDAMENTO = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


@dataclass(frozen=True)
class Formatador:
    nome: str
    extensoes: tuple
    config: str
    pasta: str
    antes_da_config: tuple
    pela_entrada: tuple
    no_lote: tuple
    instalar: str

    def executavel(self, raiz):
        if not self.pasta:
            return shutil.which(self.nome)
        return shutil.which(self.nome, path=os.pathsep.join(map(str, (AO_LADO, Path(raiz).resolve() / self.pasta))))

    def filtrar(self, raiz, caminho, dados):
        nome = [parte.format(caminho) for parte in self.pela_entrada]
        comando = [self.executavel(raiz), *self.antes_da_config, self.config, *nome]
        return subprocess.run(comando, cwd=raiz, input=dados, capture_output=True, check=False)

    def em_lote(self, raiz, arquivos):
        raiz = Path(raiz).resolve()
        juntos = {caminho: dados for caminho, dados in arquivos.items() if self._entra_no_lote(caminho)}
        prontos = self._juntos(raiz, juntos) if len(juntos) > 1 else None
        saidas = {caminho: (dados, "") for caminho, dados in (prontos or {}).items()}
        sozinhos = [(caminho, dados) for caminho, dados in arquivos.items() if caminho not in saidas]
        with ThreadPoolExecutor() as fila:
            resultados = fila.map(lambda par: self._sozinho(raiz, *par), sozinhos)
            saidas.update(zip([caminho for caminho, _ in sozinhos], resultados))
        return saidas

    def _entra_no_lote(self, caminho):
        return Path(caminho).suffix in self.extensoes and not PASTAS_PULADAS.intersection(Path(caminho).parts[:-1])

    def _juntos(self, raiz, arquivos):
        with tempfile.TemporaryDirectory(prefix="formatar-") as pasta:
            for caminho, dados in arquivos.items():
                alvo = Path(pasta) / caminho
                alvo.parent.mkdir(parents=True, exist_ok=True)
                alvo.write_bytes(dados)
            alvos = [f"./{caminho}" for caminho in arquivos] if "{}" in self.no_lote else []
            fixos = [a for a in self.no_lote if a != "{}"]
            comando = [self.executavel(raiz), *self.antes_da_config, str(raiz / self.config), *fixos, *alvos]
            if subprocess.run(comando, cwd=pasta, capture_output=True, check=False).returncode != 0:
                return None
            return {caminho: (Path(pasta) / caminho).read_bytes() for caminho in arquivos}

    def _sozinho(self, raiz, caminho, dados):
        resposta = self.filtrar(raiz, caminho, dados)
        if resposta.returncode != 0:
            erro = resposta.stderr.decode("utf-8", errors="replace").strip().split("\n")[0]
            return dados, erro or f"saiu com {resposta.returncode}"
        return resposta.stdout, ""

    def comando(self, caminhos):
        programa = f"{self.pasta}/{self.nome}" if self.pasta else self.nome
        return shlex.join([programa, *self.antes_da_config, self.config, *caminhos])


FORMATADORES = (
    Formatador(
        "ruff",
        (".py",),
        "scripts/freios/ruff.toml",
        "",
        ("format", "--config"),
        ("--stdin-filename={}", "-"),
        ("--no-cache", "{}"),
        "pip install -r scripts/freios/requirements.txt",
    ),
    Formatador(
        "oxfmt",
        (".ts", ".mts", ".js", ".mjs", ".cjs"),
        "scripts/freios/oxfmtrc.json",
        "scripts/freios/node_modules/.bin",
        ("-c",),
        ("--stdin-filepath={}",),
        ("--with-node-modules", "."),
        "python3 -m scripts.freios.dependencias",
    ),
)


@dataclass(frozen=True)
class Exame:
    entrada: object
    formatador: Formatador
    antes: bytes = b""
    depois: bytes = None
    recusa: str = ""
    falha: str = ""


def _formatador_de(ctx, caminho):
    extensao = Path(caminho).suffix.lower()
    for formatador in FORMATADORES:
        if extensao in formatador.extensoes and (Path(ctx.raiz) / formatador.config).is_file():
            return formatador
    return None


def _candidatos(ctx, caminhos):
    escolhidos = []
    for entrada in ctx.alvos:
        formatador = _formatador_de(ctx, entrada.caminho)
        if formatador and entrada.caminho in caminhos and entrada.modo in MODOS_DE_ARQUIVO:
            escolhidos.append((entrada, formatador))
    return escolhidos


def _funcoes_que_crescem(ctx, caminho, antes, depois):
    if not caminho.endswith(".py") or ctx.excecao("funcoes", caminho):
        return ""
    teto = ctx.limites["funcoes"]["linhas_maximas"]
    medidas = {}
    for dados in (antes, depois):
        longas = funcoes_longas(dados.decode("utf-8", errors="replace"), teto)
        medidas[dados] = {nome: linhas for _, nome, linhas in sorted(longas, key=lambda item: item[2])}
    for nome, linhas in medidas[depois].items():
        if linhas > medidas[antes].get(nome, 0):
            return f"a função {nome} passaria a ter {linhas} linhas, teto {teto}"
    return ""


def _estouro(ctx, caminho, antes, depois):
    if not ctx.excecao("tamanho", caminho):
        teto = ctx.limites["tamanho"]
        for medir, chave, unidade in ((len, "bytes_maximos", "bytes"), (contar_linhas, "linhas_maximas", "linhas")):
            valor = medir(depois)
            if valor > teto[chave] and valor > medir(antes):
                return f"o arquivo passaria a ter {valor} {unidade}, teto {teto[chave]}"
    return _funcoes_que_crescem(ctx, caminho, antes, depois)


def _como_instalar(ctx, formatador):
    modulos = Path(ctx.raiz) / "scripts/freios/node_modules"
    if formatador.pasta and modulos.is_dir() and not modulos.is_symlink():
        return "npm ci --prefix scripts/freios"
    return formatador.instalar


def _examinar(ctx, par, lido):
    entrada, formatador = par
    if lido is None:
        falta = f"{formatador.nome} não está instalado (rode {_como_instalar(ctx, formatador)})"
        return Exame(entrada, formatador, falha=falta)
    antes, (depois, erro) = lido
    if erro:
        return Exame(entrada, formatador, falha=f"{formatador.nome} falhou: {erro}")
    if depois == antes:
        return Exame(entrada, formatador)
    return Exame(entrada, formatador, antes, depois, _estouro(ctx, entrada.caminho, antes, depois))


def _examinar_todos(ctx, candidatos):
    lotes = {}
    for entrada, formatador in candidatos:
        if formatador.executavel(ctx.raiz) is not None:
            lotes.setdefault(formatador, {})[entrada.caminho] = ctx.ler(entrada)
    lidos = {}
    with ThreadPoolExecutor() as fila:
        for lote, saidas in zip(lotes.values(), fila.map(lambda par: par[0].em_lote(ctx.raiz, par[1]), lotes.items())):
            lidos.update({caminho: (lote[caminho], saida) for caminho, saida in saidas.items()})
    return [_examinar(ctx, par, lidos.get(par[0].caminho)) for par in candidatos]


def _nao_formatados(exames):
    linhas = []
    for exame in exames:
        if exame.falha:
            linhas.append(f"NÃO formatei {exame.entrada.caminho}: {exame.falha}")
        elif exame.recusa:
            linhas.append(f"não formatei {exame.entrada.caminho}: {exame.recusa}; divida e formate as partes")
    return linhas


def _a_reescrever(exames):
    return [exame for exame in exames if exame.depois is not None and not exame.recusa]


def _indice_do_commit_parcial(pasta_do_git):
    nome = Path(os.environ.get("GIT_INDEX_FILE", "")).name
    return pasta_do_git / "index.lock" if nome.startswith("next-index-") else None


def _atualizar_o_indice_que_fica(raiz, indice, exame, sha):
    ambiente = {**os.environ, "GIT_INDEX_FILE": str(indice)}
    literal = f":(literal){exame.entrada.caminho}"
    atual = subprocess.run(
        ["git", "ls-files", "-s", "--", literal], cwd=raiz, env=ambiente, capture_output=True, check=True
    ).stdout.split()
    if atual[1:2] == [exame.entrada.sha.encode()]:
        registro = f"{exame.entrada.modo},{sha},{exame.entrada.caminho}"
        subprocess.run(["git", "update-index", "--cacheinfo", registro], cwd=raiz, env=ambiente, check=True)


def _gravar_no_disco(raiz, exame):
    arquivo = Path(raiz) / exame.entrada.caminho
    if arquivo.is_symlink() or not arquivo.is_file():
        return False
    disco = arquivo.read_bytes()
    for fim in (b"\n", b"\r\n"):
        if disco == exame.antes.replace(b"\n", fim):
            arquivo.write_bytes(exame.depois.replace(b"\n", fim))
            return True
    return False


def _gravar_objeto(raiz, exame):
    return git(raiz, "hash-object", "-w", "--no-filters", "--stdin", entrada=exame.depois).decode().strip()


def _por_no_stage(ctx, pasta_do_git, exames):
    with ThreadPoolExecutor() as fila:
        gravados = list(zip(exames, fila.map(lambda exame: _gravar_objeto(ctx.raiz, exame), exames)))
    registros = "".join(f"{e.entrada.modo} {sha}\t{e.entrada.caminho}\0" for e, sha in gravados)
    git(ctx.raiz, "update-index", "-z", "--index-info", entrada=registros.encode("utf-8"))
    parcial = _indice_do_commit_parcial(pasta_do_git)
    linhas = []
    for exame, sha in gravados:
        if parcial:
            _atualizar_o_indice_que_fica(ctx.raiz, parcial, exame, sha)
        ctx.trocar(replace(exame.entrada, sha=sha), exame.depois)
        linha = f"formatei {exame.entrada.caminho}"
        if not _gravar_no_disco(ctx.raiz, exame):
            linha += " só no stage; o disco ficou como estava (tem mudança fora do stage)"
        linhas.append(linha)
    return linhas


def formatar(ctx):
    candidatos = _candidatos(ctx, caminhos_do_commit(ctx.raiz))
    if not candidatos:
        return []
    pasta_do_git = Path(git(ctx.raiz, "rev-parse", "--absolute-git-dir").decode("utf-8").strip())
    if any((pasta_do_git / nome).exists() for nome in EM_ANDAMENTO):
        return ["não formatei: há merge, rebase, cherry-pick ou revert em andamento; o CI confere os arquivos da PR"]
    exames = _examinar_todos(ctx, candidatos)
    reescrever = _a_reescrever(exames)
    feitos = _por_no_stage(ctx, pasta_do_git, reescrever) if reescrever else []
    return feitos + _nao_formatados(exames)


def _caminhos_da_pr(ctx):
    ponto = ponto_de_comparacao(ctx.raiz, ctx.base)
    if ponto is None:
        ctx.avisos.append(f"formatacao: sem a base {ctx.base}, não sei quais arquivos são da mudança")
        return set()
    if not git(ctx.raiz, "ls-tree", "--name-only", ponto, "--", MARCA):
        ctx.avisos.append("formatacao: esta mudança saiu da base antes do formatador; nada é cobrado até trazer a base")
        return set()
    saida = git(ctx.raiz, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", ponto)
    return set(filter(None, saida.decode("utf-8", errors="replace").split("\0")))


def verificar(ctx):
    exames = _examinar_todos(ctx, _candidatos(ctx, _caminhos_da_pr(ctx)))
    achados = []
    no_ci = bool(os.environ.get("CI"))
    for exame, linha in zip([e for e in exames if e.falha or e.recusa], _nao_formatados(exames)):
        if exame.falha and no_ci:
            achados.append(Achado(ID, "", linha))
        else:
            ctx.avisos.append(linha)
    for formatador in FORMATADORES:
        tortos = [e.entrada.caminho for e in _a_reescrever(exames) if e.formatador is formatador]
        if tortos:
            detalhe = f"fora do formato: {', '.join(tortos)}\nconserte com: {formatador.comando(tortos)}"
            achados.append(Achado(ID, "", detalhe))
    return achados
