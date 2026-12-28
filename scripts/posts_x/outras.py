import hashlib
import json
import os
import re

from . import (
    dono,
    fila,
    ideias,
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


def _caixa(pagina, pasta):
    try:
        tamanho = int(pagina.headers["Content-Length"])
        if not 0 < tamanho <= 1024:
            raise ValueError("pedido inválido")
        pedido = json.loads(pagina.rfile.read(tamanho))
        if not isinstance(pedido, dict):
            raise TypeError("pedido inválido")
        acao = pedido.get("acao")
        if acao in ("aprovar", "recusar", "desfazer"):
            dados = ideias.decidir(pasta, pedido)
        elif acao in ("listar", "abrir"):
            dados = ideias.consultar(pasta, pedido)
        else:
            raise ValueError("ação inválida")
    except (ValueError, TypeError, OSError):
        return pagina._json(409, {"erro": "Ideia ou pedido indisponível."})
    return pagina._json(200, dados)


def ler(pagina):
    servidor = pagina.server
    if not servidor.real or servidor.pasta != fila.PASTA or not dono.e_o_dono(pagina):
        return pagina._json(403, {"erro": "Acesso restrito."})
    if pagina.headers.get("Content-Length", "0") != "0":
        return _caixa(pagina, servidor.pasta)
    try:
        esperado = os.environ.get(DIGESTO, "")
        if not re.fullmatch("[a-f0-9]{64}", esperado):
            raise ValueError
        dados = _fio(servidor.pasta.resolve(strict=True), esperado)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return pagina._json(404, {"erro": "Nenhum fio disponível."})
    return pagina._json(200, dados)
