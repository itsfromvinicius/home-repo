import os
import re
from pathlib import Path

from scripts.fabrica import estado, historico_paradas, paradas
from scripts.fabrica.atualiza_git import PARADA
from scripts.fabrica.recibo import BOT

ROTULO = estado.ATUALIZAR
RESOLVIDO = "resolvido"
SEM_AGENTE = "limpas"
PEDIR = "pedir"
SO_ETIQUETA = {RESOLVIDO, PEDIR}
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
    (r"\.github não ficou idêntica à junção automática do git", "A pasta `.github` difere da junção automática"),
    (r"a PR não muda \.github, mas a junção mudou", "A junção mudou a `.github` de uma PR que não mexe nela"),
    (rf"conflito dentro de `\.github`: {NOMES}", "Há conflito dentro de `.github`"),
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
    libera="o fim do conflito: o atualizador tenta de novo quando a main andar; resolvido à mão, o chief pede a revisão.",
)
NO_GITHUB = "Há conflito dentro de `.github`"
MODO_LIMPAS = "Há conflito e a Fábrica está no modo `limpas`, que não chama o agente."
MOTIVO_ANTIGO = "O merge com conflito altera `.github`, que o publicador exige idêntica à principal."


def motivo_do_aviso(causa):
    return MODO_LIMPAS if causa == SEM_AGENTE else f"{NO_GITHUB}: {causa}."


def bloqueio_a_devolver(comentarios):
    da_atualizacao = (
        FALHA.motivo,
        NO_GITHUB,
        MODO_LIMPAS,
        MOTIVO_ANTIGO,
        "a PR conflita com a principal",
        "revisão não solicitada",
    )
    tirado = False
    for registro in reversed([r for item in comentarios if (r := historico_paradas.ler(item))]):
        if registro.acao == "Liberação":
            if not registro.motivo.startswith(historico_paradas.LIBERA_O_CONFLITO):
                return None
            tirado = tirado or registro.motivo == historico_paradas.TIROU_O_BLOQUEIO
        elif not registro.motivo.startswith(da_atualizacao):
            return registro.motivo if tirado else None
    return None


def devolver_bloqueio(gh, pr, anterior):
    if anterior:
        estado.na_pr(gh, pr, estado.BLOQUEIO, motivo=anterior)
    return bool(anterior)


def rotular(gh, pr):
    gh("label", "create", ROTULO, "--color", "1D76DB", "--force")
    estado.pedir_atualizacao(gh, pr)


def marcada(pr):
    return any(item["name"] == ROTULO for item in pr["labels"])


def retirar(gh, pr):
    if marcada(pr):
        estado.editar(gh, "pr", pr["number"])(False, ROTULO)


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


def recusa_publicada(comentarios):
    do_robo = [item["body"] or "" for item in comentarios if (item.get("user") or {}).get("login") == BOT]
    return next((corpo for corpo in reversed(do_robo) if corpo.startswith(PARADA)), "")


def aviso_da_falha():
    aviso = FALHA._replace(motivo=f"{FALHA.motivo}. {causa_registrada()}")
    if url := os.environ.get("RUN_URL"):
        return aviso._replace(acao=f"Confira a [execução do atualizador]({url}) e resolva o conflito.")
    return aviso


def marcar_falha(alvo, pr, recibo):
    if any(item["name"] == estado.PESSOA for item in pr["labels"]):
        return estado.soltar(alvo.exigir, pr)
    estado.na_pr(alvo.exigir, pr, estado.BLOQUEIO, motivo=FALHA.motivo)
    paradas.comentar(alvo, aviso_da_falha(), recibo=recibo)


def segura_o_laco(pr, acao):
    nomes = {item["name"] for item in pr["labels"]}
    livre = not nomes & {estado.BLOQUEIO, estado.PESSOA}
    vivo = livre and ROTULO in nomes and not pr.get("mergeable")
    return acao in ("sem-escrita", "desligado") or (acao != "falha" and vivo)


def resolvido(pr, detalhe):
    if marcada(pr) and detalhe["mergeStateStatus"] not in {"DIRTY", "UNKNOWN"}:
        return dict(numero=pr["number"], novo=None, manual=RESOLVIDO)
    return None


def so_etiqueta(gh, cliente, plano):
    pr, detalhe = cliente.ler(plano["numero"])
    if plano["manual"] == PEDIR:
        return None if marcada(pr) else rotular(gh, pr)
    if resolvido(pr, detalhe) and not devolver_bloqueio(gh, pr, cliente.bloqueio_anterior(pr["number"])):
        retirar(gh, pr)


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


def avisar(api, cliente, gh, plano):
    numero, head, causa = plano["numero"], plano["head"], plano["manual"]
    marca = f"<!-- agent:update-branch {causa if causa == SEM_AGENTE else 'dentro-de-github'} {head} -->"
    if ja_comentou(api, (cliente.repo, numero), api("user")["login"], marca):
        return
    motivo = motivo_do_aviso(causa)
    estado.na_pr(gh, cliente.ler(numero)[0], estado.BLOQUEIO, motivo=motivo)
    corpo = (
        f"{marca}\nA atualização automática parou no head `{head}`. "
        f"{motivo}\n\n"
        "Responsável: chief. Resolva o conflito manualmente e confira os arquivos afetados.\n\n"
        f"O que libera: {FALHA.libera}"
    )
    gh("pr", "comment", str(numero), "--body", corpo)
