import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from scripts.fabrica import entrega, etapa

MOTIVOS = {
    "agent": "agente sem resultado válido",
    "timeout": "prazo da pesquisa esgotado",
    "duplicate": "duplicata sem destino confirmado",
    "secret": "possível segredo",
    "format": "material inválido ou campo reservado",
    "image": "imagem inválida",
    "changed": "reserva, pedido ou dependências mudaram",
    "quota": "cota do modelo esgotada",
    "publish": "falha na publicação",
    "type": (
        "etiqueta errada para o tipo do ticket. agent:research só faz wayfinder:research; "
        "tire agent:blocked e use agent:explore"
    ),
}


def conferir(item):
    with tempfile.TemporaryDirectory() as pasta:
        plano = Path(pasta) / "plan.json"
        plano.write_text(json.dumps({"issues": [item]}, ensure_ascii=False), encoding="utf-8")
        entrega.plano(plano)
    if item["tag"] == "step":
        material = etapa.arquivos(item)
        for parte in [*material.values(), etapa.resposta(item, "ETAPA.md")]:
            entrega.exigir_sem_segredo("etapa", parte)
            entrega.conferir_texto(parte)


def fotos_do_item(item, origem):
    fotos = list(origem.glob(f"{item['number']}-*.png"))
    if item["tag"] == "step" and fotos:
        print("::warning::Etapa: foto descartada; só o material conferido será entregue.")
        return []
    for foto in fotos:
        if not re.fullmatch(r"[0-9]+-[A-Za-z0-9._-]+\.png", foto.name) or foto.is_symlink() or not foto.is_file():
            raise entrega.Recusa("imagem inválida")
        with foto.open("rb") as arquivo:
            if arquivo.read(len(entrega.PNG)) != entrega.PNG:
                raise entrega.Recusa("imagem inválida")
    return fotos


def motivo(item, falhas):
    if item.get("duplicate_of") in falhas:
        return "duplicate"
    if "stop" in item:
        return item["stop"] if item["stop"] in ("timeout", "agent", "duplicate", "quota", "type") else "format"
    try:
        conferir(item)
    except entrega.Segredo:
        return "secret"
    except (entrega.Recusa, KeyError, TypeError, ValueError, AttributeError):
        return "format"
    return None


def isolar(item, origem, destino, falhas):
    numero = item["number"]
    codigo = motivo(item, falhas)
    if not codigo:
        try:
            for foto in fotos_do_item(item, origem):
                shutil.copyfile(foto, destino / foto.name)
            return item
        except (entrega.Recusa, OSError):
            codigo = "image"
    falhas.add(numero)
    print(f"::warning::Pesquisa recusada: {MOTIVOS[codigo]}.")
    parada = {"number": numero, "tag": "blocked", "stop": codigo, "comment": "Pesquisa interrompida."}
    if codigo == "quota" and type(item.get("reset")) is int:
        parada["reset"] = item["reset"]
    return parada


def separar(pasta, origem):
    destino = pasta / "checked-images"
    destino.mkdir()
    plano = pasta / "plan.json"
    if plano.is_symlink() or not plano.is_file() or origem.is_symlink():
        raise entrega.Recusa("entrada indireta")
    itens = json.loads(plano.read_text(encoding="utf-8"))["issues"]
    falhas = set()
    for i in sorted(range(len(itens)), key=lambda i: "duplicate_of" in itens[i]):
        itens[i] = isolar(itens[i], origem, destino, falhas)
    plano.write_text(json.dumps({"issues": itens}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "motivo":
        print(MOTIVOS.get(sys.argv[2], MOTIVOS["format"]))
    else:
        try:
            separar(Path(sys.argv[1]), Path(sys.argv[2]))
        except (OSError, ValueError, KeyError, TypeError, entrega.Recusa):
            sys.exit("::error::Não foi possível ler o plano ou separar as imagens.")
