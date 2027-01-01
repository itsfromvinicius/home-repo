import os
import subprocess
import sys

Fail = None
crew = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEGUNDOS = 60


def fabrica():
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.fabrica import agente, porta

    return agente, porta


def freios():
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.freios import github_api, registro_da_pr, registro_texto

    return github_api, registro_da_pr, registro_texto


def git(*args):
    feito = subprocess.run(["git", "-C", crew.ROOT, *args], capture_output=True, timeout=SEGUNDOS, check=False)
    if feito.returncode != 0:
        raise OSError("git %s: %s" % (args[0], feito.stderr.decode("utf-8", "replace").strip()[:200]))
    return feito.stdout.decode("utf-8", "replace")


def mudancas_cruas(head):
    git("fetch", "--quiet", "origin", "main", head)
    return git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", "origin/main...%s" % head)


def travas(slug, bruto, do_repo=()):
    agente, porta = fabrica()
    try:
        mudancas = agente.ler_mudancas(bruto)
    except agente.ListaCortada as corte:
        return [str(corte), *porta.vetos_do_repo(slug)]
    protegidos = agente.protegidos_em(mudancas, do_repo)
    ditos = porta.lista_curta(protegidos) + agente.caminhos_do_repo().aviso(do_repo)
    return porta.vetos_das_mudancas(slug, mudancas) + (["mexe em arquivo protegido: %s" % ditos] if protegidos else [])


def revisor_confirma(registros, head):
    registro, texto = freios()[1:]
    ditas = [
        dita
        for textos in registro.do_head_de(registro.com_veredito(registros), head)
        for dita in texto.valores_de(textos, "Porta")
    ]
    return bool(ditas) and all(
        fabrica()[1].DE_IDA_E_VOLTA.fullmatch(texto.sem_caixa_nem_acento(dita)) for dita in ditas
    )


def motivos(ficha, dados, bruto):
    slug, head = ficha["slug"], ficha["head"]
    registro, porta = freios()[1], fabrica()[1]
    dita, falta = porta.porta_do_autor(dados["corpo"])
    vale, recado = registro.conferir(registro.pr_lida(dados, slug, RAIZ))
    conferido = {
        "o head da PR não é o commit que você conferiu": dados["head"] != head,
        "a PR não entra direto na main": dados["base"] != "main",
        falta: dita != porta.IDA_E_VOLTA,
        "o revisor não confirmou a porta (linha «Porta: two-way», só com a palavra, no registro deste commit)": not revisor_confirma(
            dados["registros"], head
        ),
        recado: not vale,
    }
    return [motivo for motivo, falhou in conferido.items() if falhou] + travas(
        slug, bruto, dados.get("sensiveis_do_repo", ())
    )


def recusa(ficha):
    api = freios()[0]
    try:
        dados = api.ler_pr(api.Cliente(dict(os.environ, GITHUB_REPOSITORY=ficha["slug"])), ficha["numero"])
        bruto = mudancas_cruas(ficha["head"])
    except (api.ErroDoGitHub, OSError, subprocess.TimeoutExpired) as e:
        raise Fail(
            crew.module("crew_mesclar").PASSO, "não li a PR %s para saber se tem volta: %s" % (ficha["pr"], e)
        ) from e
    achados = motivos(ficha, dados, bruto)
    if not achados:
        return None
    return (
        "%s não entra sem o chief geral: %s. O que falta no corpo ou na revisão, peça a quem fez; se for sem volta, mande "
        '`crew.py tell chief "SEM VOLTA %s <sha>: o que muda, o que não se desfaz, sua recomendação"`'
        % (ficha["pr"], "; ".join(achados), ficha["pr"])
    )


def conferir(ficha):
    motivo = recusa(ficha)
    if motivo:
        raise Fail(crew.module("crew_mesclar").PASSO, motivo)
