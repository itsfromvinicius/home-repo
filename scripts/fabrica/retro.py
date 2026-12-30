import json
import re
from collections import Counter

from scripts.fabrica import encaminhar, medicao
from scripts.freios.instalar import Falha

URGENCIA = (encaminhar.DONO, encaminhar.CHIEF, encaminhar.RECUPERAR, encaminhar.ESPERAR)
ACOES = {
    encaminhar.DONO: "o dono decide",
    encaminhar.CHIEF: "o chief trata",
    encaminhar.RECUPERAR: "recuperar (revisar, corrigir ou reexecutar)",
    encaminhar.ESPERAR: "esperar a condição; nada a fazer agora",
}
QUEM = (encaminhar.DONO, encaminhar.CHIEF)
RESPONSAVEIS = (*QUEM, "worker")


def codigo(prefixos):
    padrao = re.compile(rf"(?:{prefixos})-[0-9]{{1,12}}")

    def ler(valor):
        if not (isinstance(valor, str) and padrao.fullmatch(valor)):
            raise ValueError
        return valor

    return ler


def um_de(opcoes):
    def ler(valor):
        if valor not in opcoes:
            raise ValueError
        return valor

    return ler


def hora(valor):
    if not isinstance(valor, str):
        raise ValueError
    return medicao.instante(valor)


def ou_nulo(ler):
    return lambda valor: None if valor is None else ler(valor)


def sim_ou_nao(valor):
    if type(valor) is not bool:
        raise ValueError
    return valor


ENTREGA = codigo("pr|issue")
CAMPOS = {
    "alertas": {
        "episodio": codigo("ep"),
        "entrega": ENTREGA,
        "motivo": um_de(tuple(um.value for um in encaminhar.Motivo)),
        "saida": um_de(URGENCIA),
        "responsavel": ou_nulo(um_de(RESPONSAVEIS)),
        "inicio": hora,
        "fim": ou_nulo(hora),
    },
    "entregas": {"entrega": ENTREGA, "mesclada": ou_nulo(hora), "criterio_provado": ou_nulo(hora)},
    "intervencoes": {"intervencao": codigo("int"), "quem": um_de(QUEM), "hora": hora},
    "rotinas": {"execucao": codigo("ex"), "rotina": codigo("rot"), "hora": hora, "sucesso": sim_ou_nao},
}
IDENTIDADES = {"entregas": "entrega", "intervencoes": "intervencao", "rotinas": "execucao"}


def ler_item(secao, posicao, item):
    campos = CAMPOS[secao]
    onde = f"{secao}, item {posicao}"
    if not isinstance(item, dict) or set(item) != set(campos):
        raise Falha(f"{onde}: os campos têm de ser exatamente {', '.join(campos)}")
    lido = {}
    for nome, ler in campos.items():
        try:
            lido[nome] = ler(item[nome])
        except (ValueError, OverflowError):
            raise Falha(f"{onde}: valor inválido em {nome}") from None
    if lido.get("fim") and lido["fim"] < lido["inicio"]:
        raise Falha(f"{onde}: fim antes do inicio")
    return lido


def sem_repetidos(secao, itens):
    identidade = IDENTIDADES.get(secao)
    if not identidade:
        return [item for n, item in enumerate(itens) if item not in itens[:n]]
    vistos = {}
    for item in itens:
        if vistos.setdefault(item[identidade], item) != item:
            raise Falha(f"{secao}: o mesmo {identidade} aparece com dados diferentes")
    return list(vistos.values())


def validar(dados):
    if not isinstance(dados, dict) or set(dados) - set(CAMPOS):
        raise Falha(f"a entrada só aceita as seções {', '.join(CAMPOS)}")
    lidos = {}
    for secao, itens in dados.items():
        if not isinstance(itens, list):
            raise Falha(f"{secao}: tem de ser uma lista")
        lidos[secao] = sem_repetidos(secao, [ler_item(secao, n, um) for n, um in enumerate(itens, 1)])
    return lidos


def carregar(caminho):
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            return json.load(arquivo)
    except OSError:
        raise Falha("não consegui abrir a entrada") from None
    except (ValueError, RecursionError):
        raise Falha("a entrada não é um JSON válido em UTF-8") from None


def minutos(intervalos):
    total, coberto = 0.0, None
    for inicio, fim in sorted(intervalos):
        comeco = max(inicio, coberto) if coberto else inicio
        if fim > comeco:
            total += medicao.segundos(comeco.isoformat(), fim.isoformat())
            coberto = fim
    return total / 60


def no_recorte(alertas, desde, ate):
    return [um for um in alertas if um["inicio"] < ate and (um["fim"] is None or um["fim"] > desde)]


def recortados(alertas, desde, ate):
    return [(max(um["inicio"], desde), min(um["fim"] or ate, ate)) for um in alertas]


def episodio(nome, historico, desde, ate):
    alertas = no_recorte(historico, desde, ate)
    abertos = [um for um in alertas if um["fim"] is None or um["fim"] > ate]
    parado = minutos(recortados(alertas, desde, ate))
    com_dono = minutos(recortados([um for um in alertas if um["responsavel"]], desde, ate))
    urgente = min(abertos or alertas, key=lambda um: (URGENCIA.index(um["saida"]), um["motivo"]))
    return {
        "episodio": nome,
        "entregas": sorted({um["entrega"] for um in alertas}),
        "motivos": sorted({um["motivo"] for um in alertas}),
        "alertas": len(alertas),
        "aberto": bool(abertos),
        "saida": urgente["saida"],
        "responsaveis": sorted({um["responsavel"] for um in abertos if um["responsavel"]}),
        "parado_min": parado,
        "desde_o_comeco_min": minutos([(um["inicio"], min(um["fim"] or ate, ate)) for um in historico]),
        "sem_responsavel_min": max(0.0, round(parado - com_dono, 6)),
    }


def por_episodio(alertas, desde, ate):
    grupos = {}
    for um in alertas:
        grupos.setdefault(um["episodio"], []).append(um)
    lidos = [episodio(nome, itens, desde, ate) for nome, itens in grupos.items() if no_recorte(itens, desde, ate)]
    return sorted(lidos, key=lambda um: (-um["parado_min"], -um["desde_o_comeco_min"], um["episodio"]))


def por_entrega(alertas, desde, ate):
    grupos = {}
    for um in alertas:
        grupos.setdefault(um["entrega"], []).append(um)
    parados = {nome: minutos(recortados(itens, desde, ate)) for nome, itens in grupos.items()}
    return sorted(parados.items(), key=lambda item: (-item[1], item[0]))


def aceite(entregas, desde, ate):
    def dentro(marca):
        return marca is not None and desde <= marca < ate

    mescladas = [um for um in entregas if dentro(um["mesclada"])]
    return {
        "mescladas": len(mescladas),
        "aceitas": sum(dentro(um["criterio_provado"]) for um in entregas),
        "nao_verificadas": sum(um["criterio_provado"] is None or um["criterio_provado"] >= ate for um in mescladas),
    }


def intervencoes(itens, desde, ate):
    contadas = Counter(um["quem"] for um in itens if desde <= um["hora"] < ate)
    return {quem: contadas[quem] for quem in QUEM}


def rotinas(itens, desde, ate):
    certas = Counter(um["rotina"] for um in itens if um["sucesso"] and desde <= um["hora"] < ate)
    return {
        "com_sucesso": sum(certas.values()),
        "repetidas": sorted(((nome, n) for nome, n in certas.items() if n > 1), key=lambda item: (-item[1], item[0])),
    }


def consolidar(dados, desde, ate):
    if ate <= desde:
        raise Falha("o fim do período precisa vir depois do começo")
    lidos = validar(dados)
    historico = lidos.get("alertas")
    alertas = None if historico is None else no_recorte(historico, desde, ate)

    def se_veio(secao, contar):
        return contar(lidos[secao], desde, ate) if secao in lidos else None

    return {
        "desde": desde.strftime(medicao.FORMATO),
        "ate": ate.strftime(medicao.FORMATO),
        "episodios": None if historico is None else por_episodio(historico, desde, ate),
        "parado_por_entrega": None if alertas is None else por_entrega(alertas, desde, ate),
        "entregas": se_veio("entregas", aceite),
        "intervencoes": se_veio("intervencoes", intervencoes),
        "rotinas": se_veio("rotinas", rotinas),
    }


def linha_da_excecao(um):
    responsavel = ", ".join(um["responsaveis"]) or "ninguém"
    total = ""
    if um["desde_o_comeco_min"] > um["parado_min"]:
        total = f" ({medicao.numero(um['desde_o_comeco_min'])} min desde o começo)"
    sem = ""
    if um["sem_responsavel_min"]:
        sem = f", {medicao.numero(um['sem_responsavel_min'])} min sem responsável"
    return (
        f"  {um['episodio']} ({', '.join(um['entregas'])}): parado {medicao.numero(um['parado_min'])} min{total}{sem}. "
        f"Responsável: {responsavel}. Motivo: {', '.join(um['motivos'])}. "
        f"Alertas: {um['alertas']}. Próxima ação: {ACOES[um['saida']]}"
    )


def linhas_das_excecoes(episodios):
    if episodios is None:
        return ["Exceções em que agir: sem dado", "Espera sem responsável: sem dado"]
    abertos = [um for um in episodios if um["aberto"]]
    orfaos = sum(um["sem_responsavel_min"] > 0 for um in episodios)
    sem = sum(um["sem_responsavel_min"] for um in episodios)
    return [
        f"Exceções em que agir: {len(abertos)} (mais {len(episodios) - len(abertos)} já encerradas no recorte)",
        *[linha_da_excecao(um) for um in abertos],
        f"Espera sem responsável: {medicao.numero(sem)} min somados; episódios afetados: {orfaos}",
    ]


def linhas_das_entregas(medida):
    parados = medida["parado_por_entrega"]
    linhas = ["Tempo parado por entrega:" if parados else "Tempo parado por entrega: sem dado"]
    if parados == []:
        linhas = ["Tempo parado por entrega: nenhum alerta no recorte"]
    linhas += [f"  {nome}: {medicao.numero(total)} min" for nome, total in parados or []]
    contadas = medida["entregas"] or {}
    linhas.append(
        f"Entregas mescladas: {medicao.numero(contadas.get('mescladas'))}; "
        f"aceitas pelo critério original: {medicao.numero(contadas.get('aceitas'))}; "
        f"mescladas ainda não verificadas: {medicao.numero(contadas.get('nao_verificadas'))}"
    )
    return linhas


def linhas_das_rotinas(medida):
    feitas = medida["intervencoes"] or {}
    linhas = [
        f"Intervenções do dono: {medicao.numero(feitas.get(encaminhar.DONO))}; "
        f"do chief: {medicao.numero(feitas.get(encaminhar.CHIEF))}"
    ]
    rodadas = medida["rotinas"]
    if rodadas is None:
        return [*linhas, "Rotinas com sucesso: sem dado"]
    linhas.append(f"Rotinas com sucesso: {rodadas['com_sucesso']} execuções")
    return linhas + [f"  {nome} repetiu: {total} vezes" for nome, total in rodadas["repetidas"]]


def texto(medida):
    return "\n".join(
        [
            f"Retro de {medida['desde']} até antes de {medida['ate']}",
            *linhas_das_excecoes(medida["episodios"]),
            *linhas_das_entregas(medida),
            *linhas_das_rotinas(medida),
        ]
    )
