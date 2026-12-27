import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts import pessoal
from scripts.aprender.atualizada import PASTA
from scripts.coletor import guarda
from scripts.freios import saida_utf8

CHAVE = "caderno_dos_posts"
CADERNO, CHECKS, LEITURAS = "posts/caderno.jsonl", "posts/checks.jsonl", "posts/leituras.jsonl"
REGRAS = "retro-perfil/regras.jsonl"
FAMILIAS, COLETA = "posts/familias.json", "bruto/x-medicoes.jsonl"
FAIXAS = {"11-13": (11, 12, 13), "15-16": (15, 16), "18-20": (18, 19, 20), "21-00": (21, 22, 23, 0)}
DIAS_ENTRE = 2
IDADE_DE_24H = (24, 27)
VAIVEM = 4
DECISOES = {"aprovar": "aprovou", "agendar": "aprovou", "agora": "aprovou", "postei": "aprovou", "recusar": "recusou", "comentar": "mudança", "editar": "mudança"}
DEVOLVEU = ("mudança", "recusou")
ESTADOS = ("regra", "confirmada", "pista")
MARCAS = ("1h", "3h", "24h")
PERTO = timedelta(seconds=5)
RECENTES = 8
USO = "python -m scripts.aprender.caderno --regras"


def _linhas(caminho):
    if not caminho.exists():
        return []
    return [json.loads(linha) for linha in caminho.read_text(encoding="utf-8").splitlines() if linha.strip()]


def chave(texto):
    return " ".join(re.sub(r"\W+", " ", str(texto).lower()).split())


def inteiro(versao):
    segunda = versao.get("resposta") or ""
    segunda = segunda.get("texto", "") if isinstance(segunda, dict) else segunda
    return "\n\n".join(parte for parte in (versao["texto"].strip(), segunda.strip()) if parte)


def _notas(post, quando):
    perto = [nota for nota in post["comentarios"] if nota.get("quando") and abs(guarda.momento(nota["quando"]) - quando) <= PERTO]
    versao = perto[-1]["versao"] if perto else post["versoes"][-1]["n"]
    return versao, [{campo: nota.get(campo) for campo in ("alvo", "trecho", "comentario")} for nota in perto]


def _decisao(evento, post):
    numero, notas = _notas(post, guarda.momento(evento["quando"])) if evento["acao"] == "comentar" else (post["versoes"][-1]["n"], [])
    versao = next((v for v in post["versoes"] if v["n"] == numero), None)
    if versao is None:
        return None
    base = {"quando": evento["quando"], "post": post["id"], "decisao": DECISOES[evento["acao"]], "versao": numero}
    return base | {"primeira_parte": versao["texto"], "texto": inteiro(versao), "imagem": bool(versao.get("imagem")), "notas": notas}


def _novas(guardadas, eventos, posts):
    vistas = {(linha["quando"], linha["post"]) for linha in guardadas}
    ultima = {linha["post"]: linha for linha in guardadas}
    for evento in eventos:
        post = posts.get(evento.get("post"))
        if evento["acao"] not in DECISOES or not post or (evento["quando"], evento["post"]) in vistas:
            continue
        nova, antes = _decisao(evento, post), ultima.get(post["id"])
        if nova is None or (antes and not nova["notas"] and all(antes[campo] == nova[campo] for campo in ("decisao", "versao", "texto"))):
            continue
        ultima[post["id"]] = nova
        yield nova


def _do_check(linha, checks):
    textos = {chave(linha["texto"]), chave(linha["primeira_parte"])}
    antes = [c for c in checks if chave(c["texto"]) in textos and guarda.momento(c["quando"]) <= guarda.momento(linha["quando"])]
    return {campo: antes[-1][campo] for campo in ("quando", "nao", "voltou")} if antes else None


def _no_ar(linha, saidas):
    if linha["decisao"] != "aprovou":
        return None
    textos = {chave(linha["texto"]), chave(linha["primeira_parte"])}
    achadas = [s for s in saidas if s.get("rede") == "x" and chave(s["chave"]) in textos and guarda.momento(s["quando"]) >= guarda.momento(linha["quando"])]
    return {"id": achadas[0]["id"], "quando": achadas[0]["quando"]} if achadas else None


def _vistas(no_ar, leituras):
    lidas = {l["marca"]: l.get("visualizacoes") for l in leituras if no_ar and no_ar["id"] and l["post"] == no_ar["id"] and l.get("estado") == "lido"}
    return {marca: lidas.get(marca) for marca in MARCAS}


def _da_coleta(pasta):
    menor, maior = IDADE_DE_24H
    lidas = [m for m in _linhas(pasta / COLETA) if m.get("marca") == "24h" and menor <= (m.get("idade_h") or 0) <= maior]
    return [{"post": m["post"].removeprefix("x:"), "marca": "24h", "estado": "lido", "visualizacoes": m["metricas"].get("visualizacoes")} for m in lidas]


def familias(pasta):
    arquivo = pasta / FAMILIAS
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}


def marcar(pasta, familia, posts):
    with guarda.tranca(pasta / "retro-perfil"):
        guarda.trocar(pasta / FAMILIAS, json.dumps(familias(pasta) | dict.fromkeys(posts, familia), ensure_ascii=False, indent=1) + "\n")


def atualizar(pasta):
    arquivo = pasta / CADERNO
    with guarda.tranca(pasta / "retro-perfil"):
        guardadas = _linhas(arquivo)
        lidos = json.loads((pasta / "posts/revisar/posts.json").read_text(encoding="utf-8"))["posts"]
        linhas = [*guardadas, *_novas(guardadas, _linhas(pasta / "posts/revisar/registro.jsonl"), {post["id"]: post for post in lidos})]
        checks, saidas, leituras = (_linhas(pasta / nome) for nome in (CHECKS, "posts/saiu.jsonl", LEITURAS))
        leituras, marcadas, prontas = [*_da_coleta(pasta), *leituras], familias(pasta), []
        for linha in linhas:
            no_ar = _no_ar(linha, saidas) or linha.get("no_ar")
            vistas = {marca: n if n is not None else linha.get("visualizacoes", {}).get(marca) for marca, n in _vistas(no_ar, leituras).items()}
            prontas.append(linha | {"familia": marcadas.get(linha["post"], linha["post"]), "check": _do_check(linha, checks) or linha.get("check"), "no_ar": no_ar, "visualizacoes": vistas})
        prontas.sort(key=lambda linha: guarda.momento(linha["quando"]))
        if prontas != guardadas:
            guarda.trocar(arquivo, "".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in prontas))
    return prontas


def _recente(linha):
    nota = " / ".join(n["comentario"] for n in linha["notas"] if n["comentario"])
    return f"- {linha['decisao']}: {' '.join(linha['texto'].split())}" + (f"\n  nota dele: {nota}" if nota else "")


def pistas(pasta):
    regras = sorted((r for r in _linhas(pasta / REGRAS) if r["estado"] in ESTADOS), key=lambda r: ESTADOS.index(r["estado"]))
    return "\n".join(["REGRAS VIVAS (pista não é regra: use para escolher, nunca para recusar sozinha)", *(f"- [{r['estado']}] {r['diz']}" for r in regras)])


def vivas(pasta):
    partes = [pistas(pasta), "ÚLTIMAS DECISÕES DELE", *(_recente(linha) for linha in _linhas(pasta / CADERNO)[-RECENTES:])]
    corpo = "\n".join(partes)
    return corpo, hashlib.sha256(corpo.encode()).hexdigest()[:8]


def _configurada():
    pasta = Path(pessoal.dado(CHAVE, "")).expanduser()
    return pasta if pessoal.dado(CHAVE) and pasta.is_dir() else None


def devolvido_em(post):
    pasta = _configurada()
    voltas = [linha["quando"] for linha in _linhas(pasta / CADERNO) if linha["post"] == post and linha["decisao"] in DEVOLVEU] if pasta else []
    return max(voltas, key=guarda.momento, default="")


def conferir_leitura(spec):
    pasta = _configurada()
    if pasta is None:
        return "regras vivas: não conferi, o caderno não está nesta máquina"
    selo = vivas(pasta)[1]
    if selo in spec:
        return f"regras vivas: lidas (selo {selo})"
    return f"regras vivas: a spec não traz o selo de agora; rode `{USO}`, leia, refaça o que mudar e cole o selo na spec"


def guardar_check(texto, nao, voltou, agora=None):
    pasta = _configurada()
    if pasta is None:
        return
    linha = {"quando": (agora or datetime.now().astimezone()).isoformat(timespec="seconds"), "texto": texto, "nao": list(nao), "voltou": voltou}
    guarda.pasta_privada((pasta / CHECKS).parent)
    with open(pasta / CHECKS, "a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
    (pasta / CHECKS).chmod(0o600)


def _celula(valor):
    return "sem leitura" if valor is None else str(valor)


def tabela(linhas):
    saida = ["| Quando | Post | Decisão | Versão | O que o check disse | 1 h | 3 h | 24 h |", "|---|---|---|---|---|---|---|---|"]
    for linha in linhas:
        check = linha["check"]
        disse = "sem registro" if check is None else f"{'voltou' if check['voltou'] else 'passou'}, {len(check['nao'])} “não”"
        vistas = [_celula(linha["visualizacoes"][marca]) if linha["decisao"] == "aprovou" else "" for marca in MARCAS]
        saida.append("| " + " | ".join([f"{datetime.fromisoformat(linha['quando']):%d/%m %H:%M}", linha["post"], linha["decisao"], str(linha["versao"]), disse, *vistas]) + " |")
    return "\n".join(saida)


def _publicadas(linhas, fuso):
    grupos = {}
    for linha in linhas:
        if linha["no_ar"]:
            local = datetime.fromisoformat(linha["no_ar"]["quando"]).astimezone(fuso)
            faixa = next((nome for nome, horas in FAIXAS.items() if local.hour in horas), None)
            dita = linha | {"local": local, "faixa": faixa, "dia": (local - timedelta(hours=1)).date()}
            grupos.setdefault(linha["familia"], {})[linha["no_ar"]["id"]] = dita
    return {nome: sorted(ditas.values(), key=lambda d: d["local"]) for nome, ditas in sorted(grupos.items()) if len(ditas) > 1}


def _par(antes, depois):
    dias, vistas = (depois["dia"] - antes["dia"]).days, [d["visualizacoes"]["24h"] for d in (antes, depois)]
    if antes["faixa"] is None or antes["faixa"] != depois["faixa"]:
        return "não comparo: faixas de hora diferentes"
    if dias < DIAS_ENTRE:
        return f"não comparo: {dias} dia entre elas, o mínimo é {DIAS_ENTRE}"
    if None in vistas:
        return "não comparo ainda: falta a leitura de 24 h"
    imagem = "; uma tem imagem e a outra não" if antes["imagem"] != depois["imagem"] else ""
    longe = max(vistas) >= VAIVEM * max(1, min(vistas))
    diz = "pista" if longe else f"empate: menos de {VAIVEM} vezes é o vaivém normal entre posts dele"
    return f"{diz}: {vistas[0]} contra {vistas[1]} visualizações em 24 h, {dias} dias entre elas{imagem}"


def comparar(linhas, fuso):
    saida = []
    for nome, ditas in _publicadas(linhas, fuso).items():
        saida.append(f"família {nome} (uma família é pista, não regra)")
        saida += [f"  {d['local']:%d/%m %H:%M} {d['post']} v{d['versao']}, 24 h: {_celula(d['visualizacoes']['24h'])}: {' '.join(d['texto'].split())}" for d in ditas]
        saida += [f"  {antes['post']} v{antes['versao']} e {depois['post']} v{depois['versao']}: {_par(antes, depois)}" for antes, depois in pairwise(ditas)]
    return "\n".join(saida) or "nenhuma família tem duas versões publicadas"


def _fuso(pasta):
    arquivo = pasta / "fuso.txt"
    return ZoneInfo(arquivo.read_text(encoding="utf-8").strip()) if arquivo.exists() else None


def main(lista=None):
    saida_utf8.configurar()
    analisador = argparse.ArgumentParser(prog="python -m scripts.aprender.caderno", description="junta num arquivo só cada decisão do dono nos posts, o que o check disse e as visualizações; sem IA e sem rede")
    analisador.add_argument("--pasta", type=Path, default=PASTA)
    analisador.add_argument("--tabela", action="store_true", help="mostra o caderno em tabela")
    analisador.add_argument("--regras", action="store_true", help="mostra as regras vivas e as últimas decisões, com o selo que a spec do post leva")
    analisador.add_argument("--familias", action="store_true", help="compara as formas de dizer a mesma mensagem, na mesma faixa de hora e com 24 h")
    analisador.add_argument("--marcar", nargs="+", metavar=("FAMILIA", "POST"), help="põe posts na família de uma mensagem")
    opcoes = analisador.parse_args(lista)
    if opcoes.marcar:
        marcar(opcoes.pasta, opcoes.marcar[0], opcoes.marcar[1:])
    linhas = atualizar(opcoes.pasta)
    if opcoes.regras:
        corpo, selo = vivas(opcoes.pasta)
        print(f"{corpo}\nSELO: {selo}")
    elif opcoes.familias or opcoes.marcar:
        print(comparar(linhas, _fuso(opcoes.pasta)))
    elif opcoes.tabela:
        print(tabela(linhas))
    else:
        print(f"caderno: {len(linhas)} decisões")
    return 0


if __name__ == "__main__":
    sys.exit(main())
