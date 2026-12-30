import json
import time

import cf_domain as cf
import cloudflare_compra as cloudflare
import hostinger as h

VEZES, PAUSA = 600, cloudflare.ESPERA
ENDERECOS = ("A", "AAAA", "CNAME")


def feito(estado, dados, acao):
    if estado != 200 or not dados.get("success"):
        h.parar(7, "a Cloudflare não %s (%s): %s" % (acao, estado, json.dumps(dados.get("errors"))))
    return dados.get("result")


def achar(dominio):
    estado, dados = cf.call("GET", "/zones?name=" + dominio)
    achadas = dados.get("result") if estado == 200 else None
    return achadas[0] if achadas else None


def garantir(dominio, comprado_na_cloudflare):
    for _ in range(cloudflare.TENTATIVAS if comprado_na_cloudflare else 1):
        zona = achar(dominio)
        if zona:
            return zona
        time.sleep(PAUSA)
    if comprado_na_cloudflare:
        h.parar(7, "a zona de DNS de %s ainda não apareceu na Cloudflare; rode de novo" % dominio)
    pedido = {"name": dominio, "account": {"id": cf.account()}, "type": "full"}
    return feito(*cf.call("POST", "/zones", pedido), "criou a zona de DNS")


def registrar_nome(base, nome, ip, novo):
    achados = feito(*cf.call("GET", "%s?name=%s" % (base, nome)), "listou o DNS")
    atuais = [r for r in achados if r["type"] in ENDERECOS]
    nosso = next((r for r in atuais if r["type"] == "A" and r["content"] == ip), None)
    outros = [r for r in atuais if r is not nosso]
    if outros and not novo:
        h.parar(7, "o DNS de %s já tem registros que eu não troco sozinho: %s" % (nome, json.dumps(outros)))
    for registro in outros:
        feito(*cf.call("DELETE", "%s/%s" % (base, registro["id"])), "apagou o registro de estacionamento")
    if nosso and nosso.get("proxied"):
        return
    corpo = {"type": "A", "name": nome, "content": ip, "proxied": True, "ttl": 1}
    resposta = cf.call("PUT", "%s/%s" % (base, nosso["id"]), corpo) if nosso else cf.call("POST", base, corpo)
    feito(*resposta, "gravou o DNS de %s" % nome)


def servidores_na_hostinger(dominio):
    atuais = h.ler("/api/domains/v1/portfolio/" + dominio).get("name_servers") or {}
    return sorted(str(v).lower().rstrip(".") for v in atuais.values() if v)


def nada_se_perde(dominio):
    zona = h.ler("/api/dns/v1/zones/" + dominio)
    perderia = [
        "%s %s %s" % (z["name"], z["type"], r["content"])
        for z in zona
        if z["type"] not in ("NS", "SOA", "CAA")
        for r in z["records"]
    ]
    if perderia:
        h.parar(
            7,
            "não troquei os nameservers: estes registros deixariam de valer: %s. Leve-os para a zona na Cloudflare, apague na Hostinger e rode de novo."
            % "; ".join(perderia),
        )


def trocar_nameservers(dominio, novos, novo):
    queridos = sorted(n.lower().rstrip(".") for n in novos)
    if servidores_na_hostinger(dominio) == queridos:
        return
    if not novo:
        nada_se_perde(dominio)
    estado, _ = h.chamar(
        "PUT", "/api/domains/v1/portfolio/%s/nameservers" % dominio, {"ns1": novos[0], "ns2": novos[1]}
    )
    if estado != 200:
        h.parar(7, "a Hostinger respondeu %s à troca de nameservers" % estado)
    lidos = servidores_na_hostinger(dominio)
    if lidos != queridos:
        h.parar(7, "a Hostinger mostra os nameservers %s, e não %s; rode de novo" % (lidos, queridos))


def esperar_ativa(dominio, zona):
    if zona.get("status") == "active":
        return
    cf.call("PUT", "/zones/%s/activation_check" % zona["id"])
    for _ in range(VEZES):
        if (achar(dominio) or {}).get("status") == "active":
            return
        time.sleep(PAUSA)
    h.parar(
        3, "a zona de %s ainda não ficou ativa. O domínio está comprado; rode o mesmo comando daqui a pouco." % dominio
    )


def estrito(dominio):
    zona = achar(dominio) or {}
    feito(
        *cf.call("PATCH", "/zones/%s/settings/ssl" % zona.get("id"), {"value": "strict"}),
        "ligou o SSL em Full (strict)",
    )


def apontar(dominio, ip, fornecedor, novo):
    zona = garantir(dominio, fornecedor == "cloudflare")
    base = "/zones/%s/dns_records" % zona["id"]
    for nome in (dominio, "www." + dominio):
        registrar_nome(base, nome, ip, novo)
    if fornecedor == "hostinger":
        trocar_nameservers(dominio, zona["name_servers"], novo)
    esperar_ativa(dominio, zona)
