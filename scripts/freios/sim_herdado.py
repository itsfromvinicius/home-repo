import subprocess

from scripts.freios.graves import sim_registrado

PRINCIPAL = "main"
SEGUNDOS = 60
JUNCOES = 20


def git(pasta, *args):
    comando = ["git", "-C", pasta, *args]
    return subprocess.run(comando, capture_output=True, text=True, check=True, timeout=SEGUNDOS).stdout.strip()


def buscar(pasta, numero):
    ramos = (f"+refs/heads/{PRINCIPAL}:refs/remotes/origin/{PRINCIPAL}", f"refs/pull/{int(numero)}/head")
    comando = ["git", "-C", pasta, "fetch", "--no-tags", "--no-recurse-submodules", "origin", *ramos]
    subprocess.run(comando, capture_output=True, check=False, timeout=SEGUNDOS)


def antes_da_juncao(pasta, head):
    pais = git(pasta, "show", "-s", "--format=%P", head).split()
    if len(pais) != 2:
        return None
    anterior, trazido = pais
    git(pasta, "merge-base", "--is-ancestor", trazido, f"refs/remotes/origin/{PRINCIPAL}")
    sem_conflito = git(pasta, "merge-tree", "--write-tree", anterior, trazido)
    return anterior if sem_conflito == git(pasta, "show", "-s", "--format=%T", head) else None


def commit_assinado(pasta, head, assinados):
    for _ in range(JUNCOES):
        head = antes_da_juncao(pasta, head)
        if head is None or head in assinados:
            return head
    return None


def assinados_antes(registros, head):
    lidos = ((registro, getattr(registro, "revisao_do_dono", None)) for registro in registros)
    return {sha for registro, sha in lidos if sha and sha != head and sim_registrado(registro, sha)}


def no_head(registro, anterior, head):
    copia = type(registro)(registro.replace(anterior, head))
    copia.__dict__.update(registro.__dict__, herdado=True)
    for campo in ("revisao_do_dono", "commit_id"):
        if getattr(registro, campo, None) == anterior:
            setattr(copia, campo, head)
    return copia


def herdar(pasta, numero, dados):
    registros, head = dados["registros"], dados["head"]
    assinados = assinados_antes(registros, head)
    if not assinados or dados.get("base") != PRINCIPAL:
        return dados
    try:
        buscar(pasta, numero)
        anterior = commit_assinado(pasta, head, assinados)
    except (OSError, subprocess.SubprocessError):
        return dados
    if not anterior:
        return dados
    copias = [no_head(um, anterior, head) for um in registros if f"Head: {anterior}" in um]
    em_ordem = sorted([*registros, *copias], key=lambda um: um.quando)
    return dict(dados, registros=em_ordem, herdado=anterior)
