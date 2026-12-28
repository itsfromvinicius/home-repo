import json
import re
import sys
from difflib import SequenceMatcher
from itertools import combinations

from scripts.aprender import caderno

QUASE_IGUAL = 0.9
OPCOES = 3
CAMPOS_DO_TRIO = ("versoes", "blocos", "pt", "sentido", "imagens")


class OpcoesTortas(ValueError):
    pass


def _linhas(versao):
    return [linha for linha in caderno.inteiro(versao).split("\n") if linha.strip()]


def _ponto(linhas, trecho):
    fim = str(trecho or "").strip().split("\n")[-1]
    achadas = [i for i, linha in enumerate(linhas) if fim and fim in linha]
    if not achadas:
        return None
    i = achadas[0]
    return "primeira" if i == 0 else "ultima" if i == len(linhas) - 1 else i


def _indice(linhas, ponto):
    return {"primeira": 0, "ultima": len(linhas) - 1}.get(ponto, ponto)


def _fora(motivo):
    sys.stderr.write(f"papel escritor: {motivo}; vale o pedido normal, porque o resto do texto também precisa mudar\n")


def repetidas(pasta, post):
    arquivo = pasta / "posts/revisar/posts.json"
    lidos = json.loads(arquivo.read_text(encoding="utf-8"))["posts"] if arquivo.is_file() else []
    achado = next((p for p in lidos if p["id"] == post), None)
    if not achado:
        return None
    versoes = {v["n"]: _linhas(v) for v in achado["versoes"]}
    ultima = achado["versoes"][-1]
    notas, soltas = {}, []
    for nota in achado["comentarios"]:
        linhas = versoes.get(nota.get("versao"), [])
        ponto = _ponto(linhas, nota.get("trecho")) if nota.get("alvo") == "texto" else None
        if ponto is not None:
            notas.setdefault(ponto, []).append((nota["versao"], linhas[_indice(linhas, ponto)], nota["comentario"]))
        if nota.get("versao") == ultima["n"] and nota.get("alvo") != "imagem":
            soltas.append(ponto)
    pontos = [
        p for p, suas in notas.items() if len({v for v, _, _ in suas}) > 1 and any(v == ultima["n"] for v, _, _ in suas)
    ]
    if not pontos:
        return None
    if any(ponto not in pontos for ponto in soltas):
        return _fora("há nota nova geral, ou em linha que não repetiu")
    if ultima.get("resposta"):
        return _fora("o post tem duas partes")
    atuais = versoes[ultima["n"]]
    alvos = sorted((_indice(atuais, p), notas[p]) for p in pontos if _indice(atuais, p) < len(atuais))
    return (atuais, alvos) if alvos else None


def _e_trio(fatos):
    return all(re.search(rf'"{campo}"\s*:', fatos) for campo in CAMPOS_DO_TRIO)


def _notas_ditas(notas):
    return "\n".join(f"- sobre “{linha}”: {comentario}" for _, linha, comentario in notas)


def _pedido_do_trio(fatos, achado):
    atuais, alvos = achado
    mudam = [
        f"MUDE SÓ ESTA LINHA, com uma opção diferente em cada versão: {atuais[indice]}\nTODAS AS NOTAS DELE NELA:\n{_notas_ditas(notas)}"
        for indice, notas in alvos
    ]
    return "\n\n".join(
        [
            fatos.strip(),
            "MUDANÇA DE CONTEÚDO: ele devolveu linha repetidas vezes. O formato JSON acima continua valendo, "
            "com as 3 versões, pt, sentido e imagens. Cada versão tem os blocos do TEXTO ATUAL, um por linha, "
            "e todo bloco não apontado abaixo vai copiado letra por letra, mesmo que o pedido acima mande variar.",
            "TEXTO ATUAL:\n" + "\n".join(atuais),
            *mudam,
        ]
    )


def pedido(fatos, achado):
    if _e_trio(fatos):
        return _pedido_do_trio(fatos, achado)
    atuais, alvos = achado
    partes = [
        fatos.strip(),
        "MUDANÇA DE FORMATO: ignore o formato de resposta acima. Ele devolveu esta linha repetidas vezes.",
        "TEXTO ATUAL:\n" + "\n".join(atuais),
    ]
    for indice, notas in alvos:
        ditas = _notas_ditas(notas)
        partes.append(
            f"Escreva três opções SÓ desta linha, bem diferentes entre si: {atuais[indice]}\nTODAS AS NOTAS DELE NELA:\n{ditas}"
        )
    forma = (
        '{"opcoes": ["...", "...", "..."]}'
        if len(alvos) == 1
        else '{"opcoes": [["...", "...", "..."], ...]}, uma lista de três por linha pedida, na ordem'
    )
    return "\n\n".join([*partes, f"Responda só com este JSON: {forma}"])


def _conferir(opcoes, antigas):
    if (
        not isinstance(opcoes, list)
        or len(opcoes) != OPCOES
        or not all(isinstance(o, str) and o.strip() and "\n" not in o.strip() for o in opcoes)
    ):
        raise OpcoesTortas("o escritor precisa dar três opções de uma linha cada")
    chaves = [caderno.chave(o) for o in opcoes]
    if any(SequenceMatcher(None, a, b).ratio() >= QUASE_IGUAL for a, b in combinations(chaves, 2)):
        raise OpcoesTortas("o escritor repetiu a opção, ou deu duas quase iguais")
    if set(chaves) & {caderno.chave(linha) for linha in antigas}:
        raise OpcoesTortas("o escritor devolveu uma linha que ele já recusou")
    return [o.strip() for o in opcoes]


def _lido(resposta, campo):
    try:
        dados = json.loads(resposta[resposta.index("{") : resposta.rindex("}") + 1])
        return dados, dados[campo]
    except (ValueError, KeyError, TypeError) as erro:
        raise OpcoesTortas("o escritor não respondeu no formato pedido") from erro


def _frase(valor):
    return isinstance(valor, str) and bool(valor.strip())


def _versao_inteira(versao, tamanho):
    return (
        isinstance(versao, dict)
        and _frase(versao.get("sentido"))
        and all(
            isinstance(versao.get(campo), list) and len(versao[campo]) == tamanho and all(map(_frase, versao[campo]))
            for campo in ("blocos", "pt")
        )
    )


def _trio(resposta, achado):
    atuais, alvos = achado
    dados, versoes = _lido(resposta, "versoes")
    if (
        not isinstance(versoes, list)
        or len(versoes) != OPCOES
        or not all(_versao_inteira(v, len(atuais)) for v in versoes)
        or not isinstance(dados.get("imagens"), dict)
    ):
        raise OpcoesTortas("o escritor precisa dar 3 versões com todos os blocos, pt, sentido e imagens")
    apontadas = {indice for indice, _ in alvos}
    for versao in versoes:
        if any(
            bloco != atual
            for i, (bloco, atual) in enumerate(zip(versao["blocos"], atuais, strict=True))
            if i not in apontadas
        ):
            raise OpcoesTortas("o escritor mexeu em linha que ele não apontou")
    for indice, notas in alvos:
        _conferir([v["blocos"][indice] for v in versoes], [linha for _, linha, _ in notas])
    return json.dumps(dados, ensure_ascii=False, indent=1)


def textos(resposta, fatos, achado):
    if _e_trio(fatos):
        return _trio(resposta, achado)
    atuais, alvos = achado
    _, opcoes = _lido(resposta, "opcoes")
    por_linha = [opcoes] if len(alvos) == 1 else opcoes
    if not isinstance(por_linha, list) or len(por_linha) != len(alvos):
        raise OpcoesTortas("o escritor precisa dar três opções para cada linha pedida")
    prontas = [
        _conferir(suas, [linha for _, linha, _ in notas]) for suas, (_, notas) in zip(por_linha, alvos, strict=True)
    ]
    versoes = []
    for k in range(OPCOES):
        linhas = list(atuais)
        for suas, (indice, _) in zip(prontas, alvos, strict=True):
            linhas[indice] = suas[k]
        versoes.append({"blocos": linhas})
    return json.dumps({"versoes": versoes}, ensure_ascii=False, indent=1)
