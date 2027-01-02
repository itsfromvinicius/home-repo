import html
import http.client
import re

Fail = None
crew = None

CAMINHO = re.compile(r"/prototipo/([0-9]{1,9})(?:\?variant=[0-9A-Za-z_-]{1,32})?")
POLITICA = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data: blob:; media-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; "
    "base-uri 'none'; frame-ancestors 'none'"
)
AVISO = (
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
    "<p>{} Feche esta aba para voltar à pergunta.</p>"
)


def aberta(numero):
    for d in crew.module("crew_destrava").feitas():
        info = d["destrava"]
        if d.get("status") == "open" and info["caso"] == "prototipo" and info["numero"] == numero:
            return info
    return None


def ler(numero, sha):
    paradas_do_dono, _, erro_do_github = crew.module("crew_destrava").fabrica()
    try:
        cliente = crew.module("crew_volta").conectar()
        if cliente:
            return paradas_do_dono.ler_prototipo(cliente, sha)
    except (erro_do_github, OSError, http.client.HTTPException):
        pass
    aviso = html.escape(paradas_do_dono.SEM_PROTOTIPO.format(numero))
    return AVISO.format(aviso).encode("utf-8")


def pagina(caminho):
    achado = CAMINHO.fullmatch(caminho)
    info = achado and aberta(int(achado[1]))
    if not info or not info["sha"]:
        return None
    return "text/html", ler(info["numero"], info["sha"]), {"Content-Security-Policy": POLITICA}
