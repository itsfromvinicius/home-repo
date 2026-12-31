import os
from pathlib import Path

from scripts.fabrica import estado, paradas
from scripts.fabrica.atualiza_git import PARADA
from scripts.fabrica.entrega import Segredo, exigir_sem_segredo

ROTULO = "agent:conflito"
RESOLVIDO = "resolvido"
SEM_AGENTE = "limpas"
MARCAR = "marcar"
SO_ETIQUETA = {RESOLVIDO, MARCAR}
LIMITE_DO_MOTIVO = 300
SEM_MARCACAO = str.maketrans("<>`", "‹›'")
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


def comeco_do_arquivo(nome):
    pasta = os.environ.get("OUTPUT_DIR")
    arquivo = Path(pasta or "", nome)
    if not pasta or arquivo.is_symlink() or not arquivo.is_file():
        return ""
    with arquivo.open(encoding="utf-8", errors="replace") as aberto:
        return aberto.read(10_000)


def recusa_da_mescla():
    comentario = comeco_do_arquivo("comment.md")
    return comentario if comentario.startswith(PARADA) else ""


def causa_registrada():
    bruto = comeco_do_arquivo("failure_reason.txt") or recusa_da_mescla()
    visivel = "".join(letra for letra in bruto if letra.isprintable() or letra in " \t\r\n")
    linha = " ".join(visivel.split())
    try:
        for texto in (bruto, linha, linha.encode("ascii", "ignore").decode()):
            exigir_sem_segredo("failure_reason.txt", texto)
    except Segredo:
        return "Motivo registrado retido, porque parece conter um segredo"
    linha = linha.translate(SEM_MARCACAO)
    if not linha:
        return "Sem motivo registrado"
    corte = "…" if len(linha) > LIMITE_DO_MOTIVO else ""
    return f"Motivo registrado: `{linha[:LIMITE_DO_MOTIVO]}{corte}`"


def aviso_da_falha():
    aviso = FALHA._replace(motivo=f"{FALHA.motivo}. {causa_registrada()}")
    if url := os.environ.get("RUN_URL"):
        return aviso._replace(acao=f"Confira a [execução do atualizador]({url}) e resolva o conflito.")
    return aviso


def marcar_falha(alvo, pr, recibo):
    if any(item["name"] == estado.PESSOA for item in pr["labels"]):
        return estado.soltar(alvo.exigir, pr)
    rotular(alvo.exigir, alvo.numero)
    aviso = aviso_da_falha()
    if any(item["name"] == estado.BLOQUEIO for item in pr["labels"]) or estava_bloqueada(alvo):
        estado.na_pr(alvo.exigir, pr, estado.BLOQUEIO, motivo=FALHA.motivo)
        aviso = aviso._replace(libera="")
    else:
        estado.soltar(alvo.exigir, pr)
    paradas.comentar(alvo, aviso, recibo=recibo)


def segura_o_laco(pr, acao):
    nomes = {item["name"] for item in pr["labels"]}
    livre = not nomes & {estado.BLOQUEIO, estado.PESSOA}
    vivo = livre and ROTULO in nomes and pr.get("mergeable") is not True
    return acao in ("sem-escrita", "desligado") or (acao != "falha" and vivo)


def resolvido(pr, detalhe):
    marcada = any(item["name"] == ROTULO for item in pr["labels"])
    if marcada and detalhe["mergeStateStatus"] not in {"DIRTY", "UNKNOWN"}:
        return dict(numero=pr["number"], novo=None, manual=RESOLVIDO)
    return None


def desmarcar(gh, pr, detalhe):
    if resolvido(pr, detalhe):
        estado.editar(gh, "pr", pr["number"])(False, ROTULO)


def na_espera(pr):
    if any(item["name"] == ROTULO for item in pr["labels"]):
        return None
    return dict(numero=pr["number"], novo=None, manual=MARCAR)


def so_etiqueta(gh, cliente, plano):
    if plano["manual"] == MARCAR:
        return rotular(gh, plano["numero"])
    return desmarcar(gh, *cliente.ler(plano["numero"]))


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
        "Responsável: chief. Resolva o conflito manualmente e confira os arquivos afetados.\n\n"
        f"O que libera: {FALHA.libera}"
    )
    gh("pr", "comment", str(numero), "--body", corpo)
