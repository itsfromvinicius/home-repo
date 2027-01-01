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
VELHA_APOS = datetime.timedelta(minutes=15)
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


def marca_de_falha():
    return arquivo() + ".falha"


def falhou():
    os.makedirs(crew.STATE, exist_ok=True)
    with open(marca_de_falha(), "w", encoding="utf-8"):
        pass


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
        falhou()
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
    if os.path.exists(marca_de_falha()):
        os.remove(marca_de_falha())


def girar(parar):
    while not parar.is_set():
        try:
            atualizar()
        except Exception as e:
            sys.stderr.write("volta: %s: %s\n" % (type(e).__name__, e))
            falhou()
        parar.wait(INTERVALO_S)


def ligar(parar):
    fio = threading.Thread(target=girar, args=(parar,), daemon=True)
    fio.start()
    return fio


def frase(dados, em_duvida):
    if not dados["pedido"]:
        return "Não há pedido em andamento."
    if dados["tudo"]:
        return "Na última leitura, tudo estava pronto." if em_duvida else "Tudo ficou pronto."
    return "Parte do pedido já ficou pronta." if dados["entregas"] else "Nada do pedido ficou pronto ainda."


def numero(destino, quantos, rotulo):
    return '<a class="numero-pronto" href="%s"><b>%d</b> %s</a>' % (destino, quantos, rotulo)


def topo(dados):
    numeros = []
    if dados and dados["pedido"]:
        quantas = len(dados["entregas"])
        rotulo = "entrega para testar" if quantas == 1 else "entregas para testar"
        numeros.append(numero("#pronto", quantas, rotulo))
        if "abertas" in dados:
            numeros.append(numero("#aberto", len(dados["abertas"]), "sem terminar"))
    decisoes = len(crew.module("crew_decisoes").separar()[0])
    numeros.append(numero("/", decisoes, "decisão" if decisoes == 1 else "decisões"))
    return '<div class="numeros-volta">%s</div>' % "".join(numeros)


def secao(ident, titulo, itens, vazia):
    return [
        '<section id="%s" tabindex="-1" aria-labelledby="%s-titulo">' % (ident, ident),
        '<h2 id="%s-titulo">%s</h2>' % (ident, titulo),
        "<ul>%s</ul>" % "".join("<li>%s</li>" % item for item in itens) if itens else "<p>%s</p>" % vazia,
        "</section>",
    ]


def aberta(item):
    acao = "Você precisa fazer algo." if item["precisa"] else "Você não precisa fazer nada."
    return '<b>%s</b><span>%s</span><span class="acao">%s</span>' % (
        html.escape(item["nome"]),
        html.escape(item["motivo"]),
        acao,
    )


def listas(dados):
    prontas = [html.escape(texto) for texto in dados["entregas"]]
    partes = secao("pronto", "Pronto para testar", prontas, "Nada para testar ainda.")
    if "abertas" in dados:
        abertas = [aberta(item) for item in dados["abertas"]]
        partes += secao("aberto", "Não terminou", abertas, "Nada ficou sem terminar.")
    return partes


def alerta(texto):
    return '<p class="alerta" role="alert">%s</p>' % texto


def aviso(lido, falha):
    quando = lido.strftime("%d/%m às %H:%M")
    if falha:
        return alerta("Não consegui ler o GitHub. O que aparece é a leitura de %s." % quando)
    if datetime.datetime.now().astimezone() - lido > VELHA_APOS:
        return alerta("Leitura velha, de %s. Pode já ter mudado." % quando)
    return None


def miolo(dados, falha):
    if not dados:
        titulo = "Não consegui ler o GitHub." if falha else "Ainda não li o GitHub."
        return ["<h1>%s</h1>" % titulo, topo(dados), "<p>Abra de novo em instantes.</p>"]
    lido = datetime.datetime.fromisoformat(dados["lido_em"])
    atencao = aviso(lido, falha)
    partes = [atencao] if atencao else []
    if dados["pedido"]:
        partes.append('<p class="pedido">%s</p>' % html.escape(dados["pedido"]))
    partes += ["<h1>%s</h1>" % frase(dados, atencao), topo(dados)]
    if dados["pedido"]:
        partes += listas(dados)
    partes.append('<p class="lido">Lido do GitHub em %s.</p>' % lido.strftime("%d/%m às %H:%M"))
    return partes


def pagina(caminho):
    if caminho != CAMINHO:
        return None
    partes = miolo(ultima_leitura(), os.path.exists(marca_de_falha()))
    return "text/html", (PAGINA % "\n".join(partes)).encode("utf-8")
