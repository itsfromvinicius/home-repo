#!/usr/bin/env python3
import getpass, http.client, json, os, re, secrets, sys, urllib.error, urllib.request

ARQUIVOS = {
    "hostinger": (
        os.path.expanduser(os.environ.get("HOSTINGER_ENV", "~/.config/firstmate-secrets/hostinger.env")),
        "HOSTINGER_API_TOKEN",
    ),
    "cloudflare": (
        os.path.expanduser(os.environ.get("CF_ENV", "~/.config/firstmate-secrets/cloudflare.env")),
        "CF_API_TOKEN",
    ),
}
HOSTINGER = os.environ.get("HOSTINGER_API_BASE", "https://developers.hostinger.com")
CLOUDFLARE = os.environ.get("CF_API_BASE", "https://api.cloudflare.com/client/v4")
NOMES = {"hostinger": "Hostinger", "cloudflare": "Cloudflare"}
FORMATO = re.compile(r"[!-~]{8,512}")

USO = """Saves a provider key without showing it, after read-only calls accept it.

  python3 -I chaves.py hostinger|cloudflare

Hostinger: hPanel > API. Cloudflare: a USER token (My Profile > API Tokens) with Registrar Domains (Admin), Zone (Edit), DNS (Edit), Zone Settings (Edit) and Billing (Read).
The key is typed hidden, saved to ~/.config/firstmate-secrets/<provider>.env (mode 600) and never printed.
Exit codes: 0 saved, 1 refused or not saved, 2 nothing usable was typed.
"""


class SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ler(url, token, corpo=None):
    cabecalhos = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "buy-domain/1",
    }
    pedido = urllib.request.Request(url, None if corpo is None else json.dumps(corpo).encode(), cabecalhos)
    try:
        with urllib.request.build_opener(SemRedirecionar).open(pedido, timeout=30) as resposta:
            return resposta.status, json.load(resposta)
    except urllib.error.HTTPError as erro:
        return erro.code, None


def falhou(nome, estado):
    if estado in (400, 401, 403):
        return {
            "ok": False,
            "recusada": True,
            "erro": "A %s não aceitou essa chave. Crie outra e cole de novo." % NOMES[nome],
        }
    return {
        "ok": False,
        "erro": "A %s respondeu com erro (%d). Tente de novo em um minuto; a chave pode estar certa."
        % (NOMES[nome], estado),
    }


def lista(corpo):
    achado = corpo.get("data", []) if isinstance(corpo, dict) else corpo
    return achado if isinstance(achado, list) else []


def testar_hostinger(token):
    estado, pagamentos = ler(HOSTINGER + "/api/billing/v1/payment-methods", token)
    if estado != 200:
        return falhou("hostinger", estado)
    estado, perfis = ler(HOSTINGER + "/api/domains/v1/whois", token)
    if estado != 200:
        return falhou("hostinger", estado)
    cartoes = [
        c for c in lista(pagamentos) if isinstance(c, dict) and not c.get("is_expired") and not c.get("is_suspended")
    ]
    return {"ok": True, "pagamento": bool(cartoes), "perfis": len(lista(perfis))}


def conta_cloudflare(token):
    estado, dados = ler(CLOUDFLARE + "/zones?per_page=1", token)
    if estado == 200 and dados.get("result"):
        return 200, dados["result"][0]["account"]["id"]
    estado, dados = ler(CLOUDFLARE + "/accounts?per_page=1", token)
    if estado == 200 and dados.get("result"):
        return 200, dados["result"][0]["id"]
    return (403 if estado == 200 else estado), None


def testar_cloudflare(token):
    estado, _ = ler(CLOUDFLARE + "/user/tokens/verify", token)
    if estado != 200:
        return falhou("cloudflare", estado)
    estado, conta = conta_cloudflare(token)
    if estado != 200:
        return falhou("cloudflare", estado)
    estado, _ = ler(
        CLOUDFLARE + "/accounts/%s/registrar/domain-check" % conta,
        token,
        {"domains": ["conferencia-%s.com" % secrets.token_hex(8)]},
    )
    if estado in (401, 403):
        return {
            "ok": False,
            "recusada": True,
            "erro": "A chave da Cloudflare vale, mas falta a permissão Registrar Domains (Admin).",
        }
    return {"ok": True} if estado == 200 else falhou("cloudflare", estado)


def gravar(nome, token):
    caminho, variavel = ARQUIVOS[nome]
    os.makedirs(os.path.dirname(caminho), mode=0o700, exist_ok=True)
    temporario = caminho + ".novo"
    if os.path.lexists(temporario):
        os.unlink(temporario)
    descritor = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descritor, "w") as arquivo:
        arquivo.write("%s=%s\n" % (variavel, token))
        arquivo.flush()
        os.fsync(arquivo.fileno())
    os.replace(temporario, caminho)


def testar_e_gravar(nome, token):
    if not FORMATO.fullmatch(token):
        return {"ok": False, "erro": "Isso não parece uma chave. Copie de novo, inteira."}
    testar = {"hostinger": testar_hostinger, "cloudflare": testar_cloudflare}[nome]
    try:
        resultado = testar(token)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
        return {
            "ok": False,
            "erro": "A %s não respondeu direito. Tente de novo em um minuto; a chave pode estar certa." % NOMES[nome],
        }
    if not resultado["ok"]:
        return resultado
    try:
        gravar(nome, token)
    except OSError:
        return {
            "ok": False,
            "erro": "Não consegui gravar a chave do nosso lado. Ela pode estar certa: avise o assistente.",
        }
    return resultado


def main(a):
    if "-h" in a or "--help" in a:
        print(USO)
        return 0
    if len(a) != 1 or a[0] not in ARQUIVOS:
        print(USO)
        return 2
    if not sys.stdin.isatty():
        print("Run this in a terminal: the key is typed hidden, not piped.")
        return 2
    token = getpass.getpass("%s key (hidden): " % NOMES[a[0]]).strip()
    if not token:
        print("Empty key, nothing saved.")
        return 2
    resultado = testar_e_gravar(a[0], token)
    if not resultado["ok"]:
        print(resultado["erro"])
        return 1
    print("Key accepted and saved to %s (mode 600)." % ARQUIVOS[a[0]][0])
    if "perfis" in resultado:
        print(
            "Usable payment method: %s. WHOIS profiles: %d."
            % ("yes" if resultado["pagamento"] else "no", resultado["perfis"])
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
