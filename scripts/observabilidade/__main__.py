import argparse
import datetime as dt
import json
import os
import secrets
import tempfile
from collections import defaultdict
from pathlib import Path

from .comparar import DIMENSOES, comparar
from .contrato import unicos, validar
from .fontes import ler, linhas

TETO = 32 * 1024 * 1024
BRUTOS = 7
DIARIOS = 365


def chave_local(pasta):
    arquivo = pasta / "chave"
    if not arquivo.exists():
        if (pasta / "historico.json").exists():
            raise ValueError("histórico sem chave; recupere a chave privada")
        with os.fdopen(os.open(arquivo, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
            f.write(secrets.token_bytes(32))
    if arquivo.is_symlink() or (os.name == "posix" and arquivo.stat().st_mode & 0o077):
        raise ValueError("chave não privada")
    return arquivo.read_bytes()


def gravar(pasta, dados):
    destino = pasta / "historico.json"
    bloco = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode()
    anterior = destino.stat().st_size if destino.exists() else 0
    if max(anterior, len(bloco)) * 2 + 32 > TETO:
        raise ValueError("teto de disco; histórico anterior mantido")
    with tempfile.NamedTemporaryFile(dir=pasta, delete=False) as f:
        temporario = Path(f.name)
        try:
            f.write(bloco)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temporario, destino)
        finally:
            f.close()
            temporario.unlink(missing_ok=True)


def diario(eventos):
    grupos = defaultdict(list)
    for e in eventos:
        grupos[e["utc"][:10], e["etapa"], e["estado"]].append(e["metricas"])
    for (dia, etapa, estado), amostra in sorted(grupos.items()):
        medidas = {}
        for k in sorted({k for m in amostra for k in m}):
            valores = [m[k] for m in amostra if m.get(k) is not None]
            medidas[k] = dict(n=len(valores), soma=sum(valores) if valores else None)
        yield dict(dia=dia, etapa=etapa, estado=estado, n=len(amostra), metricas=medidas)


def recorte(eventos, ate, por):
    desde = (ate - dt.timedelta(days=DIARIOS - 1)).isoformat()
    curto = (ate - dt.timedelta(days=BRUTOS - 1)).isoformat()
    ano = unicos(e for e in eventos if desde <= e["utc"][:10] <= ate.isoformat())
    return dict(
        schema=1,
        ate=ate.isoformat(),
        eventos=[e for e in ano if e["utc"][:10] >= curto],
        diario=list(diario(ano)),
        comparacao=comparar(ano, por),
    )


def executar(a):
    if a.saida.resolve().is_relative_to(a.copia.resolve()):
        raise ValueError("use uma saída separada da cópia")
    a.saida.mkdir(mode=0o700, parents=True, exist_ok=True)
    if a.saida.is_symlink() or (os.name == "posix" and a.saida.stat().st_mode & 0o077):
        raise ValueError("pasta de saída não privada")
    eventos, cobertura = ler(a.copia, chave_local(a.saida))
    if not eventos:
        raise ValueError("sem observações; histórico anterior mantido")
    if a.adicional:
        eventos.extend(validar(e) for e in linhas(a.adicional, "adicional", cobertura))
        if cobertura["adicional"] != "ok":
            raise ValueError("fonte adicional ausente")
    dados = recorte(eventos, a.ate, a.por)
    if not dados["diario"]:
        raise ValueError("intervalo sem observações")
    gravar(a.saida, dict(dados, cobertura=cobertura))


def main():
    p = argparse.ArgumentParser(description="Compara uma cópia integral de telemetria privada sem consultar serviços.")
    p.add_argument("--copia", type=Path, required=True)
    p.add_argument("--saida", type=Path, required=True)
    p.add_argument("--por", choices=DIMENSOES, default="modelo")
    p.add_argument("--ate", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone.utc).date())
    p.add_argument("--adicional", type=Path)
    try:
        executar(p.parse_args())
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError):
        p.exit(
            1, "Erro de leitura, validação ou gravação. Confira a cópia e a pasta privada; não publiquei nova medida.\n"
        )


if __name__ == "__main__":
    main()
