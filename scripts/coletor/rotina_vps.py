import argparse
import json
import os
import resource
import subprocess
import sys
import time
from functools import partial
from pathlib import Path

from scripts.aprender import modelo
from scripts.coletor import guarda, leitor_vps, rascunhos_x, vps_chrome

DAS, ATE = 7, 23
NA_VEZ = (("meus", 7, 1), ("bookmarks", 7, 1), ("seguindo", 7, 1), ("meus", 19, 2))
TIMERS = ("leitor-vps.timer", "sininho-vps.timer")


def devidas(feitas, hora, descansa=lambda _: False):
    pendentes = [
        parte
        for parte, desde, vezes in NA_VEZ
        if hora >= desde and feitas.get(parte, 0) < vezes and not descansa(parte)
    ]
    return pendentes[:1]


def desligar():
    subprocess.run(["systemctl", "--user", "disable", "--now", *TIMERS], capture_output=True, timeout=30, check=False)


def _medir(pasta, medida):
    with open(
        os.open(pasta / "medidas.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8"
    ) as saida:
        saida.write(json.dumps(medida, ensure_ascii=False) + "\n")


def _memoria(mundo):
    memoria = {"mb_leitor": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}
    try:
        do_chrome = mundo.servico("show", "--property=MemoryCurrent", "--value")
    except (OSError, subprocess.SubprocessError):
        return memoria
    return memoria | ({"mb_chrome": int(do_chrome) // 2**20} if str(do_chrome).isdigit() else {})


def _fazer(persona, mundo, parte, relogio):
    pasta = persona / "robo-coleta"
    inicio, agora = relogio(), leitor_vps.dia_dele(persona, mundo.agora())
    medida = {"dia": agora.date().isoformat(), "hora": agora.strftime("%H:%M"), "parte": parte, "novos": 0}
    try:
        ficha = leitor_vps.ler_passo(parte, persona, mundo, 0)
    except vps_chrome.Adiar as motivo:
        _medir(pasta, medida | {"segundos": round(relogio() - inicio), "resultado": f"adiado: {motivo}"})
        raise
    except Exception as erro:
        _medir(pasta, medida | {"segundos": round(relogio() - inicio), "resultado": f"falhou ({type(erro).__name__})"})
        raise
    medida |= {chave: ficha[chave] for chave in ("ordem", "menu", "navegador_ms") if ficha.get(chave) is not None}
    resultado = "pouco" if leitor_vps.pouco(parte, ficha) else "ok"
    if parte == "marcados":
        medida |= _memoria(mundo)
    _medir(pasta, medida | {"segundos": round(relogio() - inicio), "resultado": resultado, "novos": ficha["posts"]})
    return ficha


def _rascunhar(persona, mundo):
    pasta, chamadas = persona / "robo-coleta", []
    dia = leitor_vps.dia_dele(persona, mundo.agora()).date().isoformat()
    antes, perguntar = modelo.gastos(pasta).get(dia, 0), modelo.perguntar

    def contada(*args):
        chamadas.append(1)
        return perguntar(*args)

    modelo.perguntar = contada
    try:
        rascunhos_x.rascunhar(persona, mundo.agora())
    except Exception as erro:  # noqa: BLE001
        _medir(
            persona / "robo-coleta",
            {
                "dia": leitor_vps.dia_dele(persona, mundo.agora()).date().isoformat(),
                "parte": "rascunhos",
                "novos": 0,
                "segundos": 0,
                "resultado": f"adiado: modelo ({type(erro).__name__})",
            },
        )
    finally:
        modelo.perguntar = perguntar
    tokens = modelo.gastos(pasta).get(dia, 0) - antes
    medida = {"dia": dia, "parte": "modelo", "novos": 0, "segundos": 0, "resultado": "ok"}
    _medir(pasta, medida | {"chamadas": len(chamadas), "tokens": tokens})
    rascunhos_x.avisar(persona, mundo.agora())


def _ler_parte(persona, falhas, parte, ler):
    if falhas.tentar(parte, ler) is None:
        return False
    leitor_vps.anotar_visita(persona / "robo-coleta", {"dia": falhas.dia, "resultado": "ok", "motivo": "VPS"})
    return True


def _rodar_partes(persona, mundo, relogio, agora):
    pasta, dia = persona / "robo-coleta", agora.date().isoformat()
    estado = leitor_vps._ler_json(pasta / "rotina.json")
    if estado.get("dia") != dia:
        estado = {"dia": dia, "feitas": {}}
    with leitor_vps.Falhas(persona, mundo, dia) as falhas:
        for parte in devidas(estado["feitas"], agora.hour, falhas.descansa):
            if _ler_parte(persona, falhas, parte, partial(_fazer, persona, mundo, parte, relogio)):
                estado["feitas"][parte] = estado["feitas"].get(parte, 0) + 1
                leitor_vps._trocar_json(pasta / "rotina.json", estado)
    return "com falha" if falhas.falharam else "ok"


def _ler_o_sininho(persona, mundo, relogio, agora):
    try:
        with leitor_vps.Falhas(persona, mundo, agora.date().isoformat()) as falhas:
            if not falhas.descansa("marcados"):
                _ler_parte(persona, falhas, "marcados", partial(_fazer, persona, mundo, "marcados", relogio))
    except vps_chrome.Adiar:
        _rascunhar(persona, mundo)
        raise
    _rascunhar(persona, mundo)
    return "com falha" if falhas.falharam else "ok"


def _visita(persona, mundo, desligar, fazer):
    pasta = guarda.pasta_privada(persona / "robo-coleta")
    agora = leitor_vps.dia_dele(persona, mundo.agora())
    try:
        with guarda.tranca(pasta):
            if (pasta / "PARADO").exists():
                return "parado até alguém olhar"
            return fazer(agora)
    except vps_chrome.Adiar:
        return "adiado"
    except Exception as erro:  # noqa: BLE001
        leitor_vps.parar(persona, mundo, agora.date().isoformat(), erro)
        desligar()
        return "parou"


def rodada(persona, mundo, desligar=desligar, relogio=time.monotonic):
    def partes(agora):
        if not DAS <= agora.hour < ATE:
            return "fora do horário"
        return _rodar_partes(persona, mundo, relogio, agora)

    return _visita(persona, mundo, desligar, partes)


def sininho(persona, mundo, desligar=desligar, relogio=time.monotonic):
    return _visita(persona, mundo, desligar, partial(_ler_o_sininho, persona, mundo, relogio))


def resumo(persona):
    pasta = persona / "robo-coleta"
    somas, picos = {}, {}
    linhas = (
        (pasta / "medidas.jsonl").read_text(encoding="utf-8").splitlines() if (pasta / "medidas.jsonl").exists() else []
    )
    for medida in map(json.loads, linhas):
        soma = somas.setdefault(
            (medida["dia"], medida["parte"]), {"visitas": 0, "adiadas": 0, "segundos": 0, "novos": 0}
        )
        if medida["resultado"].startswith("adiado"):
            soma["adiadas"] += 1
            continue
        soma["visitas"] += 1
        soma["segundos"] += medida["segundos"]
        soma["novos"] += medida["novos"]
        for onde in ("leitor", "chrome"):
            picos[onde] = max(picos.get(onde, 0), medida.get(f"mb_{onde}", 0))
    saida = [
        f"{dia} {parte}: {s['visitas']} visitas, {s['segundos'] / max(s['visitas'], 1):.0f} s cada, "
        f"{s['novos'] / max(s['visitas'], 1):.1f} novos por visita, {s['adiadas']} adiadas"
        for (dia, parte), s in sorted(somas.items())
    ]
    tokens = [f"{dia} tokens: {total}" for dia, total in sorted(modelo.gastos(pasta).items())]
    return (
        "\n".join(
            [
                *saida,
                *tokens,
                *[f"pico de memória do {onde}: {mb} MB" for onde, mb in picos.items() if mb],
                *rascunhos_x.medianas(pasta),
            ]
        )
        or "nada medido ainda"
    )


def main(lista=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.coletor.rotina_vps")
    analisador.add_argument("acao", choices=("rodar", "sininho", "medidas"))
    analisador.add_argument("--pasta", type=Path, default=leitor_vps.PERSONA)
    opcoes = analisador.parse_args(lista)
    if opcoes.acao == "medidas":
        print(resumo(opcoes.pasta))
        return 0
    visitar = sininho if opcoes.acao == "sininho" else rodada
    resultado = visitar(opcoes.pasta, vps_chrome.Mundo())
    print(resultado)
    return int(resultado == "parou")


if __name__ == "__main__":
    sys.exit(main())
