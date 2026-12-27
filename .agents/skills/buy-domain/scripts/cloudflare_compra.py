import functools
import json
import os
import time
from decimal import Decimal

import cf_domain as cf
import hostinger as h

RECUSAS_CERTAS = (400, 401, 403, 422)
TENTATIVAS = 40
AINDA_ANDANDO = ("pending", "in_progress", "blocked")
ESPERA = float(os.environ.get("COMPRAR_ESPERA", "3"))


def incerta(dominio):
    return """COMPRA: INCERTA. O pedido de %s foi enviado à Cloudflare e não sei se saiu. NÃO repita.
Olhe em dash.cloudflare.com, Domain Registration, e a fatura. Consulta: cf_domain.py status %s
Registro que bloqueia uma segunda compra: %s""" % (dominio, dominio, h.arquivo_da_trava(dominio))


def comprado(dominio):
    return (
        "COMPRA: FEITA. %s está comprado na Cloudflare: não compre de novo. Rodar o mesmo comando é seguro, continua de onde parou."
        % dominio
    )


@functools.lru_cache
def conta():
    return cf.account()


def registro(dominio):
    estado, dados = cf.call("GET", "/accounts/%s/registrar/registrations/%s" % (conta(), dominio))
    if estado not in (200, 404):
        h.parar(7, "a Cloudflare respondeu %s ao consultar o registro de %s" % (estado, dominio))
    return dados.get("result") if estado == 200 else None


def ja_e_nosso(dominio):
    return registro(dominio) is not None


def preco(dominio):
    estado, dados = cf.call("POST", "/accounts/%s/registrar/domain-check" % conta(), {"domains": [dominio]})
    if estado != 200:
        h.parar(7, "a Cloudflare respondeu %s ao pedido de preço: %s" % (estado, json.dumps(dados.get("errors"))))
    item = next(d for d in dados["result"]["domains"] if d["name"] == dominio)
    if not item.get("registrable") or item.get("tier") == "premium":
        h.parar(2, "não dá para registrar pela API da Cloudflare: %s" % (item.get("reason") or item.get("tier")))
    valores = item["pricing"]
    return Decimal(valores["registration_cost"]), valores["currency"], Decimal(valores["renewal_cost"])


def enviar(dominio):
    pedido = {"domain_name": dominio, "years": 1, "auto_renew": False}
    estado, dados = cf.call("POST", "/accounts/%s/registrar/registrations" % conta(), pedido)
    if estado in RECUSAS_CERTAS:
        os.unlink(h.arquivo_da_trava(dominio))
        raise h.Recusada(
            7,
            "a Cloudflare recusou a compra (%s): %s" % (estado, json.dumps(dados.get("errors"))),
            "COMPRA: NÃO SAIU. Nada foi cobrado. Conserte a causa acima e rode de novo.",
        )
    if estado not in (200, 201, 202):
        h.parar(7, "a Cloudflare respondeu %s à compra" % estado)
    return dados["result"]["state"]


def esperar(dominio, situacao):
    for _ in range(TENTATIVAS):
        if situacao not in AINDA_ANDANDO:
            break
        time.sleep(ESPERA)
        dados = cf.call("GET", "/accounts/%s/registrar/registrations/%s/registration-status" % (conta(), dominio))[1]
        situacao = (dados.get("result") or {}).get("state", "in_progress")
    if situacao == "action_required":
        h.parar(7, "a Cloudflare pede uma ação do titular no painel (dash.cloudflare.com) para concluir o registro")
    if situacao != "succeeded":
        h.parar(7, "o registro na Cloudflare parou em %s" % situacao)


def comprar(dominio, valor):
    if not ja_e_nosso(dominio):
        with h.momento(h.antes, dominio):
            if preco(dominio)[0] != valor:
                h.parar(4, "o preço da Cloudflare mudou agora; rode de novo")
            h.travar(dominio, {"id": "cloudflare"})
        with h.momento(incerta, dominio):
            esperar(dominio, enviar(dominio))
    with h.momento(comprado, dominio):
        ficha = registro(dominio) or {}
        if h.por_fechar(dominio) and ficha.get("auto_renew") is not False:
            h.parar(7, "a renovação automática não aparece desligada; desligue em dash.cloudflare.com")
