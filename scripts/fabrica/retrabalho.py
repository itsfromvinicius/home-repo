import ast
import re
from collections import Counter, defaultdict

from scripts.fabrica import medicao
from scripts.freios.instalar import RAIZ, Falha, rodar
from scripts.freios.registro_da_pr import ler_categorias
from scripts.freios.registro_texto import igual, linhas_do_corpo, valores_de

SEMANA = 7 * 86400
DEVOLUCAO = "agent:implement"
TESTE = re.compile(
    r"(^|/)test_|\.test\.|(^|/)(tests?|testes)/|(^|/)testes?_|inventario-testes|-lock\.(json|yaml)$|\.lock$"
)
MESCLA = re.compile(r"^Merge pull request #(\d+)|\(#(\d+)\)$")
TRECHO = re.compile(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))?")
FRENTES = (
    ("Fábrica", r"scripts/(fabrica|observabilidade|rodadas|ensaio)|\.github/|\.sandcastle/|docs/fabrica"),
    (
        "Posts e X",
        r"scripts/(posts_x|coletor|robo|imagem_post|linkedin|radar|apagar|chave|pesquisa)"
        r"|docs/post|docs/agents/(x-|rastreio|respond|tela)",
    ),
    (
        "Freios e provas",
        r"scripts/(freios|mutar|prova|poda|inventario|testes|aprender|guias)"
        r"|\.githooks|docs/(freios|inventario)|public-skills",
    ),
    (
        "Equipe (crew)",
        r"scripts/(crew|test_crew|decisoes|secondmate|firstmate|agy|test_agy|historico)|\.pi/|docs/(chefes|decisoes)",
    ),
    ("Vídeo", r"scripts/video|docs/video"),
)
SEM_LEITURA = "sem leitura"
CLASSES_SEM_LEITURA = (
    "CI vermelho por defeito",
    "Falha de ambiente",
    "Tarefa repetida",
    "Reversão",
    "Bug aberto depois da mescla",
    "Modelo",
    "Causa do conserto",
)


class Git:
    def __init__(self, pasta):
        self.pasta = pasta
        if self("rev-parse", "--is-shallow-repository").strip() == "true":
            raise Falha("este clone é raso e erraria a origem das linhas; rode git fetch --unshallow")

    def __call__(self, *argumentos):
        return rodar(["git", "-c", "core.quotepath=false", *argumentos], cwd=self.pasta)

    def tem(self, commit):
        try:
            self("cat-file", "-e", f"{commit}^{{commit}}")
        except Falha:
            return False
        return True


def numero_da_entrada(assunto, numeros):
    if len(numeros) == 1:
        return numeros[0]
    achado = MESCLA.search(assunto)
    if not achado:
        return None
    numero = int(achado[1] or achado[2])
    return numero if not numeros or numero in numeros else None


def historico(git, mescladas):
    numeros = defaultdict(list)
    for pr in mescladas:
        numeros[pr["merge_commit_sha"]].append(pr["number"])
    remota = "refs/remotes/origin/main"
    ponta = git("rev-parse", remota if git.tem(remota) else "refs/heads/main").strip()
    pais, assuntos = {}, {}
    for linha in git("log", "--format=%H%x09%P%x09%s", ponta).splitlines():
        commit, antes, assunto = linha.split("\t", 2)
        pais[commit], assuntos[commit] = antes.split(), assunto
    principal = []
    while ponta:
        principal.append(ponta)
        ponta = (pais.get(ponta) or [None])[0]
    entradas, donos = {}, {}
    for mescla in reversed(principal):
        numero = numero_da_entrada(assuntos[mescla], numeros[mescla])
        entradas[mescla] = numero
        pilha = [mescla]
        while pilha:
            commit = pilha.pop()
            if commit not in donos:
                donos[commit] = numero
                pilha += pais.get(commit, [])
    return entradas, donos


def caminho_do_diff(linha):
    nome = linha[4:].rstrip("\t")
    if nome.startswith('"'):
        nome = ast.literal_eval(nome)
    return None if nome == "/dev/null" else nome[2:]


def diferenca(git, mescla):
    saida = git(
        "diff",
        "-U0",
        "-M",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        f"{mescla}^1",
        mescla,
    )
    tamanhos, apagadas = Counter(), {}
    velho = novo = None
    cabecalho = False
    for linha in saida.split("\n"):
        if linha.startswith("diff --git "):
            velho, novo, cabecalho = None, None, True
        elif cabecalho and linha.startswith("--- "):
            velho = caminho_do_diff(linha)
        elif cabecalho and linha.startswith("+++ "):
            novo = caminho_do_diff(linha) or velho
        elif achado := TRECHO.match(linha):
            cabecalho = False
            saem = int(achado[2] or 1)
            tamanhos[novo] += saem + int(achado[3] or 1)
            if saem and velho and not TESTE.search(velho):
                apagadas.setdefault(velho, []).append((int(achado[1]), saem))
    return tamanhos, apagadas


def autoria(git, commit, arquivo, faixas):
    pedidas = [parte for comeco, total in faixas for parte in ("-L", f"{comeco},+{total}")]
    quando, atual, lidas = {}, None, []
    for linha in git("blame", "-w", "--porcelain", *pedidas, commit, "--", arquivo).split("\n"):
        if achado := re.match(r"([0-9a-f]{40}) \d+ \d+", linha):
            atual = achado[1]
        elif linha.startswith("author-time "):
            quando[atual] = int(linha.split()[1])
        elif linha.startswith("\t"):
            lidas.append(atual)
    return [(arquivo, um, quando[um]) for um in lidas]


def frente(tamanhos):
    soma = Counter()
    for arquivo, total in tamanhos.items():
        soma[next((nome for nome, padrao in FRENTES if re.match(padrao, arquivo or "")), "Outros")] += total
    return soma.most_common(1)[0][0] if soma else "Outros"


def origem(linhas, donos):
    codigo = [um for um in linhas if not um[0].endswith(".md")] or linhas
    if not codigo:
        return "incerta, sem linha elegível"
    contadas = Counter(donos.get(commit) for _, commit, _ in codigo).most_common(2)
    numero, total = contadas[0]
    de = f"({total} de {len(codigo)} linhas)"
    empatada = len(contadas) > 1 and contadas[1][1] == total
    if numero is None and not empatada:
        return f"incerta, linha sem PR {de}"
    if total < 3:
        return f"incerta, poucas linhas {de}"
    if empatada or total * 2 < len(codigo):
        return f"incerta, dividida {de}"
    return f"provável #{numero} {de}"


def categoria(corpo):
    ditas = valores_de([linha.texto for linha in linhas_do_corpo(corpo)], "Categoria")
    if len(ditas) != 1:
        return None
    return next((uma for uma in ler_categorias() if igual(uma, ditas[0])), None)


def devolucoes(ler, repo, numero):
    caminho = f"repos/{repo}/issues/{numero}/events?per_page={medicao.PAGINA}"
    return sum(
        um["event"] == "labeled" and um["label"]["name"] == DEVOLUCAO
        for _, itens in medicao.paginas(ler, caminho, None)
        for um in itens
    )


def ler_pr(git, entradas, donos, pr):
    mescla = pr["merge_commit_sha"]
    if mescla not in donos:
        return {"frente": SEM_LEITURA, "linhas": None, "origem": "incerta, sem leitura do Git"}
    if entradas.get(mescla) != pr["number"]:
        return {"frente": SEM_LEITURA, "linhas": None, "origem": "incerta, mescla indireta", "indireta": True}
    tamanhos, apagadas = diferenca(git, mescla)
    linhas = [um for arquivo, faixas in apagadas.items() for um in autoria(git, f"{mescla}^1", arquivo, faixas)]
    entrada = medicao.instante(pr["merged_at"]).timestamp()
    return {
        "frente": frente(tamanhos),
        "linhas": len(linhas),
        "recentes": sum(entrada - quando < SEMANA for _, _, quando in linhas),
        "origem": origem(linhas, donos),
    }


def medir(repo, desde, ate, ler=medicao.ler_do_github):
    if ate <= desde:
        raise Falha("o fim do período precisa vir depois do começo")
    git = Git(RAIZ)
    mescladas = sorted(medicao.mescladas(ler, repo, desde, ate), key=lambda pr: pr["number"])
    entradas, donos = historico(git, mescladas)
    prs = [
        {
            "numero": pr["number"],
            "categoria": categoria(pr.get("body")),
            "devolucoes": devolucoes(ler, repo, pr["number"]),
            **ler_pr(git, entradas, donos, pr),
        }
        for pr in mescladas
    ]
    return {"repo": repo, "desde": desde.strftime(medicao.FORMATO), "ate": ate.strftime(medicao.FORMATO), "prs": prs}


def parcela(parte, todo):
    return f"{parte} de {todo} ({round(100 * parte / todo)}%)" if todo else SEM_LEITURA


def maioria_recente(pr):
    return bool(pr["linhas"]) and pr["recentes"] * 2 > pr["linhas"]


def idade(prs):
    lidas = [um for um in prs if um["linhas"] is not None]
    com = [um for um in lidas if um["linhas"]]
    if not prs:
        return "nenhum conserto"
    if not lidas:
        return SEM_LEITURA
    if not com:
        return "nenhuma linha trocada"
    return (
        f"{parcela(sum(um['recentes'] for um in com), sum(um['linhas'] for um in com))}; "
        f"maioria recente em {sum(map(maioria_recente, com))} de {len(com)} PRs; "
        f"{len(lidas) - len(com)} sem linha trocada"
    )


def numeros(prs):
    return ", ".join(f"#{um['numero']}" for um in prs)


def linhas_das_faltas(prs):
    sem_categoria = [um for um in prs if um["categoria"] is None]
    indiretas = [um for um in prs if um.get("indireta")]
    sem_git = [um for um in prs if um["linhas"] is None and not um.get("indireta")]
    linhas = []
    if sem_categoria:
        linhas.append(f"Categoria sem leitura: {len(sem_categoria)} PRs ({numeros(sem_categoria)})")
    if indiretas:
        linhas.append(f"Mescla indireta, sem medição própria de linhas e frente: {numeros(indiretas)}")
    if sem_git:
        linhas.append(
            f"Sem o commit da mescla na principal deste clone, linhas e frente sem leitura: {numeros(sem_git)}"
        )
    return linhas


def linhas_das_classes(prs, consertos):
    devolvidas = [um for um in prs if um["devolucoes"]]
    vezes = sum(um["devolucoes"] for um in devolvidas)
    return [
        "Classes:",
        f"  Conserto de código recente: {sum(map(maioria_recente, consertos))} PRs",
        f"  PR devolvida ao implementador: pelo menos {len(devolvidas)} PRs ({vezes} vezes)",
        *[f"  {classe}: {SEM_LEITURA}" for classe in CLASSES_SEM_LEITURA],
    ]


def linhas_das_frentes(prs):
    linhas = ["Por frente (a dos caminhos com mais linhas alteradas na PR):"]
    for nome, total in Counter(um["frente"] for um in prs).most_common():
        daqui = [um for um in prs if um["frente"] == nome]
        consertos = [um for um in daqui if um["categoria"] == "conserto"]
        linhas.append(
            f"  {nome}: {len(consertos)} consertos em {total} PRs; "
            f"devolvidas {sum(bool(um['devolucoes']) for um in daqui)}; linhas recentes nos consertos: {idade(consertos)}"
        )
    return linhas


def texto(medida):
    prs = medida["prs"]
    consertos = [um for um in prs if um["categoria"] == "conserto"]
    provaveis = sum(um["origem"].startswith("provável") for um in consertos)
    return "\n".join(
        [
            f"Retrabalho em {medida['repo']} de {medida['desde']} a {medida['ate']}",
            f"PRs mescladas: {len(prs)}",
            f"Consertos pela linha Categoria: {parcela(len(consertos), len(prs))}",
            *linhas_das_faltas(prs),
            "Linhas trocadas com menos de 7 dias (sem testes e lockfiles):",
            f"  consertos: {idade(consertos)}",
            f"  todas as PRs: {idade(prs)}",
            f"Origem dos consertos: {provaveis} provável, {len(consertos) - provaveis} incerta",
            *[f"  #{um['numero']}: {um['origem']}" for um in consertos],
            *linhas_das_classes(prs, consertos),
            *linhas_das_frentes(prs),
            "A origem é quem mexeu por último nas linhas, não prova de quem causou o defeito.",
        ]
    )
