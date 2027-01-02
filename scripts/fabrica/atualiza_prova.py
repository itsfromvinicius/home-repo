import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica.atualiza_escrita import linhas_do_diff
from scripts.fabrica.rigor import REGRAS_DOS_AGENTES
from scripts.mutar import ligados

PRAZO = 300
DA_EXECUCAO = ("GITHUB_", "GH_", "RUNNER_", "ACTIONS_", "FABRICA_")
IMPORTACAO = re.compile(r"^(?:from \S+ import |import )")
INSTRUCOES = (".agents/", ".sandcastle/", ".pi/", ".claude/")
PROVADA, DISPENSADA, SEM_PROVA = "provada", "dispensada", "sem"


def e_codigo(nome):
    ultimo = nome.rsplit("/", 1)[-1].lower()
    if not ultimo.endswith((".md", ".txt")) or ultimo.startswith("requirements"):
        return True
    return nome.startswith(INSTRUCOES) or ultimo in REGRAS_DOS_AGENTES


def linhas_cruas(antes, depois):
    opcoes = ("--text", "--no-ext-diff", "--no-textconv", "--no-renames", "--unified=0")
    for nome, sinal, linha in linhas_do_diff(arvore.git("diff", *opcoes, antes, depois)):
        texto = linha.strip()
        if texto and not IMPORTACAO.match(texto) and e_codigo(nome):
            yield nome, sinal, linha


def linhas_mudadas(antes, depois):
    return ((nome, (sinal, linha.strip())) for nome, sinal, linha in linhas_cruas(antes, depois))


def reindentadas(antes, depois):
    recuos = defaultdict(lambda: {"+": set(), "-": set()})
    for nome, sinal, linha in linhas_cruas(antes, depois):
        recuos[nome, linha.strip()][sinal].add(len(linha) - len(linha.lstrip()))
    return {linha for linha, lados in recuos.items() if lados["+"] and lados["-"] and lados["+"] != lados["-"]}


def antes_e_depois(head, base, novo):
    ancestral = arvore.git("merge-base", head, base)
    return Counter(linhas_mudadas(ancestral, head)), Counter(linhas_mudadas(base, novo))


def codigo_novo(head, base, novo):
    antes, depois = antes_e_depois(head, base, novo)
    fora_do_lugar = depois - antes
    sumidas = Counter(linha for _, linha in (antes - depois).elements())
    novas = sem_deslocadas(linha for _, linha in fora_do_lugar.elements()) - sumidas
    da_pr = {texto for _, texto in reindentadas(arvore.git("merge-base", head, base), head)}
    recuadas = {nome for nome, texto in reindentadas(base, novo) if texto not in da_pr}
    return sorted(recuadas | {nome for nome, linha in fora_do_lugar if linha in novas})


def mudanca_perdida(head, base, novo):
    antes, depois = antes_e_depois(head, base, novo)
    chegaram = Counter(linha for _, linha in (depois - antes).elements())
    da_main = Counter(linha for _, linha in linhas_mudadas(arvore.git("merge-base", head, base), base))
    sumidas = antes - depois
    perdidas = Counter(linha for _, linha in sumidas.elements()) - chegaram - da_main
    return sorted({nome for nome, linha in sumidas if linha in perdidas})


def sem_deslocadas(linhas):
    contagem = Counter(linhas)
    inversas = {("+" if sinal == "-" else "-", texto): vezes for (sinal, texto), vezes in contagem.items()}
    return contagem - Counter(inversas)


def e_teste(nome):
    ultimo = nome.rsplit("/", 1)[-1]
    return ultimo.startswith("test_") and ultimo.endswith(".py")


def teste_de(nome):
    if e_teste(nome):
        return nome
    caminho = Path(nome)
    return (caminho.parent / f"test_{caminho.stem}.py").as_posix() if caminho.suffix == ".py" else None


def testes_dos(pasta, nomes):
    achados = {teste for nome in nomes if (teste := teste_de(nome))}
    return sorted(teste for teste in achados if (pasta / teste).is_file())


def testes_que_alcancam(pasta, nomes):
    alcancam = {teste for achados in ligados.testes_ligados(pasta, sorted(nomes)).values() for teste in achados}
    return sorted({*testes_dos(pasta, nomes), *filter(e_teste, alcancam)})


def passa(pasta, teste):
    partes = teste.removesuffix(".py").split("/")
    onde, modulo = pasta, ".".join(partes)
    if not all(parte.isidentifier() for parte in partes):
        onde, modulo = pasta / Path(teste).parent, partes[-1]
    limpo = {n: v for n, v in os.environ.items() if not n.startswith(DA_EXECUCAO)}
    limpo.pop("PYTHONPATH", None)
    comando = [sys.executable, "-B", "-m", "unittest", modulo]
    try:
        feito = subprocess.run(comando, cwd=onde, env=limpo, capture_output=True, timeout=PRAZO, check=False)
    except subprocess.TimeoutExpired:
        return False
    return feito.returncode == 0


class Copias:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.abertas = []

    def __enter__(self):
        return self

    def __call__(self, revisao):
        pasta = Path(self.temp.name) / str(len(self.abertas))
        arvore.git("worktree", "add", "-q", "--detach", str(pasta), revisao)
        self.abertas.append(pasta)
        return pasta

    def __exit__(self, *erro):
        for pasta in self.abertas:
            arvore.rodar("worktree", "remove", "--force", str(pasta))
        self.temp.cleanup()


def quebrados_pela_juncao(copias, head, base, novo):
    resultado = copias(novo)
    _, automatica, conflitos = arvore.juncao_automatica(head, base)
    tocados = {*conflitos, *arvore.lista_z("diff", "--name-only", "--no-renames", automatica, novo)}
    testes = testes_que_alcancam(resultado, tocados)
    with ThreadPoolExecutor(os.cpu_count()) as fila:
        falhos = [teste for teste, passou in zip(testes, fila.map(partial(passa, resultado), testes)) if not passou]
    if not falhos:
        return []
    pais = [copias(head), copias(base)]
    return [t for t in falhos if all(passa(pai, t) for pai in pais if (pai / t).is_file())]


def sem_o_codigo(copias, revisoes, nome):
    novo, automatica = revisoes
    pasta = copias(novo)
    if arvore.rodar("cat-file", "-e", f"{automatica}:{nome}").returncode:
        (pasta / nome).unlink(missing_ok=True)
    else:
        arvore.git("-C", str(pasta), "checkout", "-q", automatica, "--", nome)
    return pasta


def provar(copias, head, base, novo):
    nomes = codigo_novo(head, base, novo)
    if not nomes:
        return DISPENSADA
    alvos = [nome for nome in nomes if not e_teste(nome)]
    _, automatica, conflitos = arvore.juncao_automatica(head, base)
    completa = copias(novo)
    da_pr = arvore.lista_z("diff", "--name-only", "--no-renames", base, novo)
    testes = testes_dos(completa, filter(e_teste, da_pr))
    if not testes or set(alvos) & set(conflitos) or not all(passa(completa, t) for t in testes):
        return SEM_PROVA
    for nome in alvos:
        antes = sem_o_codigo(copias, (novo, automatica), nome)
        if all(passa(antes, teste) for teste in testes if (antes / teste).is_file()):
            return SEM_PROVA
    return PROVADA


def saida(**campos):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as arquivo:
        for chave, valor in campos.items():
            print(f"{chave}={valor}", file=arquivo)


def main():
    head, base = os.environ["HEAD_SHA"], os.environ["BASE_SHA"]
    arvore.git("fetch", "--no-tags", os.environ["PACOTE"], "HEAD")
    novo = arvore.git("rev-parse", "FETCH_HEAD")
    with Copias() as copias:
        if falhos := quebrados_pela_juncao(copias, head, base, novo):
            motivo = f"arquivo {arvore.citar(falhos)} barrado pela regra: os testes dos arquivos mexidos passam antes de publicar"
            saida(motivo=motivo)
            raise SystemExit(motivo)
        saida(prova=provar(copias, head, base, novo))


if __name__ == "__main__":
    main()
