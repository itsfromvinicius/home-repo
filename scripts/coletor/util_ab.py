import argparse
import hashlib
import json
import random
import sys
import time
from datetime import date
from itertools import product
from pathlib import Path

from scripts.aprender import barrar, modelo
from scripts.coletor import guarda, util

MODELOS = {"opus": "claude-bridge/claude-opus-5-6", "sonnet": "claude-bridge/claude-sonnet-5-6"}
RODADAS = (1, 2)
DESDE, ATE = "2026-12-20", "2026-12-25"
COTAS = {"ia": 60, "whatsapp": 25, "lavish": 20, "x": 15}
SEMENTE = 2612
FOLGA_DE_CONCORDANCIA = 0.05
ACHADOS = 0.9
POUCO_DADO = 10
EXEMPLOS_DE_CADA_LADO = 4


def pasta(persona):
    return persona / "util/ab"


def sortear(itens, cotas, semente=SEMENTE):
    sorte = random.Random(semente)
    escolhidos, sobra = [], []
    for fonte, cota in cotas.items():
        da_fonte = sorted((item for item in itens if item["fonte"] == fonte), key=lambda item: item["id"])
        sorte.shuffle(da_fonte)
        escolhidos += da_fonte[:cota]
        sobra += da_fonte[cota:]
    faltam = sum(cotas.values()) - len(escolhidos)
    escolhidos += sobra[:faltam]
    sorte.shuffle(escolhidos)
    return escolhidos


def congelar(persona):
    arquivo = pasta(persona) / "amostra.jsonl"
    if not arquivo.exists():
        util.carregar_listas(persona)
        fora = {julgado["id"]: "já julgado" for julgado in util.julgados(persona)}
        itens, _ = util.escolher(persona, (DESDE, ATE), fora, util.SESSOES)
        linhas = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in sortear(itens, COTAS))
        guarda.trocar(arquivo, linhas)
    return guarda.ler(arquivo), hashlib.sha256(arquivo.read_bytes()).hexdigest()


def _na_ordem(itens, rodada):
    ordem = list(itens)
    if rodada > 1:
        random.Random(SEMENTE + rodada).shuffle(ordem)
    return ordem


def _caminho(persona, nome, rodada):
    return pasta(persona) / f"resposta-{nome}-{rodada}.json"


def chamar(persona, itens, amostra):
    hoje = date.today().isoformat()
    for rodada, nome in product(RODADAS, MODELOS):
        arquivo = _caminho(persona, nome, rodada)
        if arquivo.exists():
            continue
        ordem = _na_ordem(itens, rodada)
        antes, comeco = modelo.gastos(pasta(persona)).get(hoje, 0), time.monotonic()
        texto = modelo.perguntar(pasta(persona), hoje, util.pedido(ordem), MODELOS[nome])
        guardada = {
            "amostra": amostra,
            "ordem": [item["id"] for item in ordem],
            "texto": texto,
            "tokens": modelo.gastos(pasta(persona))[hoje] - antes,
            "segundos": round(time.monotonic() - comeco),
        }
        guarda.trocar(arquivo, json.dumps(guardada, ensure_ascii=False))


def respostas(persona, amostra):
    lidas = {}
    for rodada, nome in product(RODADAS, MODELOS):
        guardada = json.loads(_caminho(persona, nome, rodada).read_text(encoding="utf-8"))
        if guardada["amostra"] != amostra:
            raise ValueError("resposta guardada é de outra amostra")
        try:
            validos = util.ler_resposta(guardada["texto"], len(guardada["ordem"]))
        except util.Ilegivel:
            validos = {}
        itens = {guardada["ordem"][n - 1]: item for n, item in validos.items()}
        lidas[nome, rodada] = {**guardada, "itens": itens}
    return lidas


def concordancia(um, outro):
    comuns = um.keys() & outro.keys()
    if not comuns:
        return 0.0, 0.0
    total = len(comuns)
    iguais = sum(um[i]["util"] == outro[i]["util"] for i in comuns) / total
    sim_um = sum(um[i]["util"] for i in comuns) / total
    sim_outro = sum(outro[i]["util"] for i in comuns) / total
    acaso = sim_um * sim_outro + (1 - sim_um) * (1 - sim_outro)
    return iguais, 1.0 if acaso == 1 else (iguais - acaso) / (1 - acaso)


def _nos_uteis(um, outro, campo):
    uteis = [i for i in um.keys() & outro.keys() if um[i]["util"] and outro[i]["util"]]
    return sum(um[i][campo] == outro[i][campo] for i in uteis), len(uteis)


def comparar(lidas, total):
    itens = {chave: resposta["itens"] for chave, resposta in lidas.items()}
    pares = {"opus x opus": [(("opus", 1), ("opus", 2))], "sonnet x sonnet": [(("sonnet", 1), ("sonnet", 2))]}
    pares["sonnet x opus"] = [(("sonnet", s), ("opus", o)) for s, o in product(RODADAS, RODADAS)]
    tabela = {}
    for nome, lados in pares.items():
        medidas = [concordancia(itens[um], itens[outro]) for um, outro in lados]
        campos = {
            campo: [sum(parte) for parte in zip(*(_nos_uteis(itens[um], itens[outro], campo) for um, outro in lados))]
            for campo in ("uso", "destino")
        }
        tabela[nome] = {
            "iguais": sum(m[0] for m in medidas) / len(medidas),
            "kappa": sum(m[1] for m in medidas) / len(medidas),
            **campos,
        }
    firmes = {i for i, item in itens["opus", 1].items() if item["util"] and itens["opus", 2].get(i, {}).get("util")}
    achados = [sum(itens["sonnet", r].get(i, {}).get("util", False) for i in firmes) for r in RODADAS]
    validos = {chave: len(lidos) for chave, lidos in itens.items()}
    criterios = {
        "todos válidos no Sonnet": all(validos["sonnet", r] == total for r in RODADAS),
        "concordância até 5 pontos abaixo da do Opus com ele mesmo": tabela["sonnet x opus"]["iguais"]
        >= tabela["opus x opus"]["iguais"] - FOLGA_DE_CONCORDANCIA - 1e-9,
        "acha 90% dos úteis firmes": bool(firmes) and min(achados) >= ACHADOS * len(firmes),
    }
    if len(firmes) < POUCO_DADO:
        resultado = "pouco dado: repetir com mais 120 itens"
    elif all(criterios.values()):
        resultado = "Sonnet passa nas regras do script; falta o voto dele nos exemplos"
    else:
        resultado = "fica o Opus"
    return {
        "validos": validos,
        "tabela": tabela,
        "firmes": len(firmes),
        "achados": achados,
        "criterios": criterios,
        "resultado": resultado,
    }


def imprimir(conta, lidas, amostra, fontes):
    total = sum(fontes.values())
    print(f"amostra: {total} itens ({', '.join(f'{f} {n}' for f, n in sorted(fontes.items()))}), sha256 {amostra}")
    for (nome, rodada), resposta in sorted(lidas.items()):
        print(
            f"{nome} rodada {rodada}: {conta['validos'][nome, rodada]} de {total} válidos, "
            f"{sum(i['util'] for i in resposta['itens'].values())} úteis, {resposta['tokens']} tokens, {resposta['segundos']} s"
        )
    print("\n| par | útil ou não igual | kappa | uso igual nos úteis | destino igual nos úteis |\n|---|---|---|---|---|")
    for par, m in conta["tabela"].items():
        uso, destino = (f"{m[campo][0]} de {m[campo][1]}" for campo in ("uso", "destino"))
        print(f"| {par} | {m['iguais']:.1%} | {m['kappa']:.2f} | {uso} | {destino} |")
    um, outro = conta["achados"]
    print(f"\núteis firmes do Opus: {conta['firmes']}; o Sonnet achou {um} na rodada 1 e {outro} na rodada 2")
    for criterio, passou in conta["criterios"].items():
        print(f"{criterio}: {'sim' if passou else 'não'}")
    print(f"resultado: {conta['resultado']}")


def exemplos(persona, itens, lidas):
    sorte = random.Random(SEMENTE)
    opus, sonnet = lidas["opus", 1]["itens"], lidas["sonnet", 1]["itens"]
    comuns = sorted(opus.keys() & sonnet.keys())
    escolhidos = []
    for util_do_opus in (True, False):
        lado = [i for i in comuns if opus[i]["util"] is util_do_opus and sonnet[i]["util"] is not util_do_opus]
        escolhidos += sorte.sample(lado, min(EXEMPLOS_DE_CADA_LADO, len(lado)))
    sorte.shuffle(escolhidos)
    textos = {item["id"]: item["texto"] for item in itens}
    pagina, gabarito = ["# A ou B? Marque A, B ou tanto faz", ""], {}
    for numero, chave in enumerate(escolhidos, 1):
        lados = [("opus", opus[chave]), ("sonnet", sonnet[chave])]
        sorte.shuffle(lados)
        gabarito[numero] = {letra: nome for letra, (nome, _) in zip("AB", lados)}
        pagina += [f"## {numero}", "", *(f"> {linha}" for linha in textos[chave].splitlines()), ""]
        for letra, (_, dito) in zip("AB", lados):
            veredito = f"útil, {dito['uso']}, {dito['destino']}" if dito["util"] else "não útil"
            pagina.append(f"- **{letra}**: {veredito}. {dito['assunto']}. {dito['por_que']}")
        pagina += ["", "Sua marca: ", ""]
    guarda.trocar(pasta(persona) / "exemplos.md", "\n".join(pagina))
    guarda.trocar(pasta(persona) / "gabarito.json", json.dumps(gabarito, indent=1))
    return len(escolhidos)


def rodar(persona, so_comparar=False):
    with guarda.tranca(persona / "util"):
        itens, amostra = congelar(persona)
        if not so_comparar:
            chamar(persona, itens, amostra)
        lidas = respostas(persona, amostra)
        fontes = {fonte: sum(item["fonte"] == fonte for item in itens) for fonte in COTAS}
        imprimir(comparar(lidas, len(itens)), lidas, amostra, fontes)
        print(f"exemplos para ele: {exemplos(persona, itens, lidas)}, em {pasta(persona) / 'exemplos.md'}")


def main(argumentos=None):
    parser = argparse.ArgumentParser(prog="python -m scripts.coletor.util_ab")
    parser.add_argument("--persona", type=Path, default=util.PERSONA)
    parser.add_argument("--so-comparar", action="store_true", help="refaz a tabela sem chamar modelo")
    pedidos = parser.parse_args(argumentos)
    try:
        rodar(pedidos.persona, pedidos.so_comparar)
    except (modelo.Falha, barrar.SemListas, ValueError, OSError) as erro:
        print(f"parou: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
