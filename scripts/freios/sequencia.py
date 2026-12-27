from pathlib import Path

from scripts.freios.git import caminhos_do_commit, git

MARCA = "freios-conferido"
ESTADOS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply")
SEM_REAGENDAR = ("squash",)
REAGENDADOS = ("pick", "fixup", "reword", "edit")
DESISTIR = "Nada se perdeu. Para desistir e voltar como estava (e então consertar o commit de origem e refazer):"


def pasta_do_git(raiz):
    return Path(raiz) / git(raiz, "rev-parse", "--git-dir").decode("utf-8").strip()


def _arvore(raiz):
    return git(raiz, "write-tree")


def marcar(raiz):
    pasta = pasta_do_git(raiz)
    if any((pasta / estado).exists() for estado in ESTADOS):
        (pasta / MARCA).write_bytes(_arvore(raiz))


def ja_conferido(raiz):
    marca = pasta_do_git(raiz) / MARCA
    if not marca.is_file():
        return False
    arvore = marca.read_bytes()
    marca.unlink()
    return arvore == _arvore(raiz)


def _diferentes_de(raiz, ref):
    saida = git(raiz, "diff", "--cached", "--name-only", "--no-renames", "-z", ref)
    return set(filter(None, saida.decode("utf-8", errors="replace").split("\0")))


def caminhos_para_conferir(raiz):
    caminhos = caminhos_do_commit(raiz)
    cabecas = pasta_do_git(raiz) / "MERGE_HEAD"
    if cabecas.is_file():
        for ref in cabecas.read_text(encoding="utf-8").split():
            caminhos &= _diferentes_de(raiz, ref)
    return caminhos


def _blocos(operacao, continuar, titulo):
    return [DESISTIR, f"    git {operacao} --abort", titulo] + [f"    {comando}" for comando in continuar]


def _ultimo_comando(pasta):
    feitos = pasta / "rebase-merge" / "done"
    linhas = feitos.read_text(encoding="utf-8", errors="replace").splitlines() if feitos.is_file() else []
    palavras = linhas[-1].split() if linhas else []
    hashes = [p for p in palavras[1:] if not p.startswith("-")]
    return (palavras[0], hashes[0][:7]) if hashes else ("", "")


def _como_seguir_no_rebase(pasta):
    comando, curto = _ultimo_comando(pasta)
    com_conflito = (pasta / "rebase-merge" / "message").is_file()
    if com_conflito or comando in SEM_REAGENDAR:
        return _blocos(
            "rebase",
            ["git add <arquivo>", "git rebase --continue"],
            "Para continuar daqui, conserte o arquivo e rode, uma linha por vez:",
        )
    if comando not in REAGENDADOS:
        return [DESISTIR, "    git rebase --abort"]
    registrar = "git commit --amend --no-edit" if comando == "fixup" else "git commit -C REBASE_HEAD"
    tirar = f"""GIT_SEQUENCE_EDITOR="sed -i.bak '1{{/^[a-zA-Z -]* {curto}/d;}}'" git rebase --edit-todo"""
    return _blocos(
        "rebase",
        ["git add <arquivo>", registrar, tirar, "git rebase --continue"],
        "Para continuar daqui (o git reagendou este commit), conserte o arquivo e rode, uma linha por vez:",
    )


def como_seguir(raiz):
    pasta = pasta_do_git(raiz)
    if (pasta / "rebase-merge").is_dir():
        return "\n".join(_como_seguir_no_rebase(pasta))
    if (pasta / "rebase-apply").is_dir():
        operacao, continuar = "rebase", ["git add <arquivo>", "git rebase --continue"]
    else:
        operacao = "merge" if (pasta / "MERGE_HEAD").is_file() else "cherry-pick"
        continuar = ["git add <arquivo>", f"git {operacao} --continue"]
    return "\n".join(
        _blocos(operacao, continuar, "Para continuar daqui, conserte o arquivo e rode, uma linha por vez:")
    )
