#!/usr/bin/env python3
import collections, json, os, re, secrets, shlex, shutil, signal, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from domain_name import check_domain

SUDO = shlex.split(os.environ.get("BUY_SUDO", "sudo"))
NGINX = shlex.split(os.environ.get("BUY_NGINX", "sudo /usr/sbin/nginx"))
CERTBOT = shlex.split(os.environ.get("BUY_CERTBOT", "sudo certbot"))
SITES = os.environ.get("BUY_NGINX_SITES", "/etc/nginx/sites-enabled")
WWW = os.environ.get("BUY_WWW", "/var/www")
LIVE = os.environ.get("BUY_LE_LIVE", "/etc/letsencrypt/live")
HTTP, HTTPS = os.environ.get("BUY_HTTP_PORT", "80"), os.environ.get("BUY_HTTPS_PORT", "443")
OUTROS = os.environ.get("BUY_CHECK_URLS", "https://perpetualminer.com/").split()
RESOLVE = os.environ.get("BUY_RESOLVE", "")
URL = os.environ.get("BUY_URL", "https://%s/")
TAILSCALE = shlex.split(os.environ.get("BUY_TAILSCALE", "tailscale"))
MARCA = "# buy-domain"
Mudanca = collections.namedtuple("Mudanca", "dominio arquivo antes enderecos outros")

USO = """Puts a domain live on this VPS with nginx and Let's Encrypt: vps_site.py <domain> [--site-dir DIR]

Writes /var/www/<domain> (DIR copied, or a placeholder page), an HTTP-only vhost, nginx -t, reload, certbot (webroot), the HTTPS vhost, nginx -t, reload,
then checks the new site and the sites already served. An nginx failure, another site that changes its answer, or a new site without a 200 puts the previous nginx config back and reloads. Rerun is safe: with a certificate already there it goes straight to the HTTPS vhost.
It listens only on the addresses the current nginx config already uses for ports 80 and 443 (read with nginx -T), never on every address, and stops when there is none.
After every reload it checks the sites already served and, with its certificate, the page Tailscale serves on this machine (name read from tailscale status).
Exit codes: 0 live, 3 files and HTTP vhost ready but the domain does not reach this machine yet (a random file is fetched by the public name): rerun in a while, 7 failed (the line before says which step; the nginx config is back as it was), 10 certbot failed (called once, its reason is printed; the HTTP site stays).
"""


def parar(texto, codigo=7):
    print("STOP %d: %s" % (codigo, texto))
    sys.exit(codigo)


def rodar(comando, entrada=None):
    return subprocess.run(comando, input=entrada, capture_output=True, text=True)


def escrever(caminho, texto):
    if rodar([*SUDO, "tee", caminho], texto).returncode:
        parar("cannot write " + caminho)


def trocar_arquivo(caminho, texto):
    pasta = os.path.join(os.path.dirname(SITES), ".tmp-" + os.path.basename(SITES))
    temporario = os.path.join(pasta, os.path.basename(caminho))
    if rodar([*SUDO, "mkdir", "-p", pasta]).returncode:
        parar("cannot create " + pasta)
    escrever(temporario, texto)
    if rodar([*SUDO, "mv", temporario, caminho]).returncode:
        parar("cannot write " + caminho)


def nao_passar_na_frente(nome):
    outros = [n for n in rodar([*SUDO, "ls", "-1", SITES]).stdout.split() if n != nome]
    if outros and nome < min(outros):
        parar("%s would become the first site file, and so the default for unknown names: nothing was changed" % nome)


def enderecos_do_nginx():
    config = re.sub("#.*", "", rodar([*NGINX, "-T"]).stdout)
    achados = re.findall(r"\blisten\s+(\[[0-9a-fA-F:.]+\]|[0-9]+(?:\.[0-9]+){3}):([0-9]+)[\s;]", config)
    por_porta = {porta: sorted({e for e, p in achados if p == porta} - {"0.0.0.0", "[::]"}) for porta in (HTTP, HTTPS)}
    for porta, enderecos in por_porta.items():
        if not enderecos:
            parar(
                "the current nginx config has no listen with an address on port %s: a listen on every address would take the port from other services, so nothing was changed"
                % porta
            )
    return por_porta


def ja_servido(dominio, nosso=""):
    tudo = rodar([*NGINX, "-T"]).stdout
    config = re.sub("#.*", "", tudo.replace(nosso, "", 1) if nosso else tudo)
    nomes = {nome for linha in re.findall(r"\bserver_name\s+([^;]+);", config) for nome in linha.split()}
    return bool(nomes & {dominio, "www." + dominio})


def vhost(dominio, com_certificado, enderecos):
    raiz = "%s/%s" % (WWW, dominio)
    escuta = "".join("  listen %s:%s;\n" % (e, HTTP) for e in enderecos[HTTP])
    if com_certificado:
        escuta += "".join("  listen %s:%s ssl;\n" % (e, HTTPS) for e in enderecos[HTTPS])
        escuta += "  ssl_certificate %s/%s/fullchain.pem;\n  ssl_certificate_key %s/%s/privkey.pem;\n" % (
            LIVE,
            dominio,
            LIVE,
            dominio,
        )
    return (
        "%s\nserver {\n%s  server_name %s www.%s;\n  root %s;\n  index index.html;\n  server_tokens off;\n  location /.well-known/acme-challenge/ { root %s; }\n  location ~ /\\.(?!well-known/) { return 404; }\n  location / { try_files $uri $uri/ =404; }\n}\n"
        % (MARCA, escuta, dominio, dominio, raiz, raiz)
    )


def responde(url, nome=None, verificar=False):
    comando = [
        "curl",
        "-s" if verificar or url.endswith(".ts.net/") else "-sk",
        "-m",
        "20",
        "-o",
        "/dev/null",
        "-w",
        "%{http_code}",
    ]
    if nome and RESOLVE:
        comando += ["--resolve", "%s:%s:%s" % (nome, RESOLVE.split(":")[0], RESOLVE.split(":")[1])]
    return rodar([*comando, url]).stdout.strip()


def espera_resposta(url, esperado, nome=None, verificar=False):
    for _ in range(10):
        codigo = responde(url, nome, verificar)
        if codigo == esperado:
            break
        time.sleep(float(os.environ.get("BUY_POLL", "1")))
    return codigo


def pagina_do_tailscale():
    try:
        nome = json.loads(rodar([*TAILSCALE, "status", "--json"]).stdout)["Self"]["DNSName"].rstrip(".")
    except (OSError, ValueError, KeyError):
        nome = ""
    if not nome:
        print("[verify] no Tailscale page found on this machine: none is checked")
    return ["https://%s/" % nome] if nome else []


def ip_desta_vps():
    if os.environ.get("BUY_IP"):
        return os.environ["BUY_IP"]
    rota = rodar(["ip", "-4", "route", "get", "192.0.2.1"]).stdout.split()
    return rota[rota.index("src") + 1] if "src" in rota else parar("cannot tell this VPS public IP: set BUY_IP")


def entrega(url, token):
    for _ in range(10):
        if rodar(["curl", "-s", "-m", "20", url]).stdout.strip() == token:
            return True
        time.sleep(float(os.environ.get("BUY_POLL", "1")))
    return False


def chega_aqui(dominio):
    token = secrets.token_hex(16)
    pasta = "%s/%s/.well-known/acme-challenge" % (WWW, dominio)
    if rodar([*SUDO, "mkdir", "-p", pasta]).returncode:
        parar("cannot create " + pasta)
    escrever("%s/%s" % (pasta, token), token)
    porta = "" if HTTP == "80" else ":" + HTTP
    try:
        return all(
            entrega("http://%s%s/.well-known/acme-challenge/%s" % (nome, porta, token), token)
            for nome in (dominio, "www." + dominio)
        )
    finally:
        rodar([*SUDO, "rm", "-f", "%s/%s" % (pasta, token)])


def recarregar(assentar=True):
    if rodar([*NGINX, "-t"]).returncode:
        return False
    feito = rodar([*NGINX, "-s", "reload"]).returncode == 0
    if assentar:
        time.sleep(float(os.environ.get("BUY_SETTLE", "2")))
    return feito


def recolocar(m, assentar=True):
    if m.antes is None:
        rodar([*SUDO, "rm", "-f", m.arquivo])
    else:
        trocar_arquivo(m.arquivo, m.antes)
    voltou = recarregar(assentar)
    for url, codigo in m.outros.items():
        print("[verify] %s after the config was put back: %s -> %s" % (url, codigo, espera_resposta(url, codigo)))
    return (
        "config put back"
        if voltou
        else "the previous file was written back but nginx REFUSES the config: run nginx -t and fix it now"
    )


def escondidos(_, nomes):
    return [n for n in nomes if n.startswith(".") and n != ".well-known"]


def copiar(pasta, raiz):
    with tempfile.TemporaryDirectory() as temporaria:
        limpa = os.path.join(temporaria, "site")
        try:
            shutil.copytree(pasta, limpa, symlinks=True, ignore=escondidos)
        except (OSError, shutil.Error):
            return False
        return rodar([*SUDO, "cp", "-a", limpa + "/.", raiz]).returncode == 0


def publicar_arquivos(dominio, pasta):
    raiz = "%s/%s" % (WWW, dominio)
    if rodar([*SUDO, "mkdir", "-p", raiz]).returncode:
        parar("cannot create " + raiz)
    if pasta:
        if not copiar(pasta, raiz):
            parar("cannot copy %s to %s: the site was not updated" % (pasta, raiz))
    elif rodar([*SUDO, "test", "-f", raiz + "/index.html"]).returncode:
        escrever(
            raiz + "/index.html", "<!doctype html><meta charset=utf-8><title>%s</title><p>%s</p>\n" % (dominio, dominio)
        )


def tem_certificado(dominio):
    return rodar([*SUDO, "test", "-f", "%s/%s/fullchain.pem" % (LIVE, dominio)]).returncode == 0


def pedir_certificado(dominio):
    if not chega_aqui(dominio):
        print(
            "[dns] %s and www.%s do not reach this machine yet: the site is ready and waits; rerun in a while."
            % (dominio, dominio)
        )
        sys.exit(3)
    feito = rodar(
        [
            *CERTBOT,
            "certonly",
            "--webroot",
            "-w",
            "%s/%s" % (WWW, dominio),
            "-d",
            dominio,
            "-d",
            "www." + dominio,
            "--non-interactive",
            "--agree-tos",
            "--register-unsafely-without-email",
            "--deploy-hook",
            "systemctl reload nginx",
        ]
    )
    if feito.returncode:
        print("[cert] " + (feito.stdout + feito.stderr).strip())
        parar(
            "certbot failed (reason above) and is not tried again: fix the cause before the next run, Let's Encrypt limits failed tries. The HTTP site stays",
            10,
        )


def carregar(m, com_certificado):
    nome = "HTTPS" if com_certificado else "HTTP"
    trocar_arquivo(m.arquivo, vhost(m.dominio, com_certificado, m.enderecos))
    if not recarregar():
        parar("nginx -t failed with the %s vhost; %s" % (nome, recolocar(m)))
    print("[nginx] %s vhost loaded" % nome)
    for url, codigo in m.outros.items():
        agora = espera_resposta(url, codigo)
        print("[verify] %s %s -> %s" % (url, codigo, agora))
        if agora != codigo:
            parar("%s changed its answer; %s" % (url, recolocar(m)))


def conferir(m):
    codigo = espera_resposta(URL % m.dominio, "200", m.dominio)
    print("[verify] %s -> %s" % (URL % m.dominio, codigo))
    if codigo != "200":
        parar("the new site does not answer 200; %s, the files and the certificate stay, rerun to retry" % recolocar(m))


def main(a):
    if not a or a[0].startswith("-"):
        sys.exit(USO)
    try:
        dominio = check_domain(a[0])
    except ValueError as erro:
        parar(str(erro))
    pasta = a[2] if len(a) > 2 and a[1] == "--site-dir" else None
    if pasta is not None and not os.path.isdir(pasta):
        parar("--site-dir %s is not a folder; nothing was changed" % pasta)
    nome = "zz-" + dominio
    arquivo = "%s/%s" % (SITES, nome)
    existente = rodar([*SUDO, "cat", arquivo])
    if existente.returncode == 0 and MARCA not in existente.stdout:
        parar("%s already exists and was not written by buy-domain: not touching it" % arquivo)
    antes = existente.stdout if existente.returncode == 0 else None
    if ja_servido(dominio, antes or ""):
        parar("nginx already serves %s from another file: not touching it" % dominio)
    nao_passar_na_frente(nome)
    m = Mudanca(dominio, arquivo, antes, enderecos_do_nginx(), {u: responde(u) for u in OUTROS + pagina_do_tailscale()})
    publicar_arquivos(dominio, pasta)
    print("[site] files in %s/%s" % (WWW, dominio))
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        if not tem_certificado(dominio):
            carregar(m, False)
            pedir_certificado(dominio)
        carregar(m, True)
        conferir(m)
    except KeyboardInterrupt:
        parar("interrupted; %s" % recolocar(m, assentar=False))
    print("[done] live: " + URL % dominio)


if __name__ == "__main__":
    main(sys.argv[1:])
