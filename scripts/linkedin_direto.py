import argparse
import re
import sys
from datetime import UTC, datetime, timedelta

from scripts.apagar_teste import DE_VERDADE, exigir

BLOQUEIO = "LinkedIn bloqueado: autenticação automática indisponível."


def validar_identidade(esperada, guardada, codigo, dados):
    pessoa = dados.get("sub")
    exigir(
        codigo == 200 and isinstance(pessoa, str) and re.fullmatch(r"[\w-]+", pessoa) and dados.get("name"),
        "identidade do LinkedIn não confirmada",
    )
    exigir(pessoa == guardada == esperada, "a chave é de outra conta do LinkedIn")


def validar_emissao(dados):
    prazo = dados.get("expires_in")
    exigir(type(prazo) is int and 0 < prazo <= 60 * 86400, "validade ausente ou inválida na emissão")
    try:
        emitida = datetime.fromisoformat(dados.get("emitida", ""))
        agora = datetime.now(UTC)
        restante = timedelta(seconds=prazo) - (agora - emitida)
    except (ValueError, TypeError, OverflowError):
        exigir(False, "validade incerta: emissão ausente ou sem fuso")
    exigir(emitida <= agora, "validade incerta: emissão no futuro")
    exigir(restante > timedelta(hours=1), "validade esgotada ou inferior à margem de uma hora")


def bloqueado(ambiente):
    ambiente.dizer(BLOQUEIO)
    return 1


def guardar(escrito, ambiente=DE_VERDADE, *, emitida=""):
    return bloqueado(ambiente)


def provar_direto(ambiente=DE_VERDADE):
    return bloqueado(ambiente)


def main(argv=None):
    argumentos = argparse.ArgumentParser(description=BLOQUEIO)
    argumentos.add_argument("acao", choices=("guardar", "provar"))
    argumentos.parse_args(argv)
    return bloqueado(DE_VERDADE)


if __name__ == "__main__":
    sys.exit(main())
