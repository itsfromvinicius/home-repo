from scripts.fabrica import estado, paradas

ROTULO = "agent:conflito"
RESOLVIDO = "resolvido"
SEM_AGENTE = "limpas"
FALHA = paradas.Aviso(
    "falha ao atualizar o ramo",
    "chief",
    "Confira a execução do atualizador e resolva o conflito.",
    libera="o fim do conflito com a main; o atualizador retira `agent:conflito` e a Fábrica pede a revisão.",
)
MOTIVOS = {
    True: "O merge com conflito altera `.github`, que o publicador exige idêntica à principal.",
    SEM_AGENTE: "Há conflito e a Fábrica está no modo `limpas`, que não chama o agente.",
}


def rotular(gh, numero):
    gh("label", "create", ROTULO, "--color", "B60205", "--force")
    estado.editar(gh, "pr", numero)(True, ROTULO)


def estava_bloqueada(alvo):
    for evento in reversed(alvo.cliente.todas(f"issues/{alvo.numero}/events")):
        troca = evento["event"], (evento.get("label") or {}).get("name")
        if troca == ("unlabeled", estado.BLOQUEIO):
            return True
        if troca == ("labeled", estado.ATIVA):
            return False
    return False


def marcar_falha(alvo, pr, recibo):
    if any(item["name"] == estado.PESSOA for item in pr["labels"]):
        return estado.soltar(alvo.exigir, pr)
    rotular(alvo.exigir, alvo.numero)
    aviso = FALHA
    if estava_bloqueada(alvo):
        estado.na_pr(alvo.exigir, pr, estado.BLOQUEIO)
        aviso = FALHA._replace(libera="")
    else:
        estado.soltar(alvo.exigir, pr)
    paradas.comentar(alvo, aviso, recibo=recibo)


def resolvido(pr, detalhe):
    marcada = any(item["name"] == ROTULO for item in pr["labels"])
    if marcada and detalhe["mergeStateStatus"] not in {"DIRTY", "UNKNOWN"}:
        return dict(numero=pr["number"], novo=None, manual=RESOLVIDO)
    return None


def desmarcar(gh, pr, detalhe):
    if resolvido(pr, detalhe):
        estado.editar(gh, "pr", pr["number"])(False, ROTULO)


def sem_agente(plano):
    if plano["novo"] or plano["manual"]:
        return plano
    return {**plano, "manual": SEM_AGENTE}


def ja_comentou(api, alvo, autor, marca):
    repo, numero = alvo
    rota = f"repos/{repo}/issues/{numero}/comments?per_page=100"
    paginas = api("--paginate", "--slurp", rota)
    return any(
        item["user"]["login"] == autor and marca in item["body"].splitlines() for pagina in paginas for item in pagina
    )


def avisar(api, gh, repo, plano):
    numero, head, causa = plano["numero"], plano["head"], plano["manual"]
    rotular(gh, numero)
    marca = f"<!-- agent:update-branch {'github' if causa is True else causa} {head} -->"
    if ja_comentou(api, (repo, numero), api("user")["login"], marca):
        return
    corpo = (
        f"{marca}\nA atualização automática parou no head `{head}`. "
        f"{MOTIVOS[causa]}\n\n"
        "Responsável: chief. Resolva o conflito manualmente e confira os arquivos afetados."
    )
    gh("pr", "comment", str(numero), "--body", corpo)
