import base64
import re

from scripts.fabrica import rodada
from scripts.fabrica.entrega import Recusa
from scripts.freios.github_api import ErroDoGitHub


def ponta(git, n):
    try:
        return git.pedir("GET", f"git/ref/heads/entrevista/{n}")["object"]["sha"]
    except ErroDoGitHub as erro:
        if "respondeu 404 " not in str(erro):
            raise
        return None


def contexto(git, n, base):
    ramo = ponta(git, n)
    sha = ramo or base
    commit = git.pedir("GET", "git/commits/" + sha)
    arvore = git.pedir("GET", "git/trees/" + commit["tree"]["sha"] + "?recursive=1")
    if arvore["truncated"]:
        raise Recusa("árvore incompleta")
    glossario = ""
    ultimo = 0
    for item in arvore["tree"]:
        if item["path"] == "GLOSSARY.md":
            blob = git.pedir("GET", "git/blobs/" + item["sha"])
            glossario = base64.b64decode(blob["content"]).decode()
        if m := re.match(r"docs/adr/(\d{4})-", item["path"]):
            ultimo = max(ultimo, int(m[1]))
    return dict(
        numero=n,
        glossario=glossario,
        ultimo=ultimo,
        ramo=ramo,
        base=sha,
        arvore=commit["tree"]["sha"],
        mensagem=commit["message"] if ramo else "",
    )


def mudancas(base, dados):
    arquivos = {}
    original = base["glossario"]
    texto = original.rstrip() or "# Glossário\n\n## Language"
    for termo in dados["termos"]:
        novo = rodada.publico(termo)
        if novo not in texto:
            texto += "\n\n" + novo
    for antigo, novo in dados.get("correcoes", []):
        if not antigo.startswith("**") or texto.count(antigo) != 1:
            raise Recusa("termo não identificado")
        texto = texto.replace(antigo, rodada.publico(novo))
    if (dados["termos"] or dados.get("correcoes")) and texto != original.rstrip():
        arquivos["GLOSSARY.md"] = texto + "\n"
    if adr := dados["adr"]:
        adicionar_adr(arquivos, base, adr)
    if any(len(x.encode()) > 20000 for x in arquivos.values()):
        raise Recusa("documento grande demais")
    return arquivos


def adicionar_adr(arquivos, base, adr):
    if len(adr["criterios"]) != 3 or not re.fullmatch("[a-z0-9-]{1,70}", adr["slug"]):
        raise Recusa("ADR inválido")
    for criterio in adr["criterios"]:
        rodada.publico(criterio)
    arquivos[f"docs/adr/{base['ultimo'] + 1:04}-{adr['slug']}.md"] = rodada.publico(adr["texto"]) + "\n"


def salvar(git, base, arquivos, mensagem):
    n = base["numero"]
    if not arquivos:
        return
    entradas = [dict(path=k, mode="100644", type="blob", content=v) for k, v in arquivos.items()]
    arvore = git.pedir("POST", "git/trees", dict(base_tree=base["arvore"], tree=entradas))
    commit = git.pedir("POST", "git/commits", dict(message=mensagem, tree=arvore["sha"], parents=[base["base"]]))
    ref = f"refs/heads/entrevista/{n}"
    if base["ramo"]:
        git.pedir("PATCH", "git/" + ref, dict(sha=commit["sha"]))
    else:
        git.pedir("POST", "git/refs", dict(ref=ref, sha=commit["sha"]))


def abrir_pr(git, n):
    sha = ponta(git, n)
    if not sha:
        return
    ramo = f"entrevista/{n}"
    dono = git.repositorio.split("/")[0]
    if git.pedir("GET", f"pulls?state=all&head={dono}:{ramo}"):
        return
    diff = git.pedir("GET", f"compare/main...{sha}")["files"]
    if not diff or len(diff) >= 300 or any(not permitido(f) for f in diff):
        raise Recusa("ramo contém algo além de documentos")
    git.pedir("POST", "pulls", dict(head=ramo, base="main", title=f"Documentar a entrevista #{n}", body=f"Refs #{n}"))


def permitido(item):
    return item["status"] in ("added", "modified") and re.fullmatch(
        r"GLOSSARY\.md|docs/adr/\d{4}-[a-z0-9-]+\.md", item["filename"]
    )
