import datetime
import html
import json
import os
import re
import subprocess
import sys
import threading

Fail = None
crew = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMINHO = "/volta"
INTERVALO_S = 300
VELHA_APOS = datetime.timedelta(minutes=15)
ANTES = re.compile(r"(?<![a-z])(?:antes|before)(?![a-z])")
DEPOIS = re.compile(r"(?<![a-z])(?:depois|after)(?![a-z])")
PAGINA = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="icon" href="data:,">
<title>A volta</title>
<link rel="stylesheet" href="/estilo.css">
<link rel="stylesheet" href="/volta.css">
<script src="/volta.js" defer></script>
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


def sem_o_que_abrir(entrega):
    return isinstance(entrega, dict) and not entrega["testar"] and not entrega["imagens"]


def separar(entregas):
    respostas = crew.module("crew_volta_respostas").ler()
    faltam, respondidas, so_informa = [], [], []
    for entrega in entregas:
        if isinstance(entrega, dict) and str(entrega["pr"]) in respostas:
            respondidas.append(pronta(entrega, respostas))
        elif sem_o_que_abrir(entrega):
            so_informa.append(informacao(entrega))
        else:
            faltam.append(pronta(entrega, respostas))
    return faltam, respondidas, so_informa


def topo(dados, quantas):
    numeros = []
    if dados and dados["pedido"]:
        rotulo = "entrega para testar" if quantas == 1 else "entregas para testar"
        numeros.append(numero("#pronto", quantas, rotulo))
        if "abertas" in dados:
            numeros.append(numero("#aberto", len(dados["abertas"]), "sem terminar"))
    decisoes = len(crew.module("crew_decisoes").separar()[0])
    numeros.append(numero("/", decisoes, "decisão" if decisoes == 1 else "decisões"))
    return '<div class="numeros-volta">%s</div>' % "".join(numeros)


def lista(itens):
    return "<ul>%s</ul>" % "".join("<li>%s</li>" % item for item in itens)


def secao(ident, titulo, itens, vazia):
    return [
        '<section id="%s" tabindex="-1" aria-labelledby="%s-titulo">' % (ident, ident),
        '<h2 id="%s-titulo">%s</h2>' % (ident, titulo),
        lista(itens),
        '<p class="vazia">%s</p>' % vazia,
        "</section>",
    ]


def nada_falta(em_duvida):
    return "Na última leitura, não faltava nada." if em_duvida else "Não falta nada."


def ja_respondidas(itens, limpa):
    marca = ' data-limpa="%s"' % limpa if limpa else ""
    return [
        '<details id="respondidas"%s%s>' % (marca, "" if itens else " hidden"),
        "<summary>Já respondidas (<span>%d</span>)</summary>" % len(itens),
        lista(itens),
        "</details>",
    ]


def aberta(item):
    acao = "Você precisa fazer algo." if item["precisa"] else "Você não precisa fazer nada."
    return '<b>%s</b><span>%s</span><span class="acao">%s</span>' % (
        html.escape(item["nome"]),
        html.escape(item["motivo"]),
        acao,
    )


def abrir(entrega):
    if entrega["testar"]:
        destino = html.escape(entrega["testar"])
        return '<a class="testar" href="%s" target="_blank" rel="noopener noreferrer">Testar</a>' % destino
    depois = [foto(imagem) for imagem in entrega["imagens"] if not de_antes(imagem)]
    antes = [foto(imagem) for imagem in entrega["imagens"] if de_antes(imagem)]
    if antes:
        depois.append('<details class="antes"><summary>Antes</summary>%s</details>' % "".join(antes))
    return "".join(depois)


def de_antes(imagem):
    nome = imagem["nome"].casefold()
    return bool(ANTES.search(nome)) and not DEPOIS.search(nome)


def foto(imagem):
    atributos = (html.escape(imagem["endereco"]), html.escape(imagem["nome"]))
    return '<img src="%s" alt="%s" loading="lazy">' % atributos


def aviso_de_entrada(entrega):
    aviso = entrega.get("aviso")
    return '<p class="aviso-entrada">%s</p>' % html.escape(aviso) if aviso else ""


def informacao(entrega):
    nome, aviso = html.escape(entrega["nome"]), aviso_de_entrada(entrega)
    return '<div class="entrega"><b>%s</b>%s<p>Não há o que abrir.</p></div>' % (nome, aviso)


def avaliar(entrega, feita):
    respostas = crew.module("crew_volta_respostas")
    marcada = feita["resposta"] if feita else None
    botao = '<button type="button" data-resposta="bom" aria-pressed="%s">Ficou bom</button>'
    campo = "ajuste-%d" % entrega["pr"]
    return "".join(
        (
            '<p class="resposta" role="status">%s</p>' % (html.escape(respostas.frase(feita)) if feita else ""),
            '<div class="botoes">%s' % botao % ("true" if marcada == respostas.BOM else "false"),
            '<button type="button" data-pedir aria-expanded="false">Pedir ajuste</button></div>',
            '<div class="ajuste" hidden><label for="%s">O que ajustar</label>' % campo,
            '<textarea id="%s" rows="4" maxlength="%d">' % (campo, respostas.TEXTO_MAX),
            "%s</textarea>" % html.escape(feita["texto"] if feita else ""),
            '<button type="button" data-resposta="ajuste">Enviar ajuste</button></div>',
        )
    )


def pronta(entrega, respostas):
    if not isinstance(entrega, dict):
        return html.escape(entrega)
    feita = respostas.get(str(entrega["pr"]))
    return '<div class="entrega" data-entrega="%d"><b>%s</b>%s%s%s</div>' % (
        entrega["pr"],
        html.escape(entrega["nome"]),
        aviso_de_entrada(entrega),
        abrir(entrega),
        avaliar(entrega, feita),
    )


def listas(dados, separadas, em_duvida):
    faltam, respondidas, so_informa = separadas
    vazia = "Nada para testar." if dados["entregas"] else "Nada para testar ainda."
    partes = secao("pronto", "Pronto para testar", faltam, vazia)
    if "abertas" in dados:
        abertas = [aberta(item) for item in dados["abertas"]]
        partes += secao("aberto", "Não terminou", abertas, "Nada ficou sem terminar.")
    partes += ja_respondidas(respondidas, nada_falta(em_duvida) if dados.get("tudo") else "")
    if so_informa:
        partes += secao("saber", "Só para você saber", so_informa, "")
    return partes


def manchete(dados, quantas, em_duvida):
    if dados["pedido"] and dados["tudo"] and not quantas:
        return nada_falta(em_duvida)
    return frase(dados, em_duvida)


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
        return ["<h1>%s</h1>" % titulo, topo(dados, 0), "<p>Abra de novo em instantes.</p>"]
    lido = datetime.datetime.fromisoformat(dados["lido_em"])
    atencao = aviso(lido, falha)
    partes = [atencao] if atencao else []
    if dados["pedido"]:
        partes.append('<p class="pedido">%s</p>' % html.escape(dados["pedido"]))
    separadas = separar(dados["entregas"])
    quantas = len(separadas[0])
    partes += ["<h1>%s</h1>" % manchete(dados, quantas, atencao), topo(dados, quantas)]
    if dados["pedido"]:
        partes += listas(dados, separadas, atencao)
    partes.append('<p class="lido">Lido do GitHub em %s.</p>' % lido.strftime("%d/%m às %H:%M"))
    return partes


def pagina(caminho):
    if caminho != CAMINHO:
        return None
    partes = miolo(ultima_leitura(), os.path.exists(marca_de_falha()))
    politica = crew.module("crew_decisoes_servidor").CABECALHOS["Content-Security-Policy"]
    com_fotos = {"Content-Security-Policy": politica.replace("data: blob:;", "data: blob: https:;")}
    return "text/html", (PAGINA % "\n".join(partes)).encode("utf-8"), com_fotos
