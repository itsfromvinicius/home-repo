#!/usr/bin/env python3
import ipaddress, json, os, secrets, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chaves  # noqa: E402

USO = """One-use page on the tailnet where the owner pastes the Hostinger and Cloudflare keys: ligar.py [--host IP] [--porta N] [--horas H]

Prints one line with the link (host defaults to this machine's tailnet IP, port 8492, 24 h by default, the page states the real time). It only listens on a tailnet or loopback address.
One field per key still missing; either may come first. Each key is tested with read-only calls, saved once (mode 600) and never shown. The page shuts down when none is missing,
after five refused keys or at the deadline. Nothing is bought.
"""

PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Entregar as chaves dos domínios</title>
<style>body{font:18px/1.45 system-ui,sans-serif;margin:0;background:#f4f6f8;color:#14202b}main{max-width:620px;margin:0 auto;padding:18px}
section{background:#fff;border-radius:12px;padding:16px 18px;margin:0 0 14px;box-shadow:0 1px 3px #0002}h1{font-size:26px;margin:6px 0 14px}h2{font-size:20px;margin:0 0 8px}
ol{padding-left:22px;margin:6px 0}li{margin:6px 0}a.b,button{display:block;width:100%;box-sizing:border-box;text-align:center;font:inherit;font-weight:600;padding:14px;border-radius:10px;border:0;background:#5b3df5;color:#fff;text-decoration:none;margin:10px 0}
input{display:block;width:100%;box-sizing:border-box;font:inherit;padding:12px;border:2px solid #9aa7b4;border-radius:10px}button:disabled{opacity:.5}
#r{margin-top:10px}.ok{background:#e3f6e8;border:2px solid #1e9e45;color:#0b5a25;border-radius:10px;padding:12px}.erro{background:#fdeaea;border:2px solid #c0392b;color:#7a1c12;border-radius:10px;padding:12px}.aviso{background:#fff4dd;border:2px solid #d99a00;border-radius:10px;padding:12px;margin-top:8px}</style>
<main><h1>Chaves para comprar domínios</h1>
<section><p>Página temporária, só sua. Cole aqui as chaves que o assistente usa para comprar e configurar domínios nas suas contas. Esta página vale __VALE__ e se desliga quando tiver as duas. Pode entregar uma agora e a outra depois.</p>
<p>O cartão fica guardado só na Hostinger e na Cloudflare. Nada é comprado sem o seu sim, com o preço na tela.</p></section>
<form id="f" autocomplete="off">
<section data-chave="hostinger"><h2>Hostinger</h2><a class="b" href="https://hpanel.hostinger.com/profile/api" target="_blank" rel="noopener noreferrer">Abrir a Hostinger (chave de API)</a>
<p>Crie uma chave, copie e cole abaixo.</p><input type="password" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Chave da Hostinger"></section>
<section data-chave="cloudflare"><h2>Cloudflare</h2><a class="b" href="https://dash.cloudflare.com/profile/api-tokens" target="_blank" rel="noopener noreferrer">Abrir a Cloudflare (chaves)</a>
<p>Crie uma chave de usuário com estas permissões: Registrar Domains (Admin), Zone (Edit), DNS (Edit), Zone Settings (Edit) e Billing (Read). Copie e cole abaixo.</p><input type="password" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Chave da Cloudflare"></section>
<button id="b" type="submit">Entregar</button></form><div id="r" role="status"></div></main>
<script>
const f=document.getElementById('f'),b=document.getElementById('b'),r=document.getElementById('r');
const nomes={hostinger:'Hostinger',cloudflare:'Cloudflare'};
const secao=n=>f.querySelector('[data-chave="'+n+'"]');
function mostrar(faltam){for(const n in nomes)secao(n).hidden=!faltam.includes(n)}
function linha(classe,texto){const p=document.createElement('p');p.className=classe;p.textContent=texto;r.append(p)}
mostrar(__FALTAM__);
f.addEventListener('submit',async e=>{e.preventDefault();b.disabled=true;r.textContent='Testando...';
const corpo={};for(const n in nomes)corpo[n]=secao(n).querySelector('input').value;let d;
try{const x=await fetch('/__CAMINHO__/ligar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(corpo),credentials:'omit',cache:'no-store',redirect:'error'});d=await x.json()}catch(_){d=null}
b.disabled=false;r.textContent='';
if(!d){linha('erro','Não consegui falar com o servidor. A página pode já ter fechado.');return}
for(const n in d.chaves){const c=d.chaves[n];if(c.ok){secao(n).querySelector('input').value='';linha('ok',nomes[n]+': guardada.'+(c.pagamento===false?' Falta um cartão salvo na conta.':''))}else linha('erro',nomes[n]+': '+c.erro)}
mostrar(d.faltam);
if(!d.faltam.length){f.hidden=true;linha('ok','Pronto, as duas estão guardadas.')}
else if(d.fechou){f.hidden=true;linha('erro','Esta página fechou; peça outro link.')}});
</script></html>"""


class Pedido(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def responder(self, codigo, corpo, tipo="application/json"):
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode()
        self.send_response(codigo)
        for nome, valor in (
            ("Content-Type", tipo + "; charset=utf-8"),
            ("Content-Length", str(len(dados))),
            ("Cache-Control", "no-store"),
            ("Referrer-Policy", "no-referrer"),
            (
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; base-uri 'none'",
            ),
            ("X-Frame-Options", "DENY"),
        ):
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(dados)

    def valido(self, rota):
        return (
            not self.server.fechado
            and self.path == "/%s%s" % (self.server.caminho, rota)
            and time.time() < self.server.prazo
        )

    def mesma_origem(self):
        return (
            self.headers.get("Origin") == "http://" + (self.headers.get("Host") or "?")
            and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
        )

    def do_GET(self):
        if not self.valido(""):
            return self.responder(404, b"", "text/plain")
        pagina = (
            PAGINA.replace("__CAMINHO__", self.server.caminho)
            .replace("__VALE__", self.server.vale)
            .replace("__FALTAM__", json.dumps(sorted(self.server.faltam)))
        )
        self.responder(200, pagina.encode(), "text/html")

    def do_POST(self):
        if not self.valido("/ligar"):
            return self.responder(404, {"ok": False})
        if not self.mesma_origem():
            return self.responder(403, {"ok": False, "erro": "Origem não permitida."})
        try:
            corpo = json.loads(self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 2000))))
            coladas = {nome: str(corpo.get(nome) or "").strip() for nome in chaves.ARQUIVOS}
        except (ValueError, AttributeError):
            coladas = {}
        self.server.ligar(self, {nome: texto for nome, texto in coladas.items() if texto})


def que_faltam():
    return {nome for nome, (caminho, _) in chaves.ARQUIVOS.items() if not os.path.lexists(caminho)}


class Servidor(ThreadingHTTPServer):
    def __init__(self, endereco, prazo):
        super().__init__(endereco, Pedido)
        self.caminho, self.prazo, self.erros, self.trava = (
            secrets.token_urlsafe(16),
            time.time() + prazo,
            0,
            threading.Lock(),
        )
        self.vale, self.faltam, self.fechado = por_extenso(prazo), que_faltam(), False

    def handle_error(self, *args):
        pass

    def ligar(self, pedido, coladas):
        with self.trava:
            if self.fechado:
                return pedido.responder(404, {"ok": False})
            try:
                self.guardar(pedido, coladas)
            finally:
                if not self.faltam or self.erros >= 5:
                    self.fechado = True
                    threading.Thread(target=self.shutdown, daemon=True).start()

    def guardar(self, pedido, coladas):
        resultados = {}
        for nome in sorted(self.faltam & coladas.keys()):
            resultados[nome] = chaves.testar_e_gravar(nome, coladas[nome])
            self.erros += bool(resultados[nome].get("recusada"))
            if resultados[nome]["ok"]:
                self.faltam.discard(nome)
        ok = bool(resultados) and all(r["ok"] for r in resultados.values())
        pedido.responder(
            200,
            {
                "ok": ok,
                "chaves": resultados,
                "faltam": sorted(self.faltam),
                "fechou": not self.faltam or self.erros >= 5,
            },
        )


def por_extenso(segundos):
    horas = segundos / 3600
    if horas >= 1:
        return "%g hora%s" % (round(horas, 1), "" if round(horas, 1) == 1 else "s")
    return "%d minutos" % max(1, round(segundos / 60))


def opcao(args, nome, padrao):
    return args[args.index(nome) + 1] if nome in args else padrao


def enderecos_da_tailnet():
    try:
        return subprocess.run(["tailscale", "ip"], capture_output=True, text=True).stdout.split()
    except OSError:
        return []


def da_tailnet(host):
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
    return local or host in enderecos_da_tailnet()


def main(args):
    if "-h" in args or "--help" in args:
        return print(USO)
    host = opcao(args, "--host", None) or next(iter(enderecos_da_tailnet()), "")
    if not da_tailnet(host):
        sys.exit(
            "--host must be this machine's tailnet or loopback address: this page takes keys and must not face the internet"
        )
    if not que_faltam():
        return print("both keys are already saved; nothing to open")
    servidor = Servidor((host, int(opcao(args, "--porta", "8492"))), float(opcao(args, "--horas", "24")) * 3600)
    threading.Timer(servidor.prazo - time.time(), servidor.shutdown).start()
    print("http://%s:%d/%s" % (host, servidor.server_port, servidor.caminho), flush=True)
    servidor.serve_forever()
    print("closed", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1:])
