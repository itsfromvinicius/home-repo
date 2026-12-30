import json
import os
import re
import subprocess
import sys
from collections import deque
from io import BytesIO
from itertools import count, groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.aprender import barrar, corpo_pr, fontes, head_publico
from scripts.coletor import filtro

PERSONA = Path.home() / "video-dados/persona"
MESA = Path.home() / "home-repo/state/crew/_mesa"
AREA = "scripts/aprender/"
BRUTOS = ("whatsapp", "ia", "lavish")
ENTRE_ASPAS = re.compile(r"\"([^\"\n]+)\"|'([^'\n]+)'|`([^`\n]+)`")
CURTOS = (2, 3)
SEQUENCIA = 4
EM_CODIGO = 5
EXTENSOES = frozenset(".py .js .mjs .ts .tsx .css .html .sh .json .yml .yaml".split())
MENOR_TRECHO = 8
DE_CODIGO = frozenset("=()[]{}")
MENOR_NOME = 4
MENSAGEM = "mensagem do commit"
TUDO_QUE_SOBE = "--tudo-que-sobe"
CORPO = "--corpo-pr"
CORTE = "# ------------------------ >8"
DESLIGAR = "falso positivo? só este commit sem a trava: git -c aprender.travaVazamento=false commit"
DIFF = "diff"
SEM_CLASSE = "origem não classificada"
CONSELHOS = {
    DIFF: "reescreva a linha; o nome do arquivo N sai em: git ls-files --full-name :/ | sed -n 'Np'",
    corpo_pr.TEXTO_LIVRE: "reescreva a linha apontada",
    corpo_pr.CAMPO_DO_MODELO: "confira o valor do campo; não dá para dizer se coincidiu no rótulo ou no valor",
    corpo_pr.TITULO_FIXO: "reescrever não resolve; interrompa a publicação e leve ao chief, sem dispensa",
    SEM_CLASSE: "não foi possível classificar; interrompa a publicação",
}
SEM_ORIGEM = "; não foi possível classificar a origem"


def _git(*args):
    pedido = ["git", "--no-replace-objects", "-c", "core.quotepath=false", *args]
    return subprocess.run(pedido, capture_output=True, text=True, check=True, errors="replace").stdout


def _palavras(texto):
    return re.findall(r"\w+", filtro.dobrar(texto))


def _gramas(palavras, n):
    return (" ".join(palavras[i : i + n]) for i in range(len(palavras) - n + 1))


def _so_contagem(sequencia):
    return all(len(palavra) == 1 and palavra.isdigit() for palavra in sequencia.split())


def _da_linha(linha):
    return _palavras(" ".join(t for t in linha.split() if "/" not in t))


def sequencias(linha):
    inteira = _gramas(_da_linha(linha), SEQUENCIA)
    yield from (sequencia for sequencia in inteira if not _so_contagem(sequencia))
    corrido = [] if DE_CODIGO & set(linha) else [linha]
    for pedaco in [*corrido, *("".join(achado) for achado in ENTRE_ASPAS.findall(linha))]:
        palavras = _palavras(pedaco)
        junto = " ".join(palavras)
        if len(palavras) in CURTOS and len(junto) >= MENOR_TRECHO and len(pedaco.split()) > 1:
            yield junto


def _textos(arquivo):
    if not arquivo.exists():
        return
    for linha in arquivo.read_text(encoding="utf-8", errors="ignore").split("\n"):
        try:
            registro = json.loads(linha)
        except ValueError:
            continue
        if isinstance(registro, dict) and (texto := registro.get("texto") or registro.get("resposta")):
            yield str(texto)


def mensagens(persona, mesa):
    for nome in BRUTOS:
        textos = list(_textos(persona / "bruto" / f"{nome}.jsonl"))
        if not textos:
            raise barrar.SemListas(f"falta bruto/{nome}.jsonl, ou não há mensagem nele")
        yield from textos
    for arquivo in sorted(mesa.glob("*-do-dono.jsonl")):
        yield from _textos(arquivo)


def _legivel(caminho):
    return caminho.isprintable() and "\ufffd" not in caminho


def _destino(campo):
    caminho = campo.removesuffix("\t")
    if caminho.startswith('"'):
        try:
            caminho = json.loads(caminho)
        except ValueError:
            return ""
    if not caminho.startswith("b/") or not _legivel(caminho):
        return ""
    return caminho[2:]


def acrescidas(base):
    arquivo, numeros, cabecalho = "", count(), True
    diff = _git("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--dst-prefix=b/", base)
    for linha in diff.split("\n"):
        if linha.startswith("diff --git "):
            arquivo, cabecalho = "", True
        elif linha.startswith("@@"):
            numeros, cabecalho = count(int(re.search(r"\+(\d+)", linha)[1])), False
        elif cabecalho and linha.startswith("+++ "):
            arquivo = _destino(linha[4:])
        elif not cabecalho and linha.startswith("+"):
            yield arquivo, next(numeros), linha[1:]


def _da_mensagem(arquivo):
    com_editor = os.environ.get("GIT_EDITOR") != ":"
    for numero, linha in enumerate(arquivo.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
        if com_editor and linha.startswith(CORTE):
            return
        if not (com_editor and linha.startswith("#")):
            yield MENSAGEM, numero, linha


def _proibidos(persona):
    barrar.carregar(persona)
    proprios = json.loads((persona / barrar.LISTAS).read_text(encoding="utf-8")).get("das_conversas")
    if not proprios:
        raise barrar.SemListas(f"{barrar.LISTAS} sem das_conversas")
    nomes = {" ".join(_palavras(nome)) for nome in fontes.nomes(persona)}
    if not any(nomes):
        raise barrar.SemListas("falta terceiros.txt, ou não há nome nele")
    return {
        "vocabulário das conversas": [re.compile(termo) for termo in proprios],
        "nome de terceiro": [re.compile(rf"\b{re.escape(nome)}\b") for nome in nomes if len(nome) >= MENOR_NOME],
    }


def _nas_listas(linhas, persona):
    proibidos = _proibidos(persona)
    for arquivo, numero, texto in linhas:
        dobrado = filtro.dobrar(texto)
        yield from (
            (arquivo, numero, tipo) for tipo, padroes in proibidos.items() if any(p.search(dobrado) for p in padroes)
        )


def _do_sistema(*comando, entrada=None):
    ambiente = os.environ | {"PATH": os.defpath}
    return subprocess.run(comando, input=entrada, env=ambiente, capture_output=True, check=True, timeout=10).stdout


class LeituraPublica(Exception):
    pass


def _baixar(pasta, commit):
    ambiente = {
        "PATH": os.defpath,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    remoto = f"https://github.com/{head_publico.REPO}.git"
    for args in (
        ("init", "--bare", "--template="),
        (
            "-c",
            "http.followRedirects=false",
            "fetch",
            "--depth=1",
            "--no-tags",
            "--no-recurse-submodules",
            remoto,
            commit,
        ),
    ):
        subprocess.run(["git", *args], cwd=pasta, env=ambiente, capture_output=True, check=True, timeout=30)


def _arquivos_publicados(commit):
    git = ("git", "--no-replace-objects", "-c", "protocol.allow=never")
    tipo = _do_sistema(*git, "cat-file", "--batch-check=%(objecttype)", entrada=f"{commit}\n".encode())
    if tipo == f"{commit} missing\n".encode():
        with TemporaryDirectory() as pasta:
            _baixar(pasta, commit)
            isolado = (*git, f"--git-dir={pasta}")
            if _do_sistema(*isolado, "cat-file", "-t", commit) != b"commit\n":
                raise ValueError
            yield from _arquivos(isolado, commit)
    elif tipo == b"commit\n":
        yield from _arquivos(git, commit)


def _arquivos(git, commit):
    arvore = _do_sistema(*git, "ls-tree", "--full-tree", "-rz", commit)
    entradas = (item.split(b"\t", 1) for item in arvore.split(b"\0") if item.startswith(b"100"))
    arquivos = [(cabecalho.split()[2], nome) for cabecalho, nome in entradas]
    pedido = b"".join(sha + b"\n" for sha, _ in arquivos)
    lote = BytesIO(_do_sistema(*git, "cat-file", "--batch", entrada=pedido))
    for sha, nome in arquivos:
        objeto, tipo, tamanho = lote.readline().split()
        if objeto != sha or tipo != b"blob":
            raise ValueError
        dados = lote.read(int(tamanho))
        if lote.read(1) != b"\n":
            raise ValueError
        if b"\0" in dados:
            continue
        try:
            yield nome.decode("utf-8", "replace"), dados.decode("utf-8").split("\n")
        except UnicodeDecodeError:
            continue


def _publicadas(candidatas):
    if not candidatas or os.name != "posix":
        return set()
    consulta = ["gh", "api", "--hostname", "github.com", "repos/itsfromvinicius/home-repo/git/ref/heads/main"]
    try:
        commit = _do_sistema(*consulta, "--jq", ".object.sha").decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            return set()
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()
    publicadas = _ler_publico(candidatas, commit, "main")
    restantes = candidatas - publicadas
    if restantes and (head := head_publico.da_pr_aberta(_do_sistema)) and head != commit:
        publicadas.update(_ler_publico(restantes, head, "PR"))
    return publicadas


def _ler_publico(candidatas, commit, origem):
    try:
        return _no_commit(candidatas, commit)
    except (OSError, ValueError, subprocess.SubprocessError) as erro:
        raise LeituraPublica(f"não consegui ler a {origem} pública: rode git fetch") from erro


def _do_codigo(texto):
    partes = (t.strip("\"'`()[]{}<>,;:") for t in texto.split())
    caminho = r"(?:\.{1,2}/|/)?(?:[\w.-]+/)+[\w.-]+\.\w+"
    return _palavras(" ".join(t for t in partes if not re.fullmatch(caminho, t)))


def _cinco_publicadas(arquivo, linhas):
    codigo = _legivel(arquivo) and Path(arquivo).suffix in EXTENSOES
    anteriores = []
    for linha in linhas:
        palavras = anteriores + _do_codigo(linha)
        yield from _gramas(palavras, EM_CODIGO)
        if codigo:
            anteriores = palavras[1 - EM_CODIGO :]


def _no_commit(candidatas, commit):
    cinco = {s for s in candidatas if s.count(" ") + 1 == EM_CODIGO}
    outras = candidatas - cinco
    for arquivo, linhas in _arquivos_publicados(commit):
        if cinco:
            cinco.difference_update(_cinco_publicadas(arquivo, linhas))
        if outras:
            outras.difference_update(s for linha in linhas for s in sequencias(linha))
        if not cinco and not outras:
            break
    return candidatas - cinco - outras


def _janelas(arquivo, novas):
    janela = deque(maxlen=EM_CODIGO)
    conteudo = _git("cat-file", "blob", f":0:{arquivo}")
    for numero, linha in enumerate(conteudo.split("\n"), 1):
        for palavra in _do_codigo(linha):
            janela.append((palavra, numero))
            if len(janela) < EM_CODIGO:
                continue
            alterada = next((n for _, n in janela if n in novas), None)
            if alterada is None:
                continue
            sequencia = " ".join(p for p, _ in janela)
            if not _so_contagem(sequencia):
                yield sequencia, (arquivo, alterada)


def _do_diff(linhas):
    for arquivo, grupo in groupby(sorted(linhas), key=lambda item: item[0]):
        if Path(arquivo).suffix not in EXTENSOES:
            for _, numero, texto in grupo:
                yield from ((s, (arquivo, numero)) for s in sequencias(texto))
        else:
            yield from _janelas(arquivo, {n for _, n, _ in grupo})


def _nas_mensagens(linhas, persona, mesa):
    procuradas = {}
    for sequencia, onde in _do_diff(linhas):
        procuradas.setdefault(sequencia, []).append(onde)
    tamanhos = {sequencia.count(" ") + 1 for sequencia in procuradas}
    reais = set()
    for texto in mensagens(persona, mesa):
        palavras = _palavras(texto)
        for tamanho in tamanhos:
            reais.update(grama for grama in _gramas(palavras, tamanho) if grama in procuradas)
    for sequencia in reais - _publicadas(reais):
        yield from ((*onde, "frase de mensagem real") for onde in procuradas[sequencia])


def _lados():
    juntando = Path(_git("rev-parse", "--git-path", "MERGE_HEAD").strip()).exists()
    return ["HEAD", "MERGE_HEAD"] if juntando else ["HEAD"]


def _base_na_main(lados):
    try:
        return _git("merge-base", "origin/main", *lados).strip()
    except subprocess.CalledProcessError:
        print("vazamento: sem origin/main aqui, conferindo por garantia (git fetch origin main)", file=sys.stderr)
        return None


def _da_area(base):
    return base is None or bool(_git("diff", "--cached", "--name-only", base, "--", AREA).strip())


def _novas(lados, base):
    if base and not _git("diff", "--name-only", f"{base}...HEAD", "--", AREA).strip():
        return set(acrescidas(base))
    novas_na_branch = set(acrescidas("HEAD"))
    if not (base and len(lados) > 1):
        return novas_na_branch
    ainda_fora_da_main = set(acrescidas(base))
    return novas_na_branch & ainda_fora_da_main


def _texto(mensagem, modo):
    if modo != CORPO:
        return list(_da_mensagem(mensagem)), set()
    corpo = mensagem.read_text(encoding="utf-8")
    numeros = corpo_pr.metadados(corpo, _git("rev-parse", "HEAD").strip())
    linhas = [(MENSAGEM, i, linha) for i, linha in enumerate(corpo.split("\n"), 1)]
    return linhas, numeros


def _conferir(mensagem, persona, mesa, modo):
    lados = _lados()
    base = _base_na_main(lados)
    if not (modo or _da_area(base)):
        return [], []
    novas = _novas(lados, base)
    texto, metadados = _texto(mensagem, modo)
    prosa = [linha for linha in texto if linha[1] not in metadados]
    listas = _nas_listas([*novas, *texto], persona)
    return sorted({*listas, *_nas_mensagens([*novas, *prosa], persona, mesa)}), texto


def _recusar(motivo, saida=DESLIGAR):
    print("\n".join(filter(None, (f"commit recusado: {motivo}", saida))), file=sys.stderr)
    return 1


def _onde(arquivo, numero, do_corpo, versionados):
    try:
        if arquivo != MENSAGEM:
            posicao = versionados.index(arquivo.rstrip("\t")) + 1
            return DIFF, f"diff, arquivo {posicao}, linha {numero}"
        return do_corpo[numero], f"{do_corpo[numero]}, linha {numero}"
    except (KeyError, ValueError):
        pass
    return SEM_CLASSE, f"{SEM_CLASSE}, linha {numero}"


def _mapas(texto):
    try:
        do_corpo = corpo_pr.origens("\n".join(linha for _, _, linha in texto))
        return do_corpo, _git("ls-files", "-z", "--full-name", ":/").split("\0")
    except Exception:
        return {}, []


def _recusar_por_origem(achados, texto):
    do_corpo, versionados = _mapas(texto)
    presentes = set()
    for arquivo, numero, tipo in achados:
        origem, onde = _onde(arquivo, numero, do_corpo, versionados)
        presentes.add(origem)
        print(f"vazamento: {onde}: {tipo}", file=sys.stderr)
    for origem, conselho in CONSELHOS.items():
        if origem in presentes:
            print(f"{origem}: {conselho}", file=sys.stderr)
    return _recusar("não publique este corpo; o repositório é público", saida=None)


def _caminho_do_aviso(arquivo):
    if arquivo != MENSAGEM and " " in arquivo:
        return arquivo + "\t"
    return arquivo


def main(argumentos=None, persona=PERSONA, mesa=MESA):
    pedidos = argumentos or sys.argv[1:]
    modo = next((opcao for opcao in (CORPO, TUDO_QUE_SOBE) if opcao in pedidos), None)
    saida, sem_origem = (None, SEM_ORIGEM) if modo == CORPO else (DESLIGAR, "")
    try:
        if modo == CORPO and pedidos[:-1] != [TUDO_QUE_SOBE, CORPO]:
            raise corpo_pr.Invalido(f"use {TUDO_QUE_SOBE} {CORPO} <arquivo>, nesta ordem")
        achados, texto = _conferir(Path(pedidos[-1]), persona, mesa, modo)
    except LeituraPublica as erro:
        return _recusar(erro, None)
    except corpo_pr.Invalido as falta:
        return _recusar(f"corpo da PR não conferido: {falta}{sem_origem}", saida)
    except barrar.SemListas as falta:
        return _recusar(f"não dá para conferir: {falta}{sem_origem}", saida)
    except Exception as erro:
        return _recusar(f"a conferência quebrou ({type(erro).__name__}){sem_origem}", saida)
    return _resultado(achados, modo, texto)


def _resultado(achados, modo, texto):
    if not achados:
        return 0
    if modo == CORPO:
        return _recusar_por_origem(achados, texto)
    for arquivo, numero, tipo in achados:
        print(f"vazamento: {_caminho_do_aviso(arquivo)}:{numero}: {tipo}", file=sys.stderr)
    return _recusar("reescreva as linhas apontadas; o repositório é público")


if __name__ == "__main__":
    sys.exit(main())
