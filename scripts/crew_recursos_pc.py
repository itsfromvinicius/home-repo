import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

crew = None
FORMATO = "%Y-%m-%dT%H:%M:%SZ"


def numero(valor, teto, decimal=False):
    tipos = (int, float) if decimal else (int,)
    if type(valor) not in tipos or not 0 <= valor <= teto:
        raise ValueError("medida inválida")
    return valor


def capacidade(dados, unidade):
    total, livre = "total_" + unidade, "livre_" + unidade
    decimal = unidade == "gb"
    tamanho = numero(dados[total], 2**31, decimal)
    if not tamanho:
        raise ValueError("capacidade inválida")
    return {total: tamanho, livre: numero(dados[livre], tamanho, decimal)}


def validar(dados):
    try:
        if dados["host"] != "pc" or type(dados["alcancavel"]) is not bool:
            return None
        instante = datetime.strptime(dados["at"], FORMATO).replace(tzinfo=timezone.utc)
        if instante.strftime(FORMATO) != dados["at"] or instante > datetime.now(timezone.utc):
            return None
        saida = dict(host="pc", at=dados["at"], alcancavel=dados["alcancavel"])
        if dados["alcancavel"]:
            cpu = dados["cpu"]
            saida.update(
                nucleos=numero(dados["nucleos"], 4096),
                memoria=capacidade(dados["memoria"], "mb"),
                disco=capacidade(dados["disco"], "gb"),
                cpu=dict(uso_pct=numero(cpu["uso_pct"], 100, True), fila=numero(cpu["fila"], 2**31)),
            )
            if not saida["nucleos"]:
                return None
        return saida
    except (TypeError, KeyError, ValueError, OverflowError):
        return None


def incluir(pacote):
    if pacote["maquina"] == "pc":
        dados = validar(crew.module("crew_recursos").ler_arquivo("pc"))
        if dados:
            pacote["recursos_pc"] = dados
    return pacote


def salvar(destino, dados):
    destino.parent.mkdir(mode=0o700, exist_ok=True)
    if destino.parent.is_symlink() or destino.parent.stat().st_mode & 0o077:
        return
    anterior = validar(crew.file_state(destino))
    if anterior and anterior["at"] >= dados["at"]:
        return
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False) as f:
        try:
            f.write(json.dumps(dados).encode())
            f.close()
            os.replace(f.name, destino)
        finally:
            Path(f.name).unlink(missing_ok=True)


def receber(maquina, pacote):
    if maquina != "pc":
        return
    dados = validar(pacote.get("recursos_pc"))
    if dados:
        destino = Path(crew.module("crew_maquinas").pasta(maquina), "recursos", "_recursos-pc.json")
        try:
            salvar(destino, dados)
            return dados["at"]
        except OSError:
            return
