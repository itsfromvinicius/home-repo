import contextlib
import fcntl
import json
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from scripts.coletor import guarda
from scripts.posts_x import (
    barra,
    conferencia_robo,
    conta,
    destino,
    fila,
    revisar,
    saiu,
    site,
    texto,
    vps_partes,
    vps_tela,
    vps_video,
)
from scripts.posts_x.veredito_do_robo import NADA_FEITO

TRAVA_DO_CHROME = Path.home() / ".local" / "state" / "robo-vps" / "chrome.lock"
PORTA = "http://127.0.0.1:9227"
UNIDADE_DO_CHROME = "robo-x-chrome.service"
ESPERA_DA_TRAVA = 90
PROVAS = "provas"


class NaoDeu(RuntimeError):
    pass


def link(numero):
    return f"https://x.com/{conta.ARROBA}/status/{numero}"


def _travar(arquivo, fim):
    while True:
        try:
            return fcntl.flock(arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= fim:
                raise NaoDeu("ESPERA: vps: o Chrome da VPS estava ocupado") from None
            time.sleep(0.2)


@contextlib.contextmanager
def vez(trava, espera=ESPERA_DA_TRAVA):
    trava.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(trava, "a", encoding="utf-8") as arquivo:
        _travar(arquivo, time.monotonic() + espera)
        yield


def _porta(acao):
    return subprocess.run(
        [str(destino.CASA / "login.sh"), acao], capture_output=True, text=True, timeout=90, check=False
    )


def _abrir_a_porta():
    aberta = _porta("abrir-porta")
    if aberta.returncode:
        if "página de login" in aberta.stdout:
            raise NaoDeu("ESPERA: vps: a página de login da VPS estava ligada")
        raise NaoDeu("PAREI: vps: o Chrome da VPS não abriu")


def _systemctl(*partes):
    return subprocess.run(
        ["systemctl", "--user", *partes, UNIDADE_DO_CHROME], capture_output=True, text=True, timeout=30, check=False
    )


@contextlib.contextmanager
def acordado():
    congelado = _systemctl("show", "--property=FreezerState", "--value").stdout.strip() == "frozen"
    if congelado and _systemctl("thaw").returncode:
        raise NaoDeu("ESPERA: vps: o Chrome da VPS estava congelado e não acordou")
    try:
        yield
    finally:
        if congelado:
            _systemctl("freeze")


@contextlib.contextmanager
def _aba():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        pagina = pw.chromium.connect_over_cdp(PORTA).contexts[0].new_page()
        try:
            pagina.set_default_timeout(site.ESPERA_MS)
            yield pagina
        finally:
            with contextlib.suppress(Exception):
                pagina.close()


@contextlib.contextmanager
def chrome():
    with vez(TRAVA_DO_CHROME), acordado():
        _abrir_a_porta()
        with _aba() as pagina:
            yield pagina


@dataclass
class Robo:
    pasta: Path
    casa: Path = destino.CASA
    navegador: Callable = chrome
    base: str = site.BASE


def impedimento(robo, numero, textos, peca):
    agora, pasta = datetime.now().astimezone(), robo.pasta
    for nome in ("PARAR", site.PARADO, destino.PARADO):
        if (pasta / nome).exists():
            return f"ha {nome}"
    if list(robo.casa.glob(f"tentativa-{numero}-{'[0-9a-f]' * 16}")):
        return "ja houve uma tentativa: olhar o perfil, nao repetir"
    if any(saiu.anotado(pasta, agora, t) for t in textos) or saiu.repetido(pasta, agora, set(), peca):
        return "ja consta no saiu.jsonl"
    estado = fila.ler(pasta)
    nossos = {texto.igual(t) for t in textos}
    presos = [p for p in estado["posts"] if p["estado"] != "rascunho" or p.get("enviados")]
    if any(p.get("revisao") == numero or nossos & {texto.igual(t) for t in p["partes"]} for p in presos):
        return f"o {numero} tem entrada na fila da API"
    if numero in fila.abertos_a_mao(pasta):
        return f"o X esta aberto para ele postar o {numero} a mao"
    return ""


def desanotar(pasta, quando, quantas, tentativa):
    with guarda.tranca(pasta):
        linhas = (pasta / saiu.ARQUIVO).read_text(encoding="utf-8").splitlines(keepends=True)
        minhas = {
            n
            for n, linha in enumerate(linhas)
            if linha.strip() and (lida := json.loads(linha))["quando"] == quando and lida["id"] is None
        }
        if len(minhas) != quantas:
            return f"ATENCAO: nao tirei a anotacao (linhas parecidas: {len(minhas)})"
        guarda.trocar(pasta / saiu.ARQUIVO, "".join(linha for n, linha in enumerate(linhas) if n not in minhas))
    tentativa.unlink()
    return NADA_FEITO


def concluir(pasta, partes, feito, quando):
    achados = feito["achados"]
    if achados:
        with guarda.tranca(pasta):
            saiu.completar(pasta, [(texto.igual(partes[i].texto), numero, quando) for i, numero in achados.items()])
    ditas = "; ".join(f"parte {i + 1}: {link(achados[i]) if i in achados else 'nao achei'}" for i in range(len(partes)))
    if len(achados) == len(partes) and feito["videos"]:
        return f"DUVIDA: esta no ar, mas nao vi o video aprovado. {ditas}. Nao repetir (anotacao mantida)"
    if len(achados) == len(partes):
        return f"SAIU: {len(achados)} de {len(partes)} no ar. {ditas}"
    return (
        f"DUVIDA: cliquei; {len(achados)} de {len(partes)} no ar confirmadas. {ditas}. Nao repetir (anotacao mantida)"
    )


def _parar_se_o_x_avisou(pasta, pagina, erro):
    aviso = str(erro) if isinstance(erro, vps_tela.Bloqueio) else ""
    try:
        vps_tela.sem_aviso(pagina)
    except vps_tela.Bloqueio as visto:
        aviso = aviso or str(visto)
    except Exception:
        traceback.print_exc()
    if aviso and aviso != destino.SESSAO_CAIU:
        (pasta / destino.PARADO).write_text(aviso, encoding="utf-8")


def _parei(erro):
    if isinstance(erro, NaoDeu):
        return str(erro)
    sabido = isinstance(erro, (vps_tela.Bloqueio, site.TelaDiferente))
    return f"PAREI: vps: {erro if sabido else f'o robô não conseguiu montar o post ({type(erro).__name__})'}"


def _clicar_e_confirmar(robo, pagina, partes, feito):
    if any((robo.pasta / nome).exists() for nome in ("PARAR", site.PARADO, destino.PARADO)):
        raise site.TelaDiferente("o botão de parar foi ligado")
    with vps_tela.barrar_se_limitou(pagina, partes, feito["achados"]):
        with guarda.tranca(robo.pasta), barra.conferir(robo.pasta):
            numero = feito["numero"]
            if motivo := conferencia_robo.impedimento(robo.pasta, numero, partes):
                raise site.TelaDiferente(motivo)
            if partes != vps_partes.ler(robo.pasta, numero):
                raise site.TelaDiferente("o post mudou enquanto o navegador abria")
            tentativa = robo.casa / f"tentativa-{numero}-{vps_partes.selo(partes)}"
            with tentativa.open("a", encoding="utf-8") as arquivo:
                arquivo.write("\nCLIQUE")
        print("CLIQUE", flush=True)
        feito["clicou"] = True
        try:
            vps_tela.clicar(pagina, partes)
        except Exception:
            traceback.print_exc()
        vps_tela.confirmar(pagina, robo.base, partes, feito["achados"])
    _ver_os_videos(robo, pagina, feito)
    _guardar_provas(robo, pagina, feito["achados"])


def _ver_os_videos(robo, pagina, feito):
    for indice, segundos in list(feito["videos"].items()):
        numero = feito["achados"].get(indice)
        if numero and vps_tela.video_no_ar(pagina, robo.base, numero, segundos):
            del feito["videos"][indice]


def _guardar_provas(robo, pagina, achados):
    provas = robo.pasta / PROVAS
    provas.mkdir(mode=0o700, exist_ok=True)
    for numero in achados.values():
        try:
            vps_tela.fotografar(pagina, robo.base, numero, provas / f"{numero}.png")
        except Exception:
            traceback.print_exc()


def _na_pagina(robo, pagina, partes, feito):
    try:
        vps_tela.abrir(pagina, robo.base)
        vps_tela.montar(pagina, partes)
        vps_tela.conferir(pagina, partes)
        prints = robo.casa / "prints" / f"{datetime.now():%d-%H%M%S}-{feito['numero']}"
        prints.mkdir(mode=0o700, parents=True, exist_ok=True)
        pagina.screenshot(path=prints / "montado.png")
        if feito["clicar"]:
            _clicar_e_confirmar(robo, pagina, partes, feito)
    except Exception as erro:
        _parar_se_o_x_avisou(robo.pasta, pagina, erro)
        raise


def _no_x(robo, numero, partes, clicar):
    feito = {"numero": numero, "clicar": clicar, "clicou": False, "achados": {}, "motivo": "", "videos": {}}
    try:
        vps_video.barrar(partes, liberado=not clicar or vps_video.aceito(robo.casa))
        feito["videos"] = {i: vps_video.da_parte(p) for i, p in enumerate(partes) if vps_video.tem([p])}
        with robo.navegador() as pagina:
            _na_pagina(robo, pagina, partes, feito)
    except Exception as erro:
        traceback.print_exc()
        feito["motivo"] = _parei(erro)
    return feito


def ensaiar(robo, numero):
    feito = _no_x(robo, numero, vps_partes.ler(robo.pasta, numero), clicar=False)
    return feito["motivo"] or "ENSAIO: montado e conferido, sem clicar"


def _reservar(robo, numero, aprovado):
    pasta = robo.pasta
    partes = vps_partes.ler(pasta, numero)
    if vps_partes.selo(partes) != aprovado:
        return "o selo aprovado nao bate com o texto e as imagens de agora", None
    if motivo := conferencia_robo.impedimento(pasta, numero, partes):
        return motivo, None
    textos = [p.texto for p in partes]
    peca = revisar._achar(revisar.ler(pasta), numero).get("peca")
    motivo = impedimento(robo, numero, textos, peca)
    if motivo:
        return motivo, None
    quando = datetime.now().astimezone().isoformat(timespec="seconds")
    robo.casa.mkdir(mode=0o700, parents=True, exist_ok=True)
    tentativa = robo.casa / f"tentativa-{numero}-{aprovado}"
    tentativa.write_text(quando)
    for escrito in textos:
        saiu.anotar_do_robo(pasta, quando, escrito, peca)
    print(f"antes do clique: {len(textos)} linha(s) no saiu.jsonl, quando={quando}", flush=True)
    return "", (partes, quando, tentativa)


def enviar(robo, numero, aprovado):
    with guarda.tranca(robo.pasta / "rodada"):
        try:
            with guarda.tranca(robo.pasta), barra.conferir(robo.pasta):
                motivo, reserva = _reservar(robo, numero, aprovado)
        except (OSError, ValueError):
            return "não consegui conferir a reserva e as notas da barra"
        if motivo:
            return motivo
        partes, quando, tentativa = reserva
        feito = _no_x(robo, numero, partes, clicar=True)
        if feito["clicou"]:
            return concluir(robo.pasta, partes, feito, quando)
        print(feito["motivo"])
        return desanotar(robo.pasta, quando, len(partes), tentativa)


def main(argumentos):
    if len(argumentos) == 2:
        return enviar(Robo(fila.PASTA), *argumentos)
    if len(argumentos) == 3 and argumentos[2] == "--ensaio":
        return ensaiar(Robo(fila.PASTA), argumentos[0])
    return "uso: postar.py <id> <selo> [--ensaio]"


if __name__ == "__main__":
    print(main(sys.argv[1:]))
