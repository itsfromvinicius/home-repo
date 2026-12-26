import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from scripts.coletor import guarda

PERSONA = Path.home() / "video-dados/persona"
FONTES = {"ia": "ia", "lavish": "ia", "x": "meus", "whatsapp": "whatsapp"}
SEM_LINK = ("ia", "whatsapp")
VALE = timedelta(days=14)
FRENTES = ("x", "youtube")
RESULTADOS = ("errado", "usei", "nao_serve")


def montar(anteriores, item, julgado, agora):
    dia = f"col-{agora:%Y%m%d}-"
    numero = 1 + sum(j.get("entrega", {}).get("id", "").startswith(dia) for j in anteriores)
    fonte = FONTES[item["fonte"]]
    return {
        "id": f"{dia}{numero:03}",
        **{campo: julgado[campo] for campo in ("destino", "uso", "assunto", "por_que")},
        "fonte": fonte,
        "link": "" if fonte in SEM_LINK else item["link"],
        "data_da_fonte": item["data"],
        "vale_ate": (agora + VALE).isoformat(),
    }


def _dia(entrega):
    numeros = entrega["id"].split("-")[1]
    return f"{numeros[:4]}-{numeros[4:6]}-{numeros[6:]}"


def publicar(persona, julgados):
    dias = defaultdict(list)
    for julgado in julgados:
        if "entrega" in julgado:
            dias[_dia(julgado["entrega"])].append(julgado["entrega"])
    for dia, linhas in dias.items():
        texto = "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas)
        guarda.trocar(persona / "entregas" / f"{dia}.jsonl", texto)


def _linhas(caminho):
    if not caminho.exists():
        return []
    return [linha for linha in caminho.read_text(encoding="utf-8", errors="replace").split("\n") if linha.strip()]


def _objeto(linha):
    try:
        lido = json.loads(linha)
    except ValueError:
        return {}
    return lido if isinstance(lido, dict) else {}


def _entregues(persona, desde):
    achadas = {}
    for arquivo in sorted((persona / "entregas").glob("????-??-??.jsonl")):
        if desde is None or arquivo.stem >= desde.isoformat():
            achadas.update({lida["id"]: lida for linha in _linhas(arquivo) if "id" in (lida := _objeto(linha))})
    return achadas


def _estragada(retorno):
    sem_nota = retorno.get("resultado") == "errado" and not retorno.get("nota")
    return not isinstance(retorno.get("id"), str) or retorno.get("resultado") not in RESULTADOS or sem_nota


def _retornos(persona, conhecidos):
    ultimos, pulados = {}, Counter()
    for frente in FRENTES:
        for linha in _linhas(persona / "entregas" / f"retorno-{frente}.jsonl"):
            retorno = _objeto(linha)
            if _estragada(retorno):
                pulados["linha estragada"] += 1
            elif retorno["id"] not in conhecidos:
                pulados["id desconhecido"] += 1
            else:
                ultimos[retorno["id"], frente] = retorno
    por_id = defaultdict(list)
    for (numero, _), retorno in ultimos.items():
        por_id[numero].append(retorno)
    return por_id, pulados


def semana(persona, agora, desde=None):
    todas = _entregues(persona, None)
    retornos, pulados = _retornos(persona, todas)
    contas, errados = defaultdict(Counter), []
    for numero, entrega in _entregues(persona, desde).items():
        conta = contas[entrega["fonte"]]
        conta["entregues"] += 1
        dos = retornos.get(numero, [])
        errados += [(numero, retorno["nota"]) for retorno in dos if retorno["resultado"] == "errado"]
        if dos:
            conta[min((r["resultado"] for r in dos), key=RESULTADOS.index)] += 1
        elif agora > guarda.momento(entrega["vale_ate"]):
            conta["sem resposta"] += 1
    return contas, errados, pulados


def main(argumentos=None):
    parser = argparse.ArgumentParser(prog="python -m scripts.coletor.entregas")
    parser.add_argument("comando", choices=("semana",))
    parser.add_argument("--desde", type=date.fromisoformat)
    parser.add_argument("--persona", type=Path, default=PERSONA)
    pedidos = parser.parse_args(argumentos)
    contas, errados, pulados = semana(pedidos.persona, datetime.now(UTC), pedidos.desde)
    for fonte, conta in sorted(contas.items()):
        print(
            f"{fonte}: entregues {conta['entregues']}, usei {conta['usei']}, não serve {conta['nao_serve']}, "
            f"errado {conta['errado']}, sem resposta {conta['sem resposta']}"
        )
    for numero, nota in errados:
        print(f"errado: {numero}: {nota}")
    for motivo, quantos in sorted(pulados.items()):
        print(f"pulado, {motivo}: {quantos}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
