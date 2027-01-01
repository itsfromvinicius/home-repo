import base64
import hashlib
import json
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

from scripts.fabrica import divisao, estado
from scripts.fabrica.sintese_mapa import robo

CADASTRO = Path(__file__).with_name("passkey_do_dono.json")
PEDIDO = re.compile(r"^<!-- pedido-de-assinatura:([a-f0-9]{64}) -->")
SIM = "<!-- sim-assinado -->\n"
PRESENTE_E_VERIFICADO = 0x01 | 0x04


def comentario_do_pedido(sorteio=None):
    return f"<!-- pedido-de-assinatura:{sorteio or secrets.token_hex(32)} -->\nAguarda o sim assinado do dono."


def cifrar(dados):
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def decifrar(texto):
    return base64.b64decode(texto + "=" * (-len(texto) % 4), altchars=b"-_", validate=True)


def desafio(repo, numero, versao, sorteio):
    return cifrar(hashlib.sha256(json.dumps([repo, numero, versao, sorteio]).encode()).digest())


def assinatura_bate(publica, assinado, assinatura):
    with tempfile.TemporaryDirectory() as pasta:
        chave, firma = Path(pasta, "chave.der"), Path(pasta, "firma.der")
        chave.write_bytes(publica)
        firma.write_bytes(assinatura)
        comando = ["openssl", "dgst", "-sha256", "-keyform", "DER", "-verify", str(chave), "-signature", str(firma)]
        return subprocess.run(comando, input=assinado, capture_output=True).returncode == 0


def toque_no_site(autenticador, rp_id):
    if len(autenticador) < 37 or autenticador[:32] != hashlib.sha256(rp_id.encode()).digest():
        return False
    return autenticador[32] & PRESENTE_E_VERIFICADO == PRESENTE_E_VERIFICADO


def pedido_assinado(cliente, esperado, origem):
    return (
        cliente.get("type") == "webauthn.get"
        and cliente.get("challenge") == esperado
        and cliente.get("origin") == origem
        and cliente.get("crossOrigin") is not True
    )


def conferida(recibo, esperado, passkey):
    try:
        publica = base64.b64decode(passkey["chaves"][recibo["id"]], validate=True)
        texto = decifrar(recibo["clientDataJSON"])
        autenticador = decifrar(recibo["authenticatorData"])
        assinatura = decifrar(recibo["signature"])
        if not pedido_assinado(json.loads(texto), esperado, passkey["origem"]):
            return False
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return False
    if not toque_no_site(autenticador, passkey["rpId"]):
        return False
    return assinatura_bate(publica, autenticador + hashlib.sha256(texto).digest(), assinatura)


def pedido_vigente(comentarios):
    pedidos = [(c, marca[1]) for c in comentarios if robo(c) and (marca := PEDIDO.match(c["body"]))]
    if not pedidos:
        return None
    comentario, sorteio = pedidos[-1]
    return sorteio if comentario["created_at"] == comentario.get("updated_at") else None


def recibos(comentarios):
    for c in comentarios:
        corpo = c["body"].replace("\r\n", "\n")
        if corpo.startswith(SIM):
            try:
                yield json.loads(corpo.removeprefix(SIM))
            except (ValueError, RecursionError):
                continue


def assinada(cliente, numero, passkey=None):
    passkey = passkey or json.loads(CADASTRO.read_text(encoding="utf-8"))
    rota = f"issues/{numero}"
    comentarios = cliente.todas(rota + "/comments")
    sorteio = pedido_vigente(comentarios)
    if not sorteio or not passkey["chaves"]:
        return None
    versao = divisao.versao(cliente.pedir("GET", rota))
    esperado = desafio(cliente.repositorio, numero, versao, sorteio)
    return versao if any(conferida(recibo, esperado, passkey) for recibo in recibos(comentarios)) else None


def por_comecar(tarefa, numero):
    marca = divisao.FATIA.search(tarefa.get("body") or "")
    if not marca or int(marca[1]) != numero or tarefa["state"] != "open":
        return False
    return not estado.ESTADOS & {etiqueta["name"] for etiqueta in tarefa.get("labels") or []}


def da_versao(tarefa, versao):
    return divisao.FATIA.search(tarefa["body"])[2] == versao


def iniciaveis(cliente, numero, passkey=None):
    versao = assinada(cliente, numero, passkey)
    if not versao:
        return []
    return [
        tarefa["number"]
        for tarefa in cliente.todas(f"issues/{numero}/sub_issues")
        if por_comecar(tarefa, numero)
        and da_versao(tarefa, versao)
        and divisao.livre(cliente, tarefa["body"], tarefa["number"])
    ]
