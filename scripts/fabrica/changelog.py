import datetime as dt
import json
import os
import re
from collections import defaultdict
from pathlib import Path

from scripts.freios.de_fora import DONO_DA_FABRICA
from scripts.freios.github_api import Cliente, ErroDoGitHub
from scripts.freios.instalar import Falha
from scripts.freios.registro_da_pr import ler_categorias
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de

RAIZ = Path(__file__).resolve().parents[2]
FORTALEZA = dt.timezone(dt.timedelta(hours=-3))
POR_PAGINA = 100
TETO_DE_ARQUIVOS = 3000
SEM_DADO = "sem dado"
SEM_CATEGORIA = "sem categoria"
FRENTES = (
    ("Fábrica", r"scripts/(fabrica|observabilidade|rodadas|ensaio)|\.github/|\.sandcastle/|docs/fabrica"),
    (
        "Posts",
        r"scripts/(posts_x|coletor|robo|imagem_post|linkedin|radar|apagar|chave|pesquisa)|docs/post|docs/agents/(x-|rastreio|respond|tela)",
    ),
    (
        "Freios",
        r"scripts/(freios|mutar|prova|poda|inventario|testes|aprender|guias)|\.githooks|docs/(freios|inventario)|public-skills",
    ),
    (
        "Equipe",
        r"scripts/(crew|test_crew|decisoes|secondmate|firstmate|agy|test_agy|historico)|\.pi/|docs/(chefes|decisoes)",
    ),
    ("Vídeo", r"scripts/video|docs/video"),
    ("Skills", r"scripts/pagina_skills|\.agents/skills"),
)
TRAVA = re.compile(r"-lock\.(json|yaml)$|\.lock$")
TESTE = re.compile(r"(^|/)test_|\.test\.|(^|/)(tests?|testes)/|(^|/)testes?_|inventario-testes")
CITACAO_DE_ISSUE = re.compile(
    r"(?:\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs)\b|^[\s*_-]*(?:parte|recorte) de\b)[\s:*]+"
    r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/|([\w.-]+/[\w.-]+)?#)(\d+)",
    re.I,
)


def projetos():
    dono = DONO_DA_FABRICA.split("/")[0]
    repos = json.loads((RAIZ / "repos.json").read_text(encoding="utf-8"))
    return {
        nome: (repo["remote"].format(dono=dono).removeprefix("https://github.com/"), repo["default_branch"])
        for nome, repo in repos.items()
    }


def agora():
    return f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ}"


def limites_do_dia(dia):
    inicio = dt.datetime.combine(dia, dt.time(), FORTALEZA).astimezone(dt.timezone.utc)
    return tuple(f"{marca:%Y-%m-%dT%H:%M:%SZ}" for marca in (inicio, inicio + dt.timedelta(days=1)))


def desde(cliente, caminho, campo, inicio):
    itens, pagina = {}, 1
    while True:
        lote = cliente.pedir("GET", f"{caminho}&direction=desc&per_page={POR_PAGINA}&page={pagina}")
        itens.update((item["number"], item) for item in lote)
        if len(lote) < POR_PAGINA or lote[-1][campo] < inicio:
            return [itens[numero] for numero in sorted(itens)]
        pagina += 1


def aberto_no_fim_do_dia(issue, inicio, fim):
    return inicio <= issue["created_at"] < fim and (issue["closed_at"] or fim) >= fim


def ler_projeto(slug, ramo, inicio, fim):
    cliente = Cliente({**os.environ, "GITHUB_REPOSITORY": slug})
    fechadas = desde(cliente, "pulls?state=closed&sort=updated", "updated_at", inicio)
    prs = [p for p in fechadas if inicio <= (p["merged_at"] or "") < fim and p["base"]["ref"] == ramo]
    criadas = desde(cliente, "issues?state=all&sort=created", "created_at", inicio)
    return {
        "prs": [{**p, "arquivos": cliente.todas(f"pulls/{p['number']}/files")} for p in prs],
        "pedidos": [i for i in criadas if "pull_request" not in i and aberto_no_fim_do_dia(i, inicio, fim)],
    }


def ler_tudo(inicio, fim):
    lidos, ilegiveis = {}, {}
    for nome, (slug, ramo) in projetos().items():
        try:
            lidos[nome] = {"slug": slug, **ler_projeto(slug, ramo, inicio, fim)}
        except ErroDoGitHub as erro:
            ilegiveis[nome] = str(erro)
    if not lidos:
        raise Falha(f"nenhum repositório pôde ser lido: {'; '.join(ilegiveis.values())}")
    return lidos, ilegiveis


def tamanhos(arquivos):
    if len(arquivos) >= TETO_DE_ARQUIVOS:
        return None
    return {a["filename"]: a["additions"] + a["deletions"] for a in arquivos if not TRAVA.search(a["filename"])}


def frente(slug, linhas_por_arquivo):
    if slug != DONO_DA_FABRICA or not linhas_por_arquivo:
        return SEM_DADO
    pesos = defaultdict(int)
    for arquivo, linhas in linhas_por_arquivo.items():
        pesos[next((nome for nome, padrao in FRENTES if re.match(padrao, arquivo)), "Outros")] += linhas
    return min(pesos, key=lambda nome: (-pesos[nome], nome))


def tipo(linhas, validas):
    ditas = valores_de([linha.texto for linha in linhas], "Categoria")
    achadas = {next((v for v in validas if igual(v, dita)), SEM_CATEGORIA) for dita in ditas}
    return achadas.pop() if len(achadas) == 1 else SEM_CATEGORIA


def citadas(slug, linhas):
    return {
        ((url or curto or slug).lower(), int(numero))
        for linha in linhas
        for url, curto, numero in CITACAO_DE_ISSUE.findall(linha.crua)
    }


def entrega(projeto, slug, pr, validas):
    linhas = linhas_que_valem(pr["body"])
    medidas = tamanhos(pr["arquivos"])
    return {
        "projeto": projeto,
        "numero": pr["number"],
        "titulo": pr["title"],
        "frente": frente(slug, medidas),
        "tipo": tipo(linhas, validas),
        "linhas": None if medidas is None else sum(medidas.values()),
        "testes": None if medidas is None else sum(q for nome, q in medidas.items() if TESTE.search(nome)),
        "pedidos": citadas(slug, linhas),
    }


def plural(quantos, um, varios):
    return f"{quantos} {um if quantos == 1 else varios}"


def contagem(entregas):
    medidas = [e for e in entregas if e["linhas"] is not None]
    texto = plural(len(entregas), "entrega", "entregas")
    if entregas and not medidas:
        return f"{texto}, tamanho {SEM_DADO}"
    texto += f", {plural(sum(e['linhas'] for e in medidas), 'linha', 'linhas')}"
    texto += f" ({sum(e['testes'] for e in medidas)} de teste)"
    sem = len(entregas) - len(medidas)
    return texto + (f", {sem} sem tamanho" if sem else "")


def item(projeto, numero, titulo):
    return f"- {projeto}#{numero} {' '.join(titulo.split())}"


def lista_de_entregas(entregas):
    return [
        f"{item(e['projeto'], e['numero'], e['titulo'])} ({SEM_DADO if e['linhas'] is None else plural(e['linhas'], 'linha', 'linhas')})"
        for e in entregas
    ]


def vista(titulo, campo, entregas, sempre=()):
    grupos = defaultdict(list, {nome: [] for nome in sempre})
    for e in entregas:
        grupos[e[campo]].append(e)
    saida = ["", f"## Por {titulo}"]
    for nome, grupo in sorted(grupos.items(), key=lambda par: (-len(par[1]), par[0])):
        saida += ["", f"### {nome}: {contagem(grupo)}", *lista_de_entregas(grupo)]
    return saida if grupos else [*saida, "", "nenhum"]


def pedidos_sem_entrega(lidos, entregas):
    entregues = set().union(*(e["pedidos"] for e in entregas))
    faltam = [
        item(nome, pedido["number"], pedido["title"])
        for nome, projeto in sorted(lidos.items())
        for pedido in projeto["pedidos"]
        if (projeto["slug"].lower(), pedido["number"]) not in entregues
    ]
    cabecalho = f"## Pedidos sem entrega: {plural(len(faltam), 'pedido', 'pedidos')}"
    criterio = "Criados no dia, ainda abertos no fim dele, que nenhuma PR mesclada no dia cita."
    return ["", cabecalho, "", criterio, "", *(faltam or ["nenhum"])]


def entregas_sem_pedido(entregas):
    soltas = [e for e in entregas if not e["pedidos"]]
    return ["", f"## Entregas sem pedido: {contagem(soltas)}", "", *(lista_de_entregas(soltas) or ["nenhum"])]


def avisos(terminou, ilegiveis):
    parcial = [] if terminou else ["Dia ainda não terminou em Fortaleza: a contagem é parcial."]
    return parcial + [f"{nome}: sem leitura ({motivo}); não é zero." for nome, motivo in sorted(ilegiveis.items())]


def texto(dia, lidos, ressalvas, validas):
    entregas = [
        entrega(nome, projeto["slug"], pr, validas) for nome, projeto in sorted(lidos.items()) for pr in projeto["prs"]
    ]
    saida = [
        f"# Changelog de {dia.isoformat()} (Fortaleza)",
        "",
        f"{contagem(entregas)}. Linhas somadas e apagadas, sem arquivos de trava.",
        "Instalado: sem dado. Usado: sem dado. Efeito: sem dado.",
        *ressalvas,
    ]
    for titulo, campo in (("projeto", "projeto"), ("frente", "frente"), ("tipo", "tipo")):
        saida += vista(titulo, campo, entregas, lidos if campo == "projeto" else ())
    return "\n".join(saida + pedidos_sem_entrega(lidos, entregas) + entregas_sem_pedido(entregas))


def gerar(dia):
    inicio, fim = limites_do_dia(dia)
    terminou = agora() >= fim
    lidos, ilegiveis = ler_tudo(inicio, fim)
    return texto(dia, lidos, avisos(terminou, ilegiveis), ler_categorias())
