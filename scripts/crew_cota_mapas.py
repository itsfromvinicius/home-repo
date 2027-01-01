import json
import os

Fail = None
crew = None


def arquivo():
    return os.path.join(crew.STATE, "_cota-mapas.json")


def lidas():
    return crew.file_state(arquivo())


def em_andamento(mapa):
    return mapa["aberta"] or bool(mapa.get("continuacoes")) or any(f["aberta"] for f in mapa.get("filhas", []))


def anotar(registro, mapa, leitura):
    chave = "%s#%d" % (mapa["repo"], mapa["numero"])
    if em_andamento(mapa):
        registro.setdefault(chave, dict(antes=leitura)).pop("depois", None)
    elif chave in registro:
        registro[chave].setdefault("depois", leitura)


def rodada():
    cota = crew.module("crew_cota")
    atual = cota.ler_arquivo()
    if not atual or cota.velha(atual):
        return
    leitura = dict(at=atual["at"], janelas=atual.get("janelas"))
    registro = lidas()
    antes = json.dumps(registro, sort_keys=True)
    for frente in crew.module("crew_frentes").todas():
        if frente["tipo"] == "mapa":
            anotar(registro, frente, leitura)
    if json.dumps(registro, sort_keys=True) != antes:
        os.makedirs(crew.STATE, exist_ok=True)
        crew.write_text(arquivo(), json.dumps(registro, ensure_ascii=False))


def no_periodo(desde, ate):
    instante = crew.module("crew_cota").instante
    achados = {}
    for chave, um in sorted(lidas().items()):
        comeco = instante(um["antes"]["at"])
        fim = instante(um["depois"]["at"]) if "depois" in um else None
        if comeco <= ate and (fim is None or fim >= desde):
            achados[chave] = um
    return achados
