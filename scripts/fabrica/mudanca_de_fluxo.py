import json
import posixpath
import re
import sys
from collections import Counter

from scripts.fabrica import fluxos
from scripts.freios.sim_no_pedido import decide_a_mescla

PONTA_DA_PR = re.compile(r"head\.(sha|ref)|head_sha|head_branch|refs/pull|pr checkout|inputs\.(head|ramo)")
CHAVE_NO_TEXTO = re.compile(r"(?i)\bsecrets\b|\.token\b")
ILEGIVEL = "não consegui ler o fluxo"
APROVA = "mexe em quem aprova ou mescla"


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
    blocos = {"": dados.get("permissions"), **{nome: job.get("permissions") for nome, job in trabalhos(dados).items()}}
    achadas = set()
    for dono, bloco in blocos.items():
        if isinstance(bloco, dict):
            achadas |= {(dono, nome) for nome, nivel in bloco.items() if nivel not in ("read", "none")}
        elif bloco not in (None, "read-all"):
            achadas.add((dono, str(bloco)))
    return achadas


def segredos(dados):
    return Counter(par for par in folhas(dados) if CHAVE_NO_TEXTO.search(" ".join(par)))


def de_terceiros(dados):
    return {valor for campo, valor in folhas(dados) if campo == "uses" and not valor.startswith("./")}


def pontas(dados):
    return Counter(par for par in folhas(dados) if PONTA_DA_PR.search(par[1]))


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


def roda_codigo_com_chave(antes, depois, texto):
    so_na_principal = set(gatilhos(depois) or ()) <= fluxos.SO_NA_PRINCIPAL
    if fluxos.pede_escrita_no_ramo(texto) or (segredos(depois) and not so_na_principal):
        return True
    return bool((escritas(depois) or segredos(depois)) and pontas(depois) - pontas(antes))


def item_da_lista(antes, depois, novo):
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
