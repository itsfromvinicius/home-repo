import datetime
import html
import json
import os
import subprocess
import sys
import threading

Fail = None
crew = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMINHO = "/volta"
INTERVALO_S = 300
PAGINA = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="icon" href="data:,">
<title>A volta</title>
<link rel="stylesheet" href="/estilo.css">
<link rel="stylesheet" href="/volta.css">
</head>
<body>
<main>
%s
</main>
</body>
</html>
"""


def arquivo():
    return os.path.join(crew.STATE, "volta.json")


def ultima_leitura():
    try:
        with open(arquivo(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def conectar():
    feito = subprocess.run(
        ["git", "-C", crew.ROOT, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=30, check=False
    )
    achado = crew.module("crew_frentes").GITHUB.search(feito.stdout.strip())
    if not achado:
        return None
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.freios.github_api import Cliente

    return Cliente(dict(os.environ, GITHUB_REPOSITORY=achado[1]))


def atualizar():
    cliente = conectar()
    if not cliente:
        return
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.fabrica import painel_da_volta

    dados = dict(painel_da_volta.resumo(cliente), lido_em=datetime.datetime.now().astimezone().isoformat())
    os.makedirs(crew.STATE, exist_ok=True)
    novo = arquivo() + ".novo"
    with open(novo, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
    os.replace(novo, arquivo())


def girar(parar):
    while not parar.is_set():
        try:
            atualizar()
        except Exception as e:
            sys.stderr.write("volta: %s: %s\n" % (type(e).__name__, e))
        parar.wait(INTERVALO_S)


def ligar(parar):
    fio = threading.Thread(target=girar, args=(parar,), daemon=True)
    fio.start()
    return fio


def frase(dados):
    if not dados["pedido"]:
        return "Não há pedido em andamento."
    if dados["tudo"]:
        return "Tudo ficou pronto."
    return "Parte do pedido já ficou pronta." if dados["entregas"] else "Nada do pedido ficou pronto ainda."


def pronto_para_testar(entregas):
    quantas = len(entregas)
    rotulo = "entrega" if quantas == 1 else "entregas"
    itens = "".join("<li>%s</li>" % html.escape(texto) for texto in entregas)
    lista = "<ul>%s</ul>" % itens if entregas else "<p>Nada para testar ainda.</p>"
    return [
        '<a class="numero-pronto" href="#pronto"><b>%d</b> %s para testar</a>' % (quantas, rotulo),
        '<section id="pronto" tabindex="-1" aria-labelledby="pronto-titulo">',
        '<h2 id="pronto-titulo">Pronto para testar</h2>',
        lista,
        "</section>",
    ]


def miolo(dados):
    if not dados:
        return ["<h1>Ainda não li o GitHub.</h1>", "<p>Abra de novo em instantes.</p>"]
    partes = ['<p class="pedido">%s</p>' % html.escape(dados["pedido"])] if dados["pedido"] else []
    partes.append("<h1>%s</h1>" % frase(dados))
    if dados["pedido"]:
        partes += pronto_para_testar(dados["entregas"])
    lido = datetime.datetime.fromisoformat(dados["lido_em"])
    partes.append('<p class="lido">Lido do GitHub em %s.</p>' % lido.strftime("%d/%m às %H:%M"))
    return partes


def pagina(caminho):
    if caminho != CAMINHO:
        return None
    return "text/html", (PAGINA % "\n".join(miolo(ultima_leitura()))).encode("utf-8")
