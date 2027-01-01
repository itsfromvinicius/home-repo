import json
import re
import sys
from pathlib import Path

from scripts.fabrica import relato
from scripts.fabrica.entrega import Recusa

PREFIXO = "fabrica:motivo "
OUTRA_PR = "outra-pr"
PASTA = "pasta-so-leitura"
DECISAO = "falta-decisao"
AREAS = {
    "dinheiro",
    "publicação",
    "segredo",
    "permissão",
    "ação sem volta",
    "regra de mescla",
    "skill novo",
    "produto",
}
LIMITE = 16000
CAMPO = re.compile(r"(?m)^Sem commit: *(.+?)[ \t\r]*$")
ESPERA_DE_PR = f"sem-commit-{OUTRA_PR}-"
FALTA_DECISAO = f"sem-commit-{DECISAO}"


def pergunta_valida(dito):
    return dito.get("area") in AREAS and str(dito.get("pergunta", "")).count("?") == 1


def valido(dito):
    nome = dito.get("motivo")
    if nome == OUTRA_PR:
        return set(dito) == {"motivo", "pr"} and type(dito["pr"]) is int and dito["pr"] > 0
    if nome == PASTA:
        return set(dito) == {"motivo"}
    if nome != DECISAO or set(dito) != {"motivo", "area", "pergunta", "recomendacao"}:
        return False
    try:
        textos_publicos = all(relato.conferir(dito[campo]) for campo in ("pergunta", "recomendacao"))
    except Recusa:
        return False
    return textos_publicos and pergunta_valida(dito)


def linha_do(texto, rotulo):
    achada = re.search(rf"(?m)^{rotulo}: *(.+?)[ \t\r]*$", texto)
    return achada[1] if achada else ""


def declarado(texto):
    campos = CAMPO.findall(texto)
    if len(campos) != 1:
        return None
    if outra := re.fullmatch(rf"{OUTRA_PR} +#?([0-9]{{1,7}})", campos[0]):
        dito = {"motivo": OUTRA_PR, "pr": int(outra[1])}
    else:
        dito = {"motivo": campos[0]}
    if dito["motivo"] == DECISAO:
        rotulos = {"area": "Área", "pergunta": "Pergunta", "recomendacao": "Recomendo"}
        dito |= {campo: linha_do(texto, rotulo) for campo, rotulo in rotulos.items()}
    return dito if valido(dito) else None


def ler(textos):
    for texto in reversed(list(textos)):
        if texto.startswith(PREFIXO):
            try:
                dito = json.loads(texto.removeprefix(PREFIXO))
                return dito if valido(dito) else None
            except (ValueError, AttributeError, TypeError):
                return None
    return None


def chave(textos):
    dito = ler(textos)
    if not dito:
        return "sem-commit"
    if dito["motivo"] == OUTRA_PR:
        return f"{ESPERA_DE_PR}{dito['pr']}"
    return f"sem-commit-{dito['motivo']}"


def main(comando, arquivo):
    lido = Path(arquivo)
    if comando != "imprimir" or lido.is_symlink() or not lido.is_file() or lido.stat().st_size > LIMITE:
        return
    if dito := declarado(lido.read_text(encoding="utf-8", errors="replace")):
        print(f"{PREFIXO}{json.dumps(dito, ensure_ascii=False)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
