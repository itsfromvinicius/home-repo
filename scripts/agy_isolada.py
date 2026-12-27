import json
import os
import subprocess
import tempfile
from pathlib import Path

from scripts import agy_contas
from scripts.agy_intermediario import saida_so_para_o_google
from scripts.agy_preso import (
    casa_nova,
    chaves_das_casas,
    comando_da_agy,
    preso,
    traz_chave,
)
from scripts.video.escrita import neon


def perguntar(modelo, pedido, extras=()):
    if len(pedido.encode()) > neon.BYTES_DO_PEDIDO:
        raise neon.ErroDoNeon(f"{modelo}: o pedido passa de {neon.BYTES_DO_PEDIDO} bytes; revise o texto em partes")

    def tentar(conta):
        comando = comando_da_agy(Path(conta, "bin", "agy").resolve(), modelo, extras)
        entrada = json.dumps({"event": "user", "message": {"content": pedido}}) + "\n"
        with tempfile.TemporaryDirectory() as pasta, saida_so_para_o_google() as (porta, recusados):
            feito = preso(comando, casa_nova(pasta, conta), porta, input=entrada, timeout=neon.PRAZO_S)
            chaves = chaves_das_casas(conta, pasta)
        if not chaves:
            raise neon.ErroDoNeon(f"{modelo}: não li a chave da conta, então não há como conferir a resposta")
        resposta, erro = neon._ler(feito)
        if recusados:
            erro += f"\nrecusados pelo isolamento: {len(recusados)} ({', '.join(sorted(set(recusados)))})"
        if traz_chave(f"{resposta or ''}\n{erro}", chaves):
            raise neon.ErroDoNeon(f"{modelo}: resposta recusada inteira: trouxe pedaço da chave")
        return (resposta, erro), erro if resposta is None else ""

    try:
        resposta, erro = agy_contas.executar(tentar, os.environ.get("AGY_HOME"))
    except (OSError, subprocess.SubprocessError, agy_contas.SemCota) as falha:
        motivo = str(falha) if isinstance(falha, agy_contas.SemCota) else type(falha).__name__
        raise neon.ErroDoNeon(f"{modelo}: não rodou ({motivo})") from None
    if not (resposta or "").strip():
        raise neon.ErroDoNeon(f"{modelo}: {erro.strip()[:300] or 'resposta vazia'}")
    return resposta
