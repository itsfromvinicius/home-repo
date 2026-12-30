import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone

from . import (
    dono,
    fila,
    ideias,
    ideias_hoje,
    rascunho_ideia,
)

AUTORIZACAO = "avaliar-fio.json"
FINALIDADE = "avaliar"
DIGESTO = "MEUS_POSTS_FIO_SHA256"
CAMINHO = re.compile(r"[a-z0-9-]+/r[0-9]+/formatos37/[a-z0-9-]+\.json")


def _bytes(pasta, nome):
    caminho = pasta / nome
    if caminho.resolve(strict=True) != caminho or not caminho.is_file():
        raise ValueError
    return caminho.read_bytes()


def _unico(pares):
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError
    return objeto


def _parte(item):
    if set(item) != {"blocos", "pt"}:
        raise ValueError
    original, traducao = item["blocos"], item["pt"]
    if (
        not isinstance(original, list)
        or not isinstance(traducao, list)
        or not original
        or len(original) != len(traducao)
    ):
        raise ValueError
    if not all(isinstance(t, str) and t.strip() for t in original + traducao):
        raise ValueError
    return {"blocos": original, "pt": traducao}


def _fio(pasta, esperado):
    permissao = _bytes(pasta, AUTORIZACAO)
    dados = json.loads(permissao, object_pairs_hook=_unico)
    nome = dados["arquivo"]
    if not CAMINHO.fullmatch(nome) or dados != {
        "arquivo": nome,
        "sha256": esperado,
        "finalidade": FINALIDADE,
    }:
        raise ValueError
    bruto = _bytes(pasta, nome)
    if hashlib.sha256(bruto).hexdigest() != esperado:
        raise ValueError
    objeto = json.loads(bruto, object_pairs_hook=_unico)
    if set(objeto) != {"partes"} or not isinstance(objeto["partes"], list) or len(objeto["partes"]) != 5:
        raise ValueError
    partes = [_parte(p) for p in objeto["partes"]]
    if _bytes(pasta, AUTORIZACAO) != permissao:
        raise ValueError
    return {"partes": partes}


DECISOES = ("aprovar", "recusar", "desfazer")
REGISTRO = logging.getLogger(__name__)
REGISTRO.setLevel(logging.INFO)
REGISTRO.addHandler(logging.StreamHandler())
REGISTRO.propagate = False


def _pedido(pagina):
    tamanho = int(pagina.headers["Content-Length"])
    if not 0 < tamanho <= 1024:
        raise ValueError("pedido inválido")
    pedido = json.loads(pagina.rfile.read(tamanho))
    if not isinstance(pedido, dict):
        raise ValueError("pedido inválido")
    return pedido


def _despachar(pasta, pedido):
    acao = pedido.get("acao")
    if acao in DECISOES:
        return ideias.decidir(pasta, pedido)
    if acao in ("hoje", "mais"):
        return ideias_hoje.consultar(pasta, pedido)
    if acao == "preparar":
        return rascunho_ideia.preparar(pasta, pedido.get("id"), pedido.get("repetir"))
    if acao == "publicadas":
        return ideias_hoje.publicadas(pasta, pedido)
    if acao in ("listar", "abrir", "aprovadas"):
        return ideias.consultar(pasta, pedido)
    raise ValueError("ação inválida")


def _resultado(pagina, acao, status, dados):
    if acao in DECISOES:
        hora = datetime.now(timezone.utc).isoformat(timespec="seconds")
        REGISTRO.info("outras-ideias decisao=%s status=%d hora=%s", acao, status, hora)
    return pagina._json(status, dados)


def _caixa(pagina, pasta, permitido):
    acao = None
    try:
        pedido = _pedido(pagina)
        acao = pedido.get("acao")
        if permitido:
            dados = _despachar(pasta, pedido)
    except rascunho_ideia.FalhaPreparo as erro:
        return _resultado(pagina, acao, 409, {"falha": erro.dados})
    except (ValueError, TypeError, OSError):
        if permitido:
            return _resultado(pagina, acao, 409, {"erro": "Ideia ou pedido indisponível."})
    if not permitido:
        return _resultado(pagina, acao, 403, {"erro": "Acesso restrito."})
    return _resultado(pagina, acao, 200, dados)


def ler(pagina):
    servidor = pagina.server
    permitido = servidor.real and servidor.pasta == fila.PASTA and dono.e_o_dono(pagina)
    if pagina.headers.get("Content-Length", "0") != "0":
        return _caixa(pagina, servidor.pasta, permitido)
    if not permitido:
        return pagina._json(403, {"erro": "Acesso restrito."})
    try:
        esperado = os.environ.get(DIGESTO, "")
        if not re.fullmatch("[a-f0-9]{64}", esperado):
            raise ValueError
        dados = _fio(servidor.pasta.resolve(strict=True), esperado)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return pagina._json(404, {"erro": "Nenhum fio disponível."})
    return pagina._json(200, dados)
