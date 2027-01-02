import json
import os
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import estado, sobras
from scripts.fabrica.atualiza_escrita import linhas_do_diff
from scripts.fabrica.entrega import recusadas_na_entrega

AVISO = Path("/tmp/delivery/conflito.md")


def abrir(base, principal):
    sobras.limpar(base)
    head = arvore.git("rev-parse", "HEAD")
    if arvore.git("status", "--porcelain"):
        return None
    ponta = f"refs/remotes/origin/{principal}"
    arvore.git("fetch", "--no-tags", "origin", f"+refs/heads/{principal}:{ponta}")
    alvo = arvore.git("rev-parse", ponta)
    if arvore.merge_limpo(head, alvo) is not False:
        return None
    _, _, conflitos = arvore.juncao_automatica(head, alvo)
    if vedados := [nome for nome in conflitos if nome.startswith(".github/")]:
        return {"motivo": f"há conflito dentro de `.github`, em {arvore.citar(vedados)}"}
    arvore.rodar("merge", "--no-ff", "--no-commit", alvo)
    arquivos = arvore.lista_z("diff", "--name-only", "--diff-filter=U")
    return {"head": head, "base": base, "principal": alvo, "arquivos": arquivos}


def falta(plano):
    sobras.limpar(plano["head"])
    if not arvore.rodar("rev-parse", "--verify", "MERGE_HEAD").returncode:
        return "a junção ficou sem commit"
    if arvore.git("status", "--porcelain"):
        return "ficaram mudanças fora do commit"
    for commit in (plano["head"], plano["principal"]):
        if arvore.rodar("merge-base", "--is-ancestor", commit, "HEAD").returncode:
            return "o resultado não junta o trabalho com a principal"
    diff = arvore.git("diff", "--no-ext-diff", "--no-textconv", "--unified=0", plano["principal"], "HEAD")
    if any(sinal == "+" and arvore.MARCA.search(linha) for _, sinal, linha in linhas_do_diff(diff)):
        return "ficaram marcadores de conflito"
    if recusadas := recusadas_na_entrega(plano["base"], "HEAD"):
        return f"a junção mexe em {', '.join(recusadas)}, que a Fábrica não envia"
    return None


def soltar_trava():
    Path(arvore.git("rev-parse", "--git-path", "index.lock")).unlink(missing_ok=True)


def fechar(plano):
    soltar_trava()
    motivo = falta(plano)
    if motivo:
        arvore.rodar("merge", "--abort")
        arvore.git("reset", "-q", "--hard", plano["head"])
        arvore.git("clean", "-qfd")
    return motivo


def pedir(url, aviso=AVISO):
    if not aviso.is_file():
        return
    try:
        estado.gh("label", "create", estado.ATUALIZAR, "--color", "1D76DB", "--force")
        estado.aplicar("pr", url, estado.ler(estado.gh, "pr", url), estado.ATUALIZAR)
        estado.gh("pr", "comment", url, "--body-file", str(aviso))
    except subprocess.CalledProcessError as erro:
        print(f"::warning::Não pedi a atualização da PR: {erro}")


def main(acao, *args):
    if acao == "abrir":
        print(json.dumps(abrir(os.environ["GITHUB_SHA"], os.environ["BASE_REF"])))
    elif acao == "fechar":
        print(json.dumps(fechar(json.load(sys.stdin))))
    elif acao == "pede":
        pedir(*args)
    else:
        raise ValueError(acao)


if __name__ == "__main__":
    main(*sys.argv[1:])
