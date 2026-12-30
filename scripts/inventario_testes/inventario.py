import ast
import json
import time
from pathlib import Path

from scripts.inventario_testes import repetidos, sinais

TEMPOS = "scripts/freios/tempos.json"
SEM_DADO = "sem dado"
OUTRAS_LINGUAGENS = (".test.js", ".test.cjs", ".test.mjs", ".test.ts", ".test.mts")


def nome_do_modulo(arquivo):
    return arquivo.removesuffix(".py").replace("/", ".")


def _arquivos(raiz, alvo):
    caminho = (raiz / alvo).resolve()
    if not caminho.is_relative_to(raiz):
        raise FileNotFoundError(f"alvo fora do repo: {alvo}")
    if not caminho.exists():
        raise FileNotFoundError(f"alvo não existe: {alvo}")
    achados = [caminho] if caminho.is_file() else caminho.rglob("*")
    return [a for a in achados if a.is_file() and "node_modules" not in a.parts]


def _medidas(raiz):
    try:
        return json.loads((raiz / TEMPOS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ler(raiz, caminhos):
    arvores, omissoes = {}, []
    for caminho in caminhos:
        arquivo = caminho.relative_to(raiz).as_posix()
        try:
            arvores[arquivo] = ast.parse(caminho.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError) as erro:
            omissoes.append(f"{arquivo}: não foi lido ({type(erro).__name__})")
    return arvores, omissoes


def _candidatas(arvores):
    apelidos = set().union(*(sinais.apelidos_de_pulo(arvore) for arvore in arvores.values()))
    achados = repetidos.repetidos(arvores)
    for arquivo, arvore in arvores.items():
        linhas = sinais.assercoes(arvore) + sinais.pulos(arvore, apelidos)
        achados += [(arquivo, *linha) for linha in linhas]
    return sorted(achados)


def _omissoes_de_custo(arvores, medidas):
    modulos = medidas.get("modulos", {})
    nomes = {nome_do_modulo(arquivo) for arquivo in arvores}
    sem_tempo = len(nomes - set(modulos))
    omissoes = [f"{sem_tempo} de {len(nomes)} módulos sem tempo em {TEMPOS}: «{SEM_DADO}», não zero"]
    falharam = nomes & set(medidas.get("falharam_na_medicao", []))
    return omissoes + [f"{nome}: falhou quando o tempo foi medido" for nome in sorted(falharam)]


def inventariar(raiz, alvos):
    inicio = time.perf_counter()
    raiz = Path(raiz).resolve()
    todos = sorted({a for alvo in alvos for a in _arquivos(raiz, alvo)})
    testes = [a for a in todos if a.name.startswith("test") and a.suffix == ".py"]
    arvores, omissoes = _ler(raiz, testes)
    medidas = _medidas(raiz)
    modulos = medidas.get("modulos", {})
    candidatas = [
        dict(
            arquivo=arquivo,
            linha=linha,
            sinal=sinal,
            teste=teste,
            motivo=motivo,
            custo_do_modulo_s=modulos.get(nome_do_modulo(arquivo), SEM_DADO),
        )
        for arquivo, linha, sinal, teste, motivo in _candidatas(arvores)
    ]
    outras = sum(a.name.endswith(OUTRAS_LINGUAGENS) for a in todos)
    omissoes += _omissoes_de_custo(arvores, medidas)
    omissoes += [
        f"{outras} arquivos de teste em JS/TS não são lidos",
        "asserções em auxiliares fora de test*.py não são lidas",
        "resultado de chamada usado com await, índice ou atributo não é comparado",
        "linhas iguais numa tabela de subTest e testes fora de classe não contam como corpo repetido",
    ]
    return dict(
        alvos=list(alvos),
        arquivos_lidos=len(arvores),
        candidatas=candidatas,
        omissoes=omissoes,
        leitura_s=round(time.perf_counter() - inicio, 3),
    )
