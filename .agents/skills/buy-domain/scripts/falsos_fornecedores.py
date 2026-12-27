import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

D = "ex.localhost"
CONTA = "/cf/accounts/c1/registrar/"
CATALOGO = {"category": "DOMAIN", "name": ".localhost domain"}
NAMESERVERS = ["ana.ns.invalid", "bob.ns.invalid"]


class Loja:
    def __init__(self, **opcoes):
        self.opcoes = dict(
            {
                "hostinger": 1999,
                "cloudflare": "8.00",
                "dolar": "5.00",
                "livre": True,
                "resposta_cf": 201,
                "estado_cf": "succeeded",
            },
            **opcoes,
        )
        self.chamadas, self.nossos, self.renova, self.dns, self.zona = [], set(), True, [], []
        self.ssl, self.zona_cf, self.servidores = None, False, ["park1.invalid", "park2.invalid"]

    def compras(self):
        return [
            c[1]
            for c in self.chamadas
            if c[0] == "POST" and c[1] in ("/api/domains/v1/portfolio", CONTA + "registrations")
        ]

    def responder(self, metodo, caminho, corpo):
        if caminho == "/cambio":
            return 200, {"USDBRL": {"ask": self.opcoes["dolar"]}}
        if caminho.startswith("/cf") and self.opcoes.get("cf_recusa"):
            return 403, {"success": False, "errors": [{"message": "expired"}]}
        return (
            self.cloudflare(metodo, caminho, corpo)
            if caminho.startswith("/cf")
            else self.hostinger(metodo, caminho, corpo)
        )

    def hostinger(self, metodo, caminho, corpo):
        if self.opcoes.get("hostinger_fora"):
            return 500, {}
        if (metodo, caminho) == ("POST", "/api/domains/v1/portfolio"):
            self.nossos.add("hostinger")
            return self.opcoes.get(
                "resposta_hostinger", (200, {"id": 1, "subscription_id": "s1", "status": "completed"})
            )
        if caminho == "/api/domains/v1/portfolio/%s/nameservers" % D:
            return self.nameservers(corpo)
        if metodo == "DELETE" and "/dns/" in caminho:
            self.zona = [z for z in self.zona if {"name": z["name"], "type": z["type"]} not in corpo["filters"]]
        elif metodo == "DELETE":
            self.renova = False
        if metodo == "PUT" and "/dns/" in caminho:
            self.zona = [z for z in self.zona if z["type"] != "A"] + corpo["zone"]
        preco = {
            "id": "i1",
            "currency": "BRL",
            "price": 9999,
            "first_period_price": self.opcoes["hostinger"],
            "period": 1,
            "period_unit": "year",
        }
        fixas = {
            "/api/domains/v1/portfolio": [{"domain": D}]
            if "hostinger" in self.nossos and not self.opcoes.get("portfolio_atrasado")
            else [],
            "/api/domains/v1/availability": [{"domain": D, "is_available": self.opcoes["livre"]}],
            "/api/billing/v1/catalog": [dict(CATALOGO, prices=[preco])],
            "/api/billing/v1/catalog?category=DOMAIN": [dict(CATALOGO, prices=[preco])],
            "/api/billing/v1/payment-methods": [{"id": 1}],
            "/api/domains/v1/whois": [{"tld": "localhost"}],
            "/api/billing/v1/subscriptions": [{"id": "s1", "name": D, "is_auto_renewed": self.renova}],
            "/api/domains/v1/portfolio/" + D: self.ficha_do_dominio(),
            "/api/dns/v1/zones/" + D: self.zona,
        }
        return 200, fixas.get(caminho, {})

    def cloudflare(self, metodo, caminho, corpo):
        if caminho == CONTA + "registrations":
            return self.comprar_cf(corpo)
        if "/dns_records" in caminho:
            return self.registros_cf(metodo, caminho, corpo)
        if (metodo, caminho) == ("POST", "/cf/zones"):
            self.zona_cf = True
            return 200, {"success": True, "result": self.ficha_da_zona()}
        if (metodo, caminho) == ("PATCH", "/cf/zones/z1/settings/ssl"):
            self.ssl = corpo["value"]
            return 200, {"success": True, "result": corpo}
        if caminho == "/cf/zones/z1/activation_check":
            return 200, {"success": True, "result": {"id": "z1"}}
        if caminho == CONTA + "domain-check" and sum(c[1] == caminho for c in self.chamadas) > 1:
            self.opcoes["cloudflare"] = self.opcoes.get("cloudflare_depois", self.opcoes["cloudflare"])
        nosso = "cloudflare" in self.nossos
        item = {
            "name": D,
            "registrable": self.opcoes["livre"],
            "reason": "domain_unavailable",
            "pricing": {"currency": "USD", "registration_cost": self.opcoes["cloudflare"], "renewal_cost": "9.00"},
        }
        fixas = {
            "/cf/zones?per_page=1": [{"account": {"id": "c1"}}],
            "/cf/accounts?per_page=1": [{"id": "c1"}],
            "/cf/accounts/c1/billing/profile": {"id": "p1"},
            "/cf/zones?name=" + D: [self.ficha_da_zona()] if nosso or self.zona_cf else [],
            CONTA + "domain-check": {"domains": [item]},
            CONTA + "registrations/" + D + "/registration-status": {"state": self.opcoes["estado_cf"]},
        }
        if caminho == CONTA + "registrations/" + D:
            return (
                (200, {"result": {"auto_renew": self.opcoes.get("renova_cf", False)}})
                if nosso
                else (404, {"result": None})
            )
        return 200, {"result": fixas[caminho]}

    def nameservers(self, corpo):
        if not self.opcoes.get("nameserver_nao_pega"):
            self.servidores = [corpo["ns1"], corpo["ns2"]]
        return 200, {}

    def ficha_do_dominio(self):
        return {
            "is_privacy_protected": True,
            "name_servers": {"ns%d" % (i + 1): n for i, n in enumerate(self.servidores)},
        }

    def registros_cf(self, metodo, caminho, corpo):
        if metodo == "GET":
            return 200, {"success": True, "result": [r for r in self.dns if caminho.endswith("?name=" + r["name"])]}
        if self.opcoes.get("dns_estranho"):
            return 200, b"<html>"
        alvo = None if metodo == "POST" else caminho.rsplit("/", 1)[1]
        self.dns = [r for r in self.dns if r["id"] != alvo]
        if metodo == "DELETE":
            return 200, {"success": True, "result": {"id": alvo}}
        registro = dict(corpo, id="r%d" % len(self.chamadas))
        self.dns.append(registro)
        return 200, {"success": True, "result": registro}

    def ficha_da_zona(self):
        estado = self.opcoes.get("zona", "active") if self.zona_cf else "active"
        if "cloudflare" not in self.nossos and self.servidores != NAMESERVERS:
            estado = "pending"
        return {"id": "z1", "status": estado, "name_servers": NAMESERVERS}

    def comprar_cf(self, corpo):
        codigo = self.opcoes["resposta_cf"]
        if codigo in (201, 202):
            self.nossos.add("cloudflare")
        return codigo, {
            "result": {"state": "in_progress" if codigo == 202 else self.opcoes["estado_cf"]},
            "errors": [{"message": "motivo do fornecedor"}],
        }


class Porta(BaseHTTPRequestHandler):
    def atender(self):
        tamanho = int(self.headers.get("Content-Length") or 0)
        corpo = json.loads(self.rfile.read(tamanho)) if tamanho else None
        loja = self.server.loja
        with self.server.vez:
            loja.chamadas.append((self.command, self.path, corpo))
            codigo, resposta = loja.responder(self.command, self.path, corpo)
        bruto = resposta if isinstance(resposta, bytes) else json.dumps(resposta).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = atender

    def log_message(self, *_):
        pass


def abrir(loja):
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Porta)
    servidor.loja, servidor.vez = loja, threading.Lock()
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, "http://127.0.0.1:%d" % servidor.server_port
