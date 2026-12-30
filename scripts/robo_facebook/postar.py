import hashlib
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
from scripts.robo_facebook import chrome, pedido, tela

RAIZ = Path(__file__).resolve().parents[2]
CASA = Path.home() / "video-dados" / "robo-facebook"
SITE = "https://www.facebook.com"
PARAR, PARADO = "PARAR", "PARADO"
PRAZO_DA_ESPERA_S = 20 * 60
UNIDADES = Path.home() / ".config/systemd/user"


def avisar(recado):
    crew = str(Path.home() / "home-repo/scripts/crew.py")
    comando = [sys.executable, crew, "tell", "chief", recado, "--urgente"]
    try:
        chegou = subprocess.run(comando, timeout=60, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        chegou = False
    if not chegou:
        sys.stderr.write("o aviso ao chief não saiu\n")


@dataclass
class Robo:
    casa: Path = CASA
    navegador: Callable = chrome.navegador
    base: str = SITE
    avisar: Callable = avisar
    tela: object = tela
    unidades: Path = UNIDADES


def _conta(casa):
    arquivo = casa / "conta.json"
    if not arquivo.is_file():
        raise pedido.Recusado("falta conta.json com o nome e o perfil que o robô pode usar")
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    if not dados.get("nome") or not dados.get("perfil"):
        raise pedido.Recusado("conta.json precisa de nome e perfil")
    return dados


def _parado(casa):
    return next((nome for nome in (PARAR, PARADO) if (casa / nome).exists()), "")


def _marca_do_texto(texto):
    return hashlib.sha256(" ".join(texto.split()).encode()).hexdigest()


def marca_do_envio(registro):
    dados = [registro[k] for k in ("nome", "selo", "perfil", "link", "quando")]
    return hashlib.sha256(json.dumps(dados).encode()).hexdigest()


def _tentativas(casa):
    return [json.loads(a.read_text(encoding="utf-8")) for a in sorted((casa / "tentativas").glob("*.json"))]


def _reservar(robo, nome, aprovado):
    parado = _parado(robo.casa)
    if parado:
        raise pedido.Recusado(f"o robô está parado: há {parado} em {robo.casa}")
    post = pedido.ler(robo.casa, nome)
    if pedido.selo(post) != aprovado:
        raise pedido.Recusado("o texto, o público ou os anexos mudaram depois de aprovados")
    marca = _marca_do_texto(post.texto)
    if any(t["nome"] == nome or t["texto"] == marca for t in _tentativas(robo.casa)):
        raise pedido.Recusado("já houve uma tentativa deste post: olhar o perfil, não repetir")
    registro = {
        "nome": nome,
        "texto": marca,
        "selo": aprovado,
        "quando": datetime.now().astimezone().isoformat(timespec="seconds"),
        "estado": "tentando",
    }
    arquivo = robo.casa / "tentativas" / f"{nome}.json"
    guarda.trocar(arquivo, json.dumps(registro))
    return post, arquivo, registro


def _bloqueou(robo, pagina, erro):
    aviso = str(erro) if isinstance(erro, tela.Bloqueio) else ""
    if not aviso:
        try:
            robo.tela.sem_aviso(pagina)
        except tela.Bloqueio as visto:
            aviso = str(visto)
        except Exception:
            traceback.print_exc()
    if aviso:
        guarda.trocar(robo.casa / PARADO, aviso)
    return aviso


def _na_pagina(robo, pagina, post, feito):
    conta = _conta(robo.casa)
    prints = guarda.pasta_privada(robo.casa / "prints" / f"{datetime.now():%Y%m%d-%H%M%S}-{post.nome}")
    try:
        robo.tela.abrir(pagina, robo.base, post, conta)
        robo.tela.montar(pagina, post)
        robo.tela.conferir(pagina, post, conta)
        pagina.screenshot(path=prints / "1-antes.png")
        if not feito["clicar"]:
            return
        if _parado(robo.casa):
            raise tela.TelaDiferente("o botão de parar foi ligado")
        feito["clicou"] = True
        robo.tela.clicar(pagina)
        feito["link"] = robo.tela.confirmar(pagina, robo.base, post, conta)
        robo.tela.abrir_o_post(pagina, feito["link"], prints / "2-no-ar.png")
        robo.tela.provar(pagina, post, conta)
        feito["perfil"] = conta["perfil"]
        feito["print"] = str(prints / "2-no-ar.png")
    except Exception as erro:
        feito["motivo"] = _bloqueou(robo, pagina, erro)
        raise


def _rodar(robo, post, clicar):
    feito = {"clicar": clicar, "clicou": False, "link": "", "print": "", "motivo": "", "espera": False}
    try:
        with robo.navegador(tela.ESPERA_MS) as pagina:
            _na_pagina(robo, pagina, post, feito)
    except chrome.SemVez as erro:
        feito.update(motivo=str(erro), espera=True)
    except Exception as erro:
        traceback.print_exc()
        sabido = isinstance(erro, (tela.Bloqueio, tela.TelaDiferente, pedido.Recusado))
        feito["motivo"] = feito["motivo"] or (
            str(erro) if sabido else f"a tela não respondeu como esperado ({type(erro).__name__})"
        )
    return feito


def _veredito(feito):
    if feito["clicou"]:
        if feito["print"]:
            return f"SAIU: {feito['link']} (print: {feito['print']})"
        return f"NÃO SEI: cliquei e não confirmei ({feito['motivo']}). Link: {feito['link'] or 'nenhum'}. Não repetir"
    if feito["espera"]:
        return f"ESPERA: {feito['motivo']}"
    return f"NÃO SAIU: {feito['motivo']}"


def _uma_vez(robo, nome, aprovado):
    with guarda.tranca(robo.casa):
        try:
            post, arquivo, registro = _reservar(robo, nome, aprovado)
        except pedido.Recusado as erro:
            return f"RECUSADO: {erro}"
        feito = _rodar(robo, post, clicar=True)
        fim = _veredito(feito)
        if feito["clicou"]:
            registro.update(estado=fim.split(":")[0], link=feito["link"], perfil=feito.get("perfil"))
            if feito["print"]:
                registro["envio"] = marca_do_envio(registro)
            guarda.trocar(arquivo, json.dumps(registro))
        else:
            arquivo.unlink()
        return fim


def enviar(robo, nome, aprovado, prazo=0):
    fim = time.monotonic() + prazo
    dito = _uma_vez(robo, nome, aprovado)
    while dito.startswith("ESPERA:") and time.monotonic() < fim:
        time.sleep(30)
        dito = _uma_vez(robo, nome, aprovado)
    if not dito.startswith("SAIU:"):
        robo.avisar(f"Robô do Facebook, post {nome}: {dito}")
    return dito


def ensaiar(robo, nome):
    with guarda.tranca(robo.casa):
        parado = _parado(robo.casa)
        if parado:
            return f"RECUSADO: o robô está parado: há {parado}"
        feito = _rodar(robo, pedido.ler(robo.casa, nome), clicar=False)
    return _veredito(feito) if feito["motivo"] else "ENSAIO: montado e conferido, sem clicar"
