import json
import posixpath
import re
import sys
from collections import Counter

from scripts.fabrica import fluxos, laco
from scripts.freios.sim_no_pedido import decide_a_mescla

PONTA_DA_PR = re.compile(
    r"head\.(sha|ref)|head_(sha|ref|branch)|\bpull/|pr checkout|inputs\.(head|ramo)|client_payload"
    r"|\bgit\b.*\b(fetch|pull|clone|checkout|switch|worktree|merge(?!-))\b|download-artifact|run download|repo clone"
)
REF_DA_PRINCIPAL = re.compile(
    r"main|\$\{\{ *(github\.event\.repository\.default_branch|github\.sha|job\.workflow_sha) *\}\}"
)
CHAVE_NO_TEXTO = re.compile(r"(?i)\bsecrets\b|\.token\b|\bgithub *[\[)]")
ILEGIVEL = "não consegui ler o fluxo"
APROVA = "mexe em quem aprova ou mescla"
PADRAO = "padrão do repositório"
DA_MESCLA = (*laco.DO_CODIGO, laco.REGISTRO)


def ler(texto):
    try:
        import yaml  # noqa: PLC0415

        dados = yaml.safe_load(texto)
        dados = {("on" if campo is True else campo): valor for campo, valor in dados.items()}
        json.dumps(dados, sort_keys=True, default=str)
    except Exception:
        return None
    return dados


def folhas(valor, campo=""):
    if isinstance(valor, dict):
        for chave, dentro in valor.items():
            yield from folhas(dentro, str(chave))
    elif isinstance(valor, list):
        for dentro in valor:
            yield from folhas(dentro, campo)
    else:
        yield campo, str(valor)


def trabalhos(dados):
    jobs = dados.get("jobs")
    return {nome: job for nome, job in jobs.items() if isinstance(job, dict)} if isinstance(jobs, dict) else {}


def escritas(dados):
    achadas = set()
    for dono, job in trabalhos(dados).items():
        bloco = job.get("permissions", dados.get("permissions"))
        if isinstance(bloco, dict):
            achadas |= {(dono, nome) for nome, nivel in bloco.items() if nivel not in ("read", "none")}
        elif bloco != "read-all":
            achadas.add((dono, str(bloco or PADRAO)))
    return achadas


def partes(dados):
    geral = {campo: valor for campo, valor in dados.items() if campo not in ("jobs", "run-name")}
    return {"": geral, **trabalhos(dados)}


def segredos_da_parte(parte):
    yield from (par for par in folhas(parte) if CHAVE_NO_TEXTO.search(" ".join(par)))
    if "environment" in parte:
        yield "environment", str(parte["environment"])


def segredos(dados):
    todas = {**partes(dados), "run-name": {"run-name": dados.get("run-name")}}
    return Counter((dono, *par) for dono, parte in todas.items() for par in segredos_da_parte(parte))


def de_terceiros(dados):
    return {valor for campo, valor in folhas(dados) if campo == "uses" and not valor.startswith("./")}


def traz_a_ponta(parte):
    return any(
        PONTA_DA_PR.search(valor) or (campo == "ref" and not REF_DA_PRINCIPAL.fullmatch(valor))
        for campo, valor in folhas(parte)
    )


def gatilhos(dados):
    valor = dados.get("on")
    if isinstance(valor, str):
        return {valor: None}
    return dict.fromkeys(valor) if isinstance(valor, list) else valor


def inerte(antes, depois):
    def resto(dados):
        titulo = str(dados.get("run-name", ""))
        fora = () if CHAVE_NO_TEXTO.search(titulo) else ("run-name",)
        return json.dumps({k: v for k, v in dados.items() if k not in fora}, sort_keys=True, default=str)

    return resto(antes) == resto(depois)


def junta_ponta_e_chave(antes, depois):
    velhas, novas = partes(antes), partes(depois)
    com_chave = {dono for dono, *_ in [*escritas(depois), *segredos(depois)]}
    for dono in trabalhos(depois):
        mudou = (novas[""], novas[dono]) != (velhas[""], velhas.get(dono))
        if mudou and com_chave & {"", dono} and (traz_a_ponta(novas[""]) or traz_a_ponta(novas[dono])):
            return True
    return False


def roda_codigo_com_chave(antes, depois, texto):
    so_na_principal = set(gatilhos(depois) or ()) <= fluxos.SO_NA_PRINCIPAL
    if fluxos.pede_escrita_no_ramo(texto) or (segredos(depois) and not so_na_principal):
        return True
    return junta_ponta_e_chave(antes, depois)


def checks(dados):
    return {str(job.get("name") or dono) for dono, job in trabalhos(dados).items()}


def item_da_lista(antes, depois, novo):
    if any(nome in DA_MESCLA or "${{" in nome for nome in checks(depois) - checks(antes)):
        return APROVA
    if segredos(depois) - segredos(antes):
        return "pede segredo novo"
    if escritas(depois) - escritas(antes):
        return "pede permissão de escrita nova"
    if not novo and gatilhos(depois) != gatilhos(antes):
        return "troca o gatilho"
    if de_terceiros(depois) - de_terceiros(antes):
        return "usa ação de terceiros nova"
    return None


def motivo(nome, antes, depois):
    nome = posixpath.normpath(nome).lower()
    novo = antes is None
    velho = {} if novo else ler(antes)
    proposto = None if depois is None else ler(depois)
    if proposto is None or velho is None:
        return APROVA if decide_a_mescla(nome) else ILEGIVEL
    if not novo and inerte(velho, proposto):
        return None
    if decide_a_mescla(nome):
        return APROVA
    if achado := item_da_lista(velho, proposto, novo):
        return achado
    return "pode rodar código da PR com chave" if roda_codigo_com_chave(velho, proposto, depois) else None


def motivo_do_arquivo(nome, velhos, novos):
    if posixpath.normpath(nome).lower().startswith(fluxos.ACOES):
        return "muda ação própria, que o script não compara"
    if nome not in novos:
        return APROVA if nome in velhos and decide_a_mescla(nome) else None
    return motivo(nome, velhos[nome] or "" if nome in velhos else None, novos[nome])


def recusados(nomes, ler_depois, ler_antes, ambiente=None):
    barrados = list(fluxos.recusados(nomes, ler_depois, ambiente))
    if not fluxos.abertos(ambiente):
        return barrados
    velhos, novos = ler_antes(), ler_depois()
    tocados = [nome for nome in nomes if fluxos.e_fluxo(nome) and not fluxos.pasta_trocada(nome)]
    motivos = {nome: motivo_do_arquivo(nome, velhos, novos) for nome in tocados}
    for nome, porque in motivos.items():
        if porque:
            sys.stderr.write(f"::notice::{nome!r} espera o sim do dono: {porque}\n")
    mantidos = [nome for nome in barrados if motivos.get(nome, True) or velhos.get(nome) == novos.get(nome)]
    return mantidos + [nome for nome, porque in motivos.items() if porque and nome not in mantidos]
