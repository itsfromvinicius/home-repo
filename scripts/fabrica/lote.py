from scripts.fabrica import check_da_porta, mesclar
from scripts.fabrica.comum import PRONTA, Recusa, gh, paginas, resumir, saida

NOME, MAXIMO, VOLTAS = "Fila", 5, 5
ESPERA, SOZINHA = "Espera a vez na fila de merge", "O lote falhou: vai sozinha"


class LoteFalhou(Exception):
    pass


def anotar(ambiente, titulo, **mais):
    dado = {"name": NOME, "conclusion": "neutral", "output": {"title": titulo, "summary": titulo}, **mais}
    check_da_porta.gravar(ambiente["GITHUB_REPOSITORY"], ambiente["HEAD"], dado)


def esperar(ambiente):
    mesclar.esperar(ambiente)
    anotar(ambiente, ESPERA, external_id=ambiente["GITHUB_RUN_ID"])


def aceita_lote(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    um = check_da_porta.ultimos(repo, ambiente["HEAD"]).get(NOME)
    if not um or um["output"]["title"] != ESPERA:
        return False
    return gh(f"repos/{repo}/actions/runs/{um['external_id']}")["status"] != "completed"


def pode(ambiente):
    try:
        mesclar.exigir_que_pode(ambiente)
    except Recusa:
        return False
    return True


def companheiras(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    if not aceita_lote(ambiente):
        return []
    achadas = []
    for uma in paginas(f"repos/{repo}/issues?labels={PRONTA}&state=open&per_page=100"):
        if "pull_request" not in uma or str(uma["number"]) == ambiente["NUMERO"]:
            continue
        head = gh(f"repos/{repo}/pulls/{uma['number']}")["head"]["sha"]
        outra = {**ambiente, "NUMERO": str(uma["number"]), "HEAD": head}
        if aceita_lote(outra) and pode(outra):
            achadas.append(outra)
        if len(achadas) == MAXIMO - 1:
            break
    return achadas


def somar_as_outras(outras, ramo, junta, dono):
    entraram = []
    for outra in outras:
        try:
            junta = mesclar.somar(outra, ramo, junta.commit, dono)
        except Recusa as erro:
            resumir(outra, f"A PR #{outra['NUMERO']} fica para a vez dela: {erro}")
            continue
        entraram.append(outra)
    return junta, entraram


def testar(repo, ramo, soma, todas):
    try:
        mesclar.testar(repo, ramo, soma)
    except Recusa as erro:
        if len(todas) == 1:
            raise
        for uma in todas:
            anotar(uma, SOZINHA)
        raise LoteFalhou(str(erro)) from erro


def tentar(ambiente, ramo, outras):
    repo, principal = ambiente["GITHUB_REPOSITORY"], ambiente["PRINCIPAL"]
    dono = mesclar.exigir_que_pode(ambiente)["base"]["repo"]["owner"]
    antes = mesclar.ponta(repo, principal)
    mesclar.criar_ramo(repo, ramo, antes)
    try:
        junta = mesclar.somar(ambiente, ramo, antes, dono)
        junta, entraram = somar_as_outras(outras, ramo, junta, dono)
        todas = [ambiente, *entraram]
        ja_testada = junta.arvore == mesclar.arvore(repo, ambiente["HEAD"])
        if ja_testada:
            resumir(ambiente, f"A soma tem a mesma árvore do commit {ambiente['HEAD']}, já testado: não testa de novo")
        else:
            testar(repo, ramo, junta.commit, todas)
        mesclar.exigir_que_pode(ambiente)
        if not all(map(pode, entraram)):
            raise LoteFalhou("uma PR do lote mudou durante o teste")
        mesclar.levar_os_checks(repo, [uma["HEAD"] for uma in todas], junta.commit, ja_testada)
        if not mesclar.avancar(repo, principal, antes, junta.commit):
            return None
        resumir(ambiente, "Entraram: " + ", ".join(f"#{uma['NUMERO']}" for uma in todas))
        return junta.commit
    except mesclar.JaEntrou:
        return antes
    finally:
        mesclar.apagar_ramo(repo, ramo)


def insistir(ambiente, outras, nome):
    base = f"fila/{ambiente['NUMERO']}-{ambiente['GITHUB_RUN_ID']}-{ambiente.get('TENTATIVA', '0')}{nome}"
    soma = next((soma for volta in range(VOLTAS) if (soma := tentar(ambiente, f"{base}{volta}", outras))), None)
    if not soma:
        raise Recusa(f"a main não aceitou a soma em {VOLTAS} tentativas")
    return soma


def em_lote(ambiente):
    outras = companheiras(ambiente)
    if not outras:
        return None
    try:
        return insistir(ambiente, outras, "l")
    except LoteFalhou as erro:
        resumir(ambiente, f"O lote não entrou, agora uma a uma: {erro}")
    return None


def entrou_em_outro_lote(ambiente):
    pr = gh(f"repos/{ambiente['GITHUB_REPOSITORY']}/pulls/{ambiente['NUMERO']}")
    certa = pr["head"]["sha"] == ambiente["HEAD"] and pr["base"]["ref"] == ambiente["PRINCIPAL"]
    return pr["merge_commit_sha"] if pr["merged"] and certa else None


def juntar(ambiente):
    soma = entrou_em_outro_lote(ambiente) or em_lote(ambiente) or insistir(ambiente, [], "")
    saida(ambiente, commit=soma)
