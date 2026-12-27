import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts import agy_contas, texto_ao_modelo
from scripts.video.escrita.vaga import ESCRITOR, morrer_com_o_pai, vaga

MODELO = "gemini-4-neon-medium"
PRAZO_S = 600
BYTES_DO_PEDIDO = 130_000


class ErroDoNeon(Exception):
    pass


class SemCotaAgora(ErroDoNeon):
    pass


def _ler(feito):
    eventos = [agy_contas.evento_da_linha(linha) for linha in feito.stdout.splitlines()]
    dados = next((e["result"] for e in reversed(eventos) if isinstance(e.get("result"), dict)), None)
    if dados is None:
        return None, f"{feito.stderr}\n{feito.stdout}"
    if dados.get("status") != "SUCCESS":
        return None, f"{json.dumps(dados, ensure_ascii=False)}\n{feito.stderr}"
    resposta = str(dados.get("response") or "")
    if not resposta.strip():
        erros = [str(e["error"]) for e in eventos if e.get("error")]
        return None, "\n".join(["resposta vazia", feito.stderr, *erros])
    return resposta, ""


def _na_fila(papel):
    return lambda na_frente: sys.stderr.write(f"neon {papel}: na fila, {na_frente} na frente\n")


def perguntar(modelo, pedido, papel=ESCRITOR, vez=(None, lambda: None)):
    prioridade, na_vez = vez
    if len(pedido.encode()) > BYTES_DO_PEDIDO:
        raise ErroDoNeon(f"{modelo}: o pedido passa de {BYTES_DO_PEDIDO} bytes; revise o texto em partes")

    def tentar(casa):
        comando = [
            str(Path(casa, "bin", "agy")),
            "--model",
            modelo,
            "--disable-slash-commands",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
        ]
        entrada = json.dumps({"event": "user", "message": {"content": texto_ao_modelo.limpar(pedido)}}) + "\n"
        na_vez()
        with tempfile.TemporaryDirectory() as vazia:
            feito = subprocess.run(
                comando,
                input=entrada,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=PRAZO_S,
                cwd=vazia,
                env=agy_contas.ambiente(casa),
                check=False,
                preexec_fn=morrer_com_o_pai,
            )
        resposta, erro = _ler(feito)
        return (resposta, erro), erro

    try:
        with vaga(papel, _na_fila(papel), prioridade):
            resposta, erro = agy_contas.executar(tentar, os.environ.get("AGY_HOME"))
    except agy_contas.SemCota as falha:
        raise SemCotaAgora(f"{modelo}: não rodou ({falha})") from falha
    except (OSError, subprocess.SubprocessError) as falha:
        raise ErroDoNeon(f"{modelo}: não rodou ({type(falha).__name__})") from falha
    if resposta is None:
        raise ErroDoNeon(f"{modelo}: {erro.strip()[:300]}")
    return texto_ao_modelo.voltar(resposta)
