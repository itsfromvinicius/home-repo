import re
import subprocess

from scripts.freios.graves import sim_registrado
from scripts.freios.juncao_de_imports import so_juntou_os_lados

CITADO = re.compile(r"\b[0-9a-f]{7,40}\b", re.I)
PRINCIPAL = "main"
DA_JUNCAO = "junção da Fábrica"
SEGUNDOS = 60
JUNCOES = 20


def git(pasta, *args):
    comando = ["git", "-C", pasta, *args]
    return subprocess.run(comando, capture_output=True, text=True, check=True, timeout=SEGUNDOS).stdout.strip()


def buscar(pasta, numero):
    ramos = (f"+refs/heads/{PRINCIPAL}:refs/remotes/origin/{PRINCIPAL}", f"refs/pull/{int(numero)}/head")
    comando = ["git", "-C", pasta, "fetch", "--no-tags", "--no-recurse-submodules", "origin", *ramos]
    subprocess.run(comando, capture_output=True, check=False, timeout=SEGUNDOS)


def juncoes_limpas(registros):
    lidos = ((registro, getattr(registro, "revisao_do_dono", None)) for registro in registros)
    return {
        sha
        for registro, sha in lidos
        if sha and f"\nVeredito: CLEAN\nHead: {sha}\n" in registro and f"\nRevisor: {DA_JUNCAO} " in registro
    }


def pais_da_juncao(pasta, head):
    pais = git(pasta, "show", "-s", "--format=%P", head).split()
    if len(pais) != 2:
        return None
    git(pasta, "merge-base", "--is-ancestor", pais[1], f"refs/remotes/origin/{PRINCIPAL}")
    return pais


def antes_da_juncao(pasta, head):
    pais = pais_da_juncao(pasta, head)
    if pais is None:
        return None
    try:
        sem_conflito = git(pasta, "merge-tree", "--write-tree", *pais)
    except subprocess.CalledProcessError as erro:
        if erro.returncode != 1:
            raise
        return pais[0] if so_juntou_os_lados(pasta, *pais, head) else None
    return pais[0] if sem_conflito == git(pasta, "show", "-s", "--format=%T", head) else None


def antes_da_registrada(pasta, head):
    pais = pais_da_juncao(pasta, head)
    return pais[0] if pais and so_reconciliou(pasta, pais, head) else None


def so_reconciliou(pasta, pais, head):
    comando = ["git", "-C", pasta, "merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", *pais]
    feito = subprocess.run(comando, capture_output=True, text=True, check=False, timeout=SEGUNDOS)
    if feito.returncode not in (0, 1):
        return False
    arvore, *em_conflito = feito.stdout.split("\0")
    mudados = git(pasta, "diff", "--name-only", "--no-renames", "-z", arvore, head).split("\0")
    return set(mudados) <= {*em_conflito, ""}


def commits_ate_o_sim(pasta, head, assinados, limpas=()):
    passados = []
    for _ in range(JUNCOES):
        head = (antes_da_registrada if head in limpas else antes_da_juncao)(pasta, head)
        if head is None:
            return []
        passados.append(head)
        if head in assinados:
            return passados
    return []


def assinados_antes(registros, head):
    lidos = ((registro, getattr(registro, "revisao_do_dono", None)) for registro in registros)
    return {sha for registro, sha in lidos if sha and sha != head and sim_registrado(registro, sha)}


def no_head(registro, passados, head):
    def trocar(citado):
        return head if any(sha.startswith(citado[0].lower()) for sha in passados) else citado[0]

    copia = type(registro)(CITADO.sub(trocar, registro))
    copia.__dict__.update(registro.__dict__, herdado=True)
    for campo in ("revisao_do_dono", "commit_id"):
        if getattr(registro, campo, None) in passados:
            setattr(copia, campo, head)
    return copia


def herdar(pasta, numero, dados):
    registros, head = dados["registros"], dados["head"]
    assinados = assinados_antes(registros, head)
    if not assinados or dados.get("base") != PRINCIPAL:
        return dados
    try:
        buscar(pasta, numero)
        passados = commits_ate_o_sim(pasta, head, assinados, juncoes_limpas(registros))
    except (OSError, subprocess.SubprocessError):
        return dados
    if not passados:
        return dados
    pares = [(um, no_head(um, passados, head)) for um in registros]
    copias = [copia for um, copia in pares if copia != um]
    em_ordem = sorted([*registros, *copias], key=lambda um: um.quando)
    return dict(dados, registros=em_ordem, herdado=passados[-1])
