import hashlib
import html
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import types
from datetime import datetime

Fail = None
crew = None

PASSO = "passar"
SKILLS = ".agents/skills/"
LINKS = ".claude/skills/"
DESLIGADOS = ".github/workflows-desligados/"
DOCS = "docs/"
NOME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
CAMINHO = re.compile(r"[\w./ -]+")
REGRAS_DE_AGENTE = ("agents.", "claude.")
EVENTO = re.compile(r"^(?:on|\"on\"|'on'):", re.M)
JOBS = re.compile(r"^jobs:", re.M)
AJUDA = (
    "bring in something the owner handed over (a skill folder, a workflow or a new document): copies it, strips what the brakes refuse, "
    "opens the PR with its text ready. Only new files; a workflow comes in switched off. With the owner's words and the path on their "
    "machine, the PR needs no reviewer and goes to the merge queue; without them it is an ordinary PR"
)


def rodar(argv, cwd, entrada=None):
    feito = subprocess.run(
        argv,
        cwd=cwd,
        input=entrada,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    if feito.returncode:
        raise Fail(PASSO, "%s: %s" % (" ".join(argv[:3]), (feito.stderr or feito.stdout).strip()[-1500:]))
    return feito.stdout.strip()


def bytes_de(caminho):
    if not stat.S_ISREG(os.lstat(caminho).st_mode):
        raise Fail(PASSO, "%s não é arquivo comum; atalho não entra" % caminho)
    with open(caminho, "rb") as f:
        return f.read()


def texto_de(conteudo):
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return None


def destino_de(nome, arquivos):
    if "SKILL.md" in arquivos:
        return SKILLS + nome
    texto = texto_de(arquivos.get("", b"")) or ""
    extensao = os.path.splitext(nome)[1]
    if extensao in (".yml", ".yaml") and EVENTO.search(texto) and JOBS.search(texto):
        return DESLIGADOS + nome
    if extensao == ".md" and nome != "SKILL.md":
        return DOCS + nome
    raise Fail(
        PASSO, "não sei onde %s entra: não é pasta com SKILL.md, workflow nem documento .md. Diga o destino" % nome
    )


def conferir_destino(destino, arquivos):
    raiz = next((r for r in (SKILLS, DESLIGADOS, DOCS) if destino.startswith(r)), None)
    partes = destino.split("/")
    if raiz is None or "" in partes or "." in partes or ".." in partes:
        raise Fail(
            PASSO, "destino %s recusado: só %s<nome>, %s<arquivo> ou %s<arquivo>" % (destino, SKILLS, DESLIGADOS, DOCS)
        )
    if (raiz == SKILLS) != ("SKILL.md" in arquivos) or (raiz != SKILLS and set(arquivos) != {""}):
        raise Fail(PASSO, "a origem não combina com o destino %s" % destino)
    if raiz == SKILLS and not NOME.fullmatch(destino[len(SKILLS) :]):
        raise Fail(PASSO, "o nome da skill só tem letra minúscula, número e hífen: %s" % destino)
    if raiz == DESLIGADOS and not re.fullmatch(r"[\w-]+\.ya?ml", destino[len(DESLIGADOS) :]):
        raise Fail(PASSO, "workflow entra como %s<nome>.yml" % DESLIGADOS)
    if raiz == DOCS and not destino.endswith(".md"):
        raise Fail(PASSO, "em docs/ só entra documento .md")


def sem_comentario(caminho, texto, raiz):
    if raiz not in sys.path:
        sys.path.insert(0, raiz)
    from scripts.freios.lexico import COMENTARIOS_POR_EXTENSAO, comentarios_python

    extensao = os.path.splitext(caminho)[1].lower()
    if extensao == ".py":
        if comentarios_python(texto):
            raise Fail(
                PASSO, "%s tem comentário em Python, que não sei tirar sem risco: tire à mão e passe de novo" % caminho
            )
        return texto
    if extensao not in COMENTARIOS_POR_EXTENSAO:
        return texto
    linhas, inicio = [], 0
    cortes = list(COMENTARIOS_POR_EXTENSAO[extensao](texto))
    for linha in texto.splitlines(keepends=True):
        fim = inicio + len(linha)
        fica = "".join(letra for i, letra in enumerate(linha, inicio) if not any(a <= i < b for a, b in cortes))
        mexida = any(a < fim and b > inicio for a, b in cortes)
        if not mexida or (inicio == 0 and linha.startswith("#!")):
            linhas.append(linha)
        elif fica.strip():
            linhas.append(fica.rstrip() + "\n")
        inicio = fim
    return "".join(linhas)


def limpar(caminho, conteudo, raiz):
    texto = texto_de(conteudo)
    if texto is None:
        raise Fail(PASSO, "%s não é texto em UTF-8; binário não entra por aqui" % caminho)
    return sem_comentario(caminho, texto.replace("\r\n", "\n"), raiz).encode("utf-8")


def soma(conteudo):
    return hashlib.sha256(conteudo).hexdigest()


def preparar(origem, destino, raiz):
    nome, arquivos = crew.module("crew_origem").trazer(origem)
    destino = (destino or destino_de(nome, arquivos)).rstrip("/")
    conferir_destino(destino, arquivos)
    entrega = {}
    for relativo, conteudo in sorted(arquivos.items()):
        caminho = destino + ("/" + relativo if relativo else "")
        if not CAMINHO.fullmatch(caminho) or os.path.basename(caminho).lower().startswith(REGRAS_DE_AGENTE):
            raise Fail(PASSO, "%s não entra por aqui: nome com sinal estranho, ou regra de agente" % caminho)
        entrega[caminho] = (conteudo, limpar(caminho, conteudo, raiz))
    return destino, entrega


def so_o_que_falta(entrega, arvore):
    novos = {}
    for caminho, (original, limpo) in entrega.items():
        alvo = os.path.join(arvore, caminho)
        if not os.path.lexists(alvo):
            novos[caminho] = (original, limpo)
        elif os.path.islink(alvo) or not os.path.isfile(alvo) or bytes_de(alvo) != limpo:
            raise Fail(
                PASSO, "%s já existe na main e é diferente. O dono decide: trocar, juntar ou deixar como está" % caminho
            )
    return novos


def rastro(a, agora):
    if a.do_dono is None:
        return []
    frase = html.escape(" ".join(a.do_dono.split()), quote=False)
    if len(frase) < 3:
        raise Fail(PASSO, "faltou a frase do dono em --do-dono; sem ela, tire a opção e a PR segue com revisor")
    return [
        "## Entrega do dono",
        "",
        "Frase: «%s»" % frase,
        "",
        "Origem: %s" % crew.module("crew_origem").publica(a.origem),
        "",
        "Quando: %s" % agora,
        "",
    ]


def corpo(destino, novos, do_dono):
    tabela = ["| Arquivo | sha256 do original | sha256 do que entra | O que mudou |", "|---|---|---|---|"]
    for caminho, (original, limpo) in novos.items():
        mudou = "nada" if original == limpo else "sem comentário e fim de linha, que os freios recusam"
        tabela.append("| `%s` | `%s` | `%s` | %s |" % (caminho, soma(original), soma(limpo), mudou))
    desligado = (
        ["", "O workflow entra desligado: o GitHub não lê `%s`. Ligar é o sim do dono." % DESLIGADOS]
        if destino.startswith(DESLIGADOS)
        else []
    )
    origem = (
        "Os arquivos foram buscados na máquina do dono. Isto é um rastro, não uma prova."
        if do_dono
        else "Sem a frase e a origem do dono, segue com revisor."
    )
    return "\n".join(
        [
            "## Para decidir",
            "",
            "- Muda: acrescenta os arquivos listados abaixo, sem substituir os atuais.",
            "- Blast Radius: quem usar os novos arquivos pode receber conteúdo incompleto.",
            "- Desfazer: retire os arquivos adicionados.",
            "- Provado: comparei os arquivos de origem e destino na tabela abaixo.",
            "- Falta provar: uso dos arquivos no destino.",
            "- Decisão: só aprovar a inclusão, sem decisão de produto.",
            "- Recomendo: confira as diferenças antes de aceitar.",
            "- Tela: não muda",
            "- Door: two-way",
            "- Atenção: %s" % ("BAIXA" if destino.startswith(DOCS) else "ALTA"),
            "",
            "## Summary",
            "",
            "Traz `%s`, só com arquivos novos, por `crew.py passar`. %s" % (destino, origem),
            *desligado,
            "",
            *(do_dono or ["## Evidence", ""]),
            *tabela,
            "",
            "## Merge Danger",
            "",
            "Categoria: recurso",
            "",
            "Sem issue",
            "",
        ]
    )


def escrever(arvore, destino, novos):
    for caminho, (_, limpo) in novos.items():
        alvo = os.path.join(arvore, caminho)
        os.makedirs(os.path.dirname(alvo), exist_ok=True)
        with open(alvo, "wb") as f:
            f.write(limpo)
        os.chmod(alvo, 0o755 if limpo.startswith(b"#!") else 0o644)
    if destino.startswith(SKILLS):
        link = os.path.join(arvore, LINKS + destino[len(SKILLS) :])
        if not os.path.lexists(link):
            os.makedirs(os.path.dirname(link), exist_ok=True)
            os.symlink("../../" + destino, link)
            return [*novos, LINKS + destino[len(SKILLS) :]]
    return list(novos)


def abrir(arvore, ramo, caminhos, titulo_e_corpo):
    titulo, texto = titulo_e_corpo
    rodar(["git", "switch", "-q", "-c", ramo], arvore)
    rodar(["git", "add", "--", *caminhos], arvore)
    rodar(["git", "commit", "-q", "-m", titulo], arvore)
    rodar(["git", "push", "-q", "origin", "HEAD:refs/heads/" + ramo], arvore)
    url = rodar(
        ["gh", "pr", "create", "--base", "main", "--head", ramo, "--title", titulo, "--body-file", "-"], arvore, texto
    )
    return url.splitlines()[-1], rodar(["git", "rev-parse", "HEAD"], arvore)


def ramo_de(destino, entrega):
    marca = soma(
        json.dumps({caminho: soma(original) for caminho, (original, _) in entrega.items()}, sort_keys=True).encode()
    )[:10]
    return "pi/do-dono-%s-%s" % (re.sub(r"[^a-z0-9]+", "-", os.path.basename(destino).lower()).strip("-"), marca)


def fechar(url, head, destino, do_dono):
    feito = dict(ok=True, pr=url, head=head, destino=destino)
    if not do_dono:
        return dict(feito, next="sem a frase e a origem do dono: a PR segue com revisor")
    pedido = types.SimpleNamespace(alvo=url.rsplit("/", 1)[-1], sha=head, cancelar=False)
    try:
        crew.module("crew_mesclar").comando(pedido)
    except Fail as e:
        return dict(feito, next="a PR está aberta, mas não entrou na fila de merge: %s" % e.error)
    return dict(feito, next="na fila de merge: entra sozinha quando os checks ficarem verdes")


def passar(a):
    if os.environ.get("CREW_AGENT_NAME"):
        raise Fail(PASSO, "quem passa a entrega do dono é o chief; worker segue o caminho normal")
    if a.do_dono is not None and not crew.module("crew_origem").da_maquina_dele(a.origem):
        raise Fail(
            PASSO,
            "com --do-dono a origem é na máquina dele: mac:<caminho> ou pc:<caminho>. Fora disso, tire a opção e a PR segue com revisor",
        )
    do_dono = rastro(a, datetime.now().astimezone().isoformat(timespec="seconds"))
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    destino, entrega = preparar(a.origem, a.destino, raiz)
    ramo = ramo_de(destino, entrega)
    rodar(["git", "fetch", "-q", "origin", "main"], raiz)
    if rodar(["git", "ls-remote", "--heads", "origin", "refs/heads/" + ramo], raiz):
        raise Fail(PASSO, "esta entrega já foi passada, no ramo %s" % ramo)
    temporaria = tempfile.mkdtemp(prefix="crew-passar-")
    arvore = os.path.join(temporaria, "arvore")
    try:
        rodar(["git", "worktree", "add", "-q", "--detach", arvore, "origin/main"], raiz)
        novos = so_o_que_falta(entrega, arvore)
        if not novos:
            return dict(ok=True, destino=destino, next="já está na main, igual; nada a fazer")
        texto = corpo(destino, novos, do_dono)
        if a.dry_run:
            return dict(ok=True, destino=destino, ramo=ramo, corpo=texto)
        titulo = "%s: %s" % (destino, "entrega do dono" if do_dono else "arquivos novos")
        url, head = abrir(arvore, ramo, escrever(arvore, destino, novos), (titulo, texto))
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", arvore], cwd=raiz, capture_output=True, check=False)
        subprocess.run(["git", "branch", "-D", ramo], cwd=raiz, capture_output=True, check=False)
        shutil.rmtree(temporaria, ignore_errors=True)
    return fechar(url, head, destino, do_dono)


def registrar(sub):
    s = sub.add_parser(PASSO, help=AJUDA)
    s.add_argument("origem", help="the folder or file: mac:<path>, pc:<path>, or a path on this machine")
    s.add_argument("destino", nargs="?", help="where it goes; without it, the kind of file decides")
    s.add_argument(
        "--do-dono", metavar="FRASE", help="the owner's own words handing it over; they become public in the PR"
    )
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=passar)
