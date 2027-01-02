import json
import math
from pathlib import Path

from scripts.mutar import aqui, diff

MAXIMO = 4
LINHAS_POR_MAQUINA = 4


def quantas_maquinas(codigo):
    linhas = sum(len(n) for arquivo, n in codigo.items() if Path(arquivo).suffix in diff.PYTHON)
    return min(MAXIMO, max(1, math.ceil(linhas / LINHAS_POR_MAQUINA)))


def _sem_repetir(partes, chave):
    return list(dict.fromkeys(texto for parte in partes for texto in parte[chave]))


def _juntar_arquivo(versoes):
    medida = next((v for v in versoes if v["no_arquivo"] is not None), versoes[0])
    item = medida | {"nas_linhas": sum(v["nas_linhas"] for v in versoes)}
    fora = {teste: motivo for v in versoes for teste, motivo in v.get("fora", {}).items()}
    if fora:
        item |= {"fora": fora, "testes": [t for t in item["testes"] if t not in fora]}
    repeticoes = [v["repeticao"] for v in versoes if "repeticao" in v]
    if repeticoes:
        item["repeticao"] = {
            "sobreviventes": sum(r["sobreviventes"] for r in repeticoes),
            "testes": _sem_repetir(repeticoes, "testes"),
        }
    return item


def ler(pasta, maquinas):
    partes, faltam = [], []
    for numero in range(maquinas):
        try:
            partes.append(json.loads(Path(pasta, f"mutar-parte-{numero}.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            faltam.append(f"a máquina {numero + 1} de {maquinas} não devolveu o relatório")
    return partes, faltam


def juntar(raiz, base, pasta, maquinas):
    partes, faltam = ler(pasta, maquinas)
    if not partes:
        dados, _ = aqui.planejar(raiz, base)
        dados["problemas"] += faltam
        return dados
    dados = partes[0] | {
        "arquivos": [_juntar_arquivo(versoes) for versoes in zip(*(p["arquivos"] for p in partes))],
        "mutantes": [mutante for parte in partes for mutante in parte["mutantes"]],
        "problemas": _sem_repetir(partes, "problemas") + faltam,
        "avisos": _sem_repetir(partes, "avisos"),
        "segundos": max(p.get("segundos", 0) for p in partes),
    }
    codigo = {item["arquivo"]: {n for a, b in item["linhas"] for n in range(a, b + 1)} for item in dados["arquivos"]}
    aqui.aceitar_equivalentes(raiz, dados, codigo)
    return dados
