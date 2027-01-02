import json
from pathlib import Path

from scripts.mutar import diff

CAMPOS = ("arquivo", "codigo", "mutacao", "motivo")
TESTADOS = ("morto", "vivo", "aceito")
TESTES_NA_TELA = 6


class _Entrada(dict):
    def __init__(self, campos, lista):
        super().__init__(campos)
        self.lista = lista


def lugar_do_equivalente(pasta, arquivo):
    return Path(pasta, arquivo.replace("/", "__") + ".json")


def _ler_lista(caminho):
    try:
        entradas = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else []
    except ValueError as erro:
        return [], [f"{caminho} não é JSON: {erro}"]
    if not isinstance(entradas, list):
        return [], [f"{caminho} tem de ser uma lista"]
    return entradas, []


def _faltam(entrada):
    campos = entrada if isinstance(entrada, dict) else {}
    faltam = [c for c in CAMPOS if not (isinstance(campos.get(c), str) and campos[c].strip())]
    return [] if faltam == ["mutacao"] and campos.get("mutacao") == "" else faltam


def _recusa(entrada, origem, pasta, vistas):
    faltam = _faltam(entrada)
    if faltam:
        return f"vazio ou ausente: {', '.join(faltam)}"
    lugar = lugar_do_equivalente(pasta, entrada["arquivo"])
    if origem.is_relative_to(pasta) and origem != lugar:
        return f"o lugar dela é {lugar.name}"
    if _chave(entrada) in vistas:
        return "repetida"
    return None


def ler_equivalentes(caminho):
    antigo = Path(caminho)
    pasta = antigo.with_suffix("")
    boas, ruins, vistas = [], [], set()
    for origem in [antigo, *sorted(pasta.glob("*.json"))]:
        entradas, ilegivel = _ler_lista(origem)
        ruins += ilegivel
        for posicao, entrada in enumerate(entradas, 1):
            recusa = _recusa(entrada, origem, pasta, vistas)
            if recusa:
                ruins.append(f"{origem.name}, entrada {posicao}: {recusa}")
            else:
                boas.append(_Entrada(entrada, origem.relative_to(antigo.parent).as_posix()))
                vistas.add(_chave(entrada))
    return boas, ruins


def _chave(item):
    return item["arquivo"], item["codigo"].strip(), item["mutacao"].strip()


def aceitar(mutantes, equivalentes, fontes, mudadas):
    motivos = {_chave(e): e["motivo"] for e in equivalentes}
    vistas = set()
    for mutante in mutantes:
        chave = _chave(mutante)
        vistas.add(chave)
        if mutante["estado"] == "vivo" and chave in motivos:
            mutante.update(estado="aceito", motivo=motivos[chave])
    avisos = []
    for entrada in equivalentes:
        arquivo, codigo, _ = _chave(entrada)
        lista = getattr(entrada, "lista", "equivalentes.json")
        linhas = [n for n, linha in enumerate(fontes.get(arquivo, []), 1) if linha.strip() == codigo]
        conferida = bool(set(linhas) & mudadas.get(arquivo, set())) and _chave(entrada) not in vistas
        if arquivo in fontes and (not linhas or conferida):
            avisos.append(f"{lista}: não casa com mais nada: {arquivo}: {codigo}")
    return avisos


def contar(dados, estado):
    return sum(m["estado"] == estado for m in dados["mutantes"])


def _parte(arquivo):
    return "Python" if Path(arquivo).suffix in diff.PYTHON else "JS/TS"


def partes_sem_teste(dados):
    todas = {_parte(m["arquivo"]) for m in dados["mutantes"]}
    testadas = {_parte(m["arquivo"]) for m in dados["mutantes"] if m["estado"] in TESTADOS}
    return sorted(todas - testadas, reverse=True)


def reprovacoes(dados):
    motivos = list(dados["problemas"])
    testados = sum(contar(dados, estado) for estado in TESTADOS)
    if dados["mutantes"] and not testados:
        motivos.append("zero mutantes testados")
    else:
        motivos += [f"zero mutantes testados em {parte}" for parte in partes_sem_teste(dados)]
    if contar(dados, "nao_rodado"):
        motivos.append(f"{contar(dados, 'nao_rodado')} mutantes das linhas mudadas não rodaram")
    if contar(dados, "vivo"):
        motivos.append(f"{contar(dados, 'vivo')} sobreviventes sem motivo")
    return motivos


def _nomes(testes):
    mais = len(testes) - TESTES_NA_TELA
    return ", ".join(testes[:TESTES_NA_TELA]) + (f" e mais {mais}" if mais > 0 else "")


def _da_repeticao(item):
    feita = item.get("repeticao")
    if not feita:
        return []
    testes = feita["testes"]
    return [
        f"  repetição dos {feita['sobreviventes']} sobreviventes com os testes de quem importa o arquivo "
        f"({len(testes)} a mais): {_nomes(testes)}"
    ]


def _do_arquivo(item):
    linhas = ",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in item["linhas"])
    nomes = _nomes(item["testes"])
    total = (
        "" if item.get("no_arquivo") is None else f"; {item['nas_linhas']} de {item['no_arquivo']} mutantes do arquivo"
    )
    return f"{item['arquivo']}, linhas {linhas}{total}; testes ({len(item['testes'])}): {nomes or 'nenhum'}"


def _de_fora(item):
    motivos = {}
    for teste, motivo in sorted(item.get("fora", {}).items()):
        motivos.setdefault(motivo, []).append(teste)
    return [f"  de fora ({motivo}): {', '.join(testes)}" for motivo, testes in motivos.items()]


def _nota_da_parte(nome, itens, mutantes):
    arquivos = {item["arquivo"] for item in itens}
    da_parte = [m for m in mutantes if m["arquivo"] in arquivos]
    testados = sum(m["estado"] in TESTADOS for m in da_parte)
    mortos = sum(m["estado"] == "morto" for m in da_parte)
    faltam = ", ".join(item["arquivo"] for item in itens if not item.get("medido"))
    if testados:
        nota = f"{mortos} de {testados} mortos ({mortos * 100 // testados}%)"
        return f"Nota {nome}: {nota}" + (f", não medida em {faltam}" if faltam else "")
    return f"Nota {nome}: " + (f"não medida em {faltam}" if faltam else "nenhum mutante testado")


def _notas_das_partes(dados):
    partes = {}
    for item in dados["arquivos"]:
        partes.setdefault(_parte(item["arquivo"]), []).append(item)
    if len(partes) < 2:
        return []
    return [_nota_da_parte(nome, itens, dados["mutantes"]) for nome, itens in sorted(partes.items(), reverse=True)]


def _nota(dados):
    testados = sum(contar(dados, estado) for estado in TESTADOS)
    if not testados:
        return []
    mortos = contar(dados, "morto")
    cortado = any(p.startswith("PARCIAL:") for p in dados["problemas"])
    faltou = any(item.get("medido") is False for item in dados["arquivos"])
    titulo = "Nota parcial" if cortado or faltou else "Nota"
    partes = [f"{titulo}: {mortos} de {testados} mortos ({mortos * 100 // testados}%)"]
    por_tempo = sum(m.get("por_tempo", False) for m in dados["mutantes"])
    partes += [
        f"{por_tempo} mortos por tempo",
        f"{contar(dados, 'aceito')} aceitos com motivo",
        f"{contar(dados, 'invalido')} inválidos",
    ]
    return [", ".join(partes) + f", {dados['segundos']:.0f} s"]


def _do_mutante(mutante, titulo):
    linhas = [f"{titulo}: {mutante['arquivo']}:{mutante['linha']} [{mutante['operador']}]"]
    linhas += [f"  - {mutante['codigo']}", f"  + {mutante['mutacao']}"]
    if mutante.get("motivo"):
        linhas.append(f"  motivo: {mutante['motivo']}")
    return linhas


def texto(dados):
    linhas = [f"Mutação só nas linhas mudadas contra {dados['base'][:10]}"]
    for item in dados["arquivos"]:
        linhas += [_do_arquivo(item), *_de_fora(item), *_da_repeticao(item)]
    linhas += _nota(dados) + _notas_das_partes(dados)
    for mutante in dados["mutantes"]:
        if mutante["estado"] == "vivo":
            linhas += _do_mutante(mutante, "Sobreviveu")
        elif mutante["estado"] == "aceito":
            linhas += _do_mutante(mutante, "Aceito")
    linhas += [f"AVISO: {aviso}" for aviso in dados["avisos"]]
    if dados["nao_conferidos"]:
        linhas.append(f"NÃO conferi (linguagem sem ferramenta): {', '.join(dados['nao_conferidos'])}")
    motivos = reprovacoes(dados)
    linhas += [f"REPROVADO: {motivo}" for motivo in motivos]
    if not motivos and not dados["mutantes"]:
        linhas.append("Sem linha de código mutável na mudança: nada foi mutado e não há nota.")
    elif not motivos:
        linhas.append("APROVADO")
    return "\n".join(linhas)


def codigo_de_saida(dados):
    return 1 if reprovacoes(dados) else 0
