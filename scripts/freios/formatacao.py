import os
import shlex
import shutil
import subprocess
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
    instalar: str

    def executavel(self, raiz):
        if not self.pasta:
            return shutil.which(self.nome)
        return shutil.which(self.nome, path=os.pathsep.join(map(str, (AO_LADO, Path(raiz).resolve() / self.pasta))))

    def filtrar(self, raiz, caminho, dados):
        nome = [parte.format(caminho) for parte in self.pela_entrada]
        comando = [self.executavel(raiz), *self.antes_da_config, self.config, *nome]
        return subprocess.run(comando, cwd=raiz, input=dados, capture_output=True, check=False)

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
        ("--stdin-filename", "{}", "-"),
        "pip install -r scripts/freios/requirements.txt",
    ),
    Formatador(
        "oxfmt",
        (".ts", ".mts", ".js", ".mjs", ".cjs"),
        "scripts/freios/oxfmtrc.json",
        "scripts/freios/node_modules/.bin",
        ("-c",),
        ("--stdin-filepath={}",),
        "npm ci --prefix scripts/freios",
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


def _examinar(ctx, par):
    entrada, formatador = par
    if formatador.executavel(ctx.raiz) is None:
        return Exame(entrada, formatador, falha=f"{formatador.nome} não está instalado (rode {formatador.instalar})")
    antes = ctx.ler(entrada)
    resposta = formatador.filtrar(ctx.raiz, entrada.caminho, antes)
    if resposta.returncode != 0:
        erro = resposta.stderr.decode("utf-8", errors="replace").strip().split("\n")[0]
        return Exame(entrada, formatador, falha=f"{formatador.nome} falhou: {erro}")
    depois = resposta.stdout
    if depois == antes:
        return Exame(entrada, formatador)
    return Exame(entrada, formatador, antes, depois, _estouro(ctx, entrada.caminho, antes, depois))


def _examinar_todos(ctx, candidatos):
    with ThreadPoolExecutor() as fila:
        return list(fila.map(lambda par: _examinar(ctx, par), candidatos))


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
