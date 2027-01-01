import os
import re
from pathlib import Path

from scripts.fabrica import estado, paradas
from scripts.fabrica.atualiza_git import PARADA

ROTULO = "agent:conflito"
RESOLVIDO = "resolvido"
SEM_AGENTE = "limpas"
MARCAR = "marcar"
SO_ETIQUETA = {RESOLVIDO, MARCAR}
NOME = r"`[^`\n]+`"
NOMES = rf"{NOME}(?:, {NOME})*"
VEDADO = rf"{NOME} \((?:lugar vedado ao agente|apagado, renomeado, link ou submódulo|binário)\)"
RECUSAS = (
    (r"git (?:-C|[a-z-]+) falhou", "Um comando do git falhou"),
    (r"git merge-base não confirmou a relação entre os commits", "O git não relacionou os commits"),
    (r"git merge-tree não informou a árvore do conflito", "O git não informou a árvore do conflito"),
    (r"git merge-tree falhou sem produzir conflito", "A prévia da mescla falhou"),
    (r"git merge falhou sem informar conflito", "A mescla falhou sem indicar conflito"),
    (r"o resultado não é um único merge do head com a principal", "O resultado não é a mescla esperada"),
    (r"\.github não ficou idêntica à branch principal", "A pasta `.github` difere da principal"),
    (r"o merge deixou marcadores de conflito nas linhas da PR", "Ficaram marcadores de conflito"),
    (r"o merge ainda está em andamento", "A mescla não terminou"),
    (r"o agente deixou mudanças fora do commit", "O agente deixou mudanças fora do commit"),
    (rf"o agente mudou arquivo fora do conflito: {NOMES}", "O agente mudou arquivo fora do conflito"),
    (rf"o agente mudou o modo do arquivo em conflito: {NOME}", "O agente mudou o modo de um arquivo"),
    (rf"o conflito deixou de ser arquivo comum: {NOME}", "Um conflito deixou de ser arquivo comum"),
    (rf"o conflito mudou durante a leitura: {NOME}", "Um conflito mudou durante a leitura"),
    (rf"o agente não pode gravar o conflito em {VEDADO}(?:, {VEDADO})*", "Há conflito que o agente não grava"),
    (rf"o conflito em {NOMES} só é resolvido no modo tudo", "O conflito só é resolvido no modo `tudo`"),
    (rf"a resolução é binária: {NOME}", "A resolução é binária"),
    (r"o ramo andou antes do merge", "O ramo andou antes da mescla"),
)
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


def causa_registrada():
    envelope = rf"{re.escape(PARADA)}(.+)\. O chief deve juntar à mão\."
    if recusa := re.fullmatch(envelope, comeco_do_arquivo("comment.md")):
        for padrao, frase in RECUSAS:
            if re.fullmatch(padrao, recusa[1]):
                return frase
    return "Motivo não reconhecido; veja a execução"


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
    vivo = livre and ROTULO in nomes and not pr.get("mergeable")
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
