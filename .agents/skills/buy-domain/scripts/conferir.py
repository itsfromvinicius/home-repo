import re
import secrets

import cf_domain as cf
import hostinger as h

SUFIXOS = ("com", "shop", "net", "app", "dev")
CAMPOS_DE_VALOR = ("price", "currency")


def primeira(corpo):
    lista = corpo.get("data", corpo.get("result", [])) if isinstance(corpo, dict) else corpo
    return lista if isinstance(lista, list) else []


def campos(itens):
    return ", ".join(sorted(itens[0])) if itens and isinstance(itens[0], dict) else "nenhum item"


def cf_ler(caminho, corpo=None):
    estado, dados = cf.call("GET" if corpo is None else "POST", caminho, corpo)
    if estado != 200:
        h.parar(7, "a Cloudflare respondeu %s a %s" % (estado, caminho.split("?")[0].rsplit("/", 1)[-1]))
    return dados


def contas_cloudflare(_):
    achadas = primeira(cf_ler("/accounts?per_page=1"))
    yield "contas visíveis para a chave: %d; campos: %s" % (len(achadas), campos(achadas))


def cloudflare_vende(_):
    nomes = ["conferencia-%s.%s" % (secrets.token_hex(8), s) for s in SUFIXOS]
    itens = cf_ler("/accounts/%s/registrar/domain-check" % cf.account(), {"domains": nomes})["result"]["domains"]
    for item in itens:
        preco = item.get("pricing") or {}
        yield ".%s: registrável=%s motivo=%s faixa=%s primeiro ano=%s renovação=%s %s" % (
            item["name"].split(".", 1)[1],
            item.get("registrable"),
            item.get("reason"),
            item.get("tier"),
            preco.get("registration_cost"),
            preco.get("renewal_cost"),
            preco.get("currency"),
        )
    yield "campos: %s" % campos(itens)


def cloudflare_cartao(_):
    perfil = cf_ler("/accounts/%s/billing/profile" % cf.account()).get("result") or {}
    yield "perfil de cobrança: %s; campos: %s" % ("existe" if perfil else "vazio", ", ".join(sorted(perfil)))


def portfolio(dominio):
    itens = primeira(h.ler("/api/domains/v1/portfolio"))
    yield "o nome pedido está na conta: %s" % any(d.get("domain") == dominio for d in itens)
    yield "campos: %s" % campos(itens)


def disponibilidade(_):
    nome = "conferencia-%s" % secrets.token_hex(8)
    estado, itens = h.chamar("POST", "/api/domains/v1/availability", {"domain": nome, "tlds": list(SUFIXOS)})
    yield "resposta %s; campos: %s" % (estado, campos(primeira(itens)))


def assinaturas(_):
    itens = primeira(h.ler("/api/billing/v1/subscriptions"))
    for item in itens:
        nome = str(item.get("name", "")).lower()
        if "." in nome:
            valores = " ".join("%s=%s" % (c, item[c]) for c in sorted(item) if any(p in c for p in CAMPOS_DE_VALOR))
            yield "assinatura .%s: %s" % (nome.rsplit(".", 1)[1], valores)
    yield "campos: %s" % campos(itens)


def catalogo(_):
    itens = primeira(h.ler("/api/billing/v1/catalog?category=DOMAIN"))
    for sufixo in SUFIXOS:
        este = re.compile(r"(?<![a-z0-9.-])\.%s(?![a-z0-9.-])" % sufixo)
        do_sufixo = [i for i in itens if este.search(str(i.get("name", "")).lower())]
        precos = [
            p
            for i in do_sufixo
            for p in i.get("prices", [])
            if p.get("period") == 1 and str(p.get("period_unit", "")).lower().startswith("year")
        ]
        yield ".%s: itens=%d preços de 1 ano=%s" % (
            sufixo,
            len(do_sufixo),
            ["%s %s (renova %s)" % (p.get("currency"), p.get("first_period_price"), p.get("price")) for p in precos],
        )
    yield "campos: %s" % campos(itens)


def cartoes(_):
    itens = primeira(h.ler("/api/billing/v1/payment-methods"))
    validos = [c for c in itens if not c.get("is_expired") and not c.get("is_suspended")]
    yield "cartões válidos: %d; campos: %s" % (len(validos), campos(itens))


def contatos(_):
    itens = primeira(h.ler("/api/domains/v1/whois"))
    yield "perfis por final: %s; campos: %s" % (sorted(str(i.get("tld") or "qualquer") for i in itens), campos(itens))


LEITURAS = (
    ("cloudflare conta", contas_cloudflare),
    ("cloudflare venda", cloudflare_vende),
    ("cloudflare cartão", cloudflare_cartao),
    ("hostinger domínios", portfolio),
    ("hostinger disponibilidade", disponibilidade),
    ("hostinger assinaturas", assinaturas),
    ("hostinger catálogo", catalogo),
    ("hostinger cartão", cartoes),
    ("hostinger contato", contatos),
)


def conferir(dominio, dizer):
    falhas = 0
    for titulo, leitura in LEITURAS:
        try:
            for linha in leitura(dominio):
                dizer(titulo, linha)
        except h.Parada as parada:
            falhas += 1
            dizer(titulo, "não li: %s" % parada)
        except (Exception, SystemExit) as erro:
            falhas += 1
            dizer(titulo, "não li (%s)" % type(erro).__name__)
    return 7 if falhas else 0
