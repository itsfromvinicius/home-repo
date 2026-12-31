import json
import os
import re
import subprocess
import sys
import tempfile
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from scripts.fabrica.entrega import github_diferente


class Recusa(RuntimeError):
    pass


class RamoAndou(Recusa):
    pass


VEDADAS = tuple(json.loads(Path(__file__).with_name("pastas_vedadas.json").read_text(encoding="utf-8")))
PROTEGIDOS = {".git", ".claude", ".mcp.json", ".gitconfig", ".gitmodules", ".vscode", ".idea", ".ripgreprc"}
PROTEGIDOS |= {".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile"}
MARCAS = re.compile(r"^\+(?:<{7,}|>{7,}|\|{7,})(?: |$)|^\+={7,}$", re.MULTILINE)
IDENTIDADE = {
    "GIT_AUTHOR_NAME": "agent-factory[bot]",
    "GIT_AUTHOR_EMAIL": "48294278+itsfromvinicius@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "agent-factory[bot]",
    "GIT_COMMITTER_EMAIL": "48294278+itsfromvinicius@users.noreply.github.com",
}
TRAVA = """#!/bin/sh
while read -r local_ref local_sha remote_ref remote_sha; do
    if [ "$remote_sha" != "$HEAD_ESPERADO" ]; then
        echo 'Branch advanced during update-branch run.' >&2
        exit 1
    fi
done
"""


def rodar(*args, env=None):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )


def git(*args, env=None):
    resultado = rodar(*args, env=env)
    if resultado.returncode:
        raise Recusa(f"git {args[0]} falhou")
    return resultado.stdout.strip()


def merge_limpo(head, base):
    return prever(head, base)[0]


def prever(head, base):
    ancestral = rodar("merge-base", "--is-ancestor", base, head)
    if ancestral.returncode == 0:
        return None, False
    if ancestral.returncode != 1:
        raise Recusa("git merge-base não confirmou a relação entre os commits")
    resultado = rodar("merge-tree", "--write-tree", head, base)
    if resultado.returncode == 1:
        arvore = resultado.stdout.partition("\n")[0]
        if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", arvore):
            raise Recusa("git merge-tree não informou a árvore do conflito")
        return False, github_diferente(base, arvore)
    if resultado.returncode != 0:
        raise Recusa("git merge-tree falhou sem produzir conflito")
    novo = git(
        "commit-tree",
        resultado.stdout.strip(),
        "-p",
        head,
        "-p",
        base,
        "-m",
        "Merge the principal branch into the pull request",
        env={**os.environ, **IDENTIDADE},
    )
    return novo, False


def conferir(head, base, novo):
    if git("show", "-s", "--format=%P", novo) != f"{head} {base}":
        raise Recusa("o resultado não é um único merge do head com a principal")
    if github_diferente(base, novo):
        raise Recusa(".github não ficou idêntica à branch principal")
    diff = git("diff", "--no-ext-diff", "--no-textconv", "--unified=0", base, novo)
    if MARCAS.search(diff):
        raise Recusa("o merge deixou marcadores de conflito nas linhas da PR")


def conferir_pasta(head, base):
    if rodar("rev-parse", "--verify", "MERGE_HEAD").returncode == 0:
        raise Recusa("o merge ainda está em andamento")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise Recusa("o agente deixou mudanças fora do commit")
    conferir(head, base, "HEAD")


def lista_z(*args):
    return [item for item in git(*args, "-z").split("\0") if item]


def travar(pasta, liberados=()):
    abertos = {os.path.join(pasta, nome) for nome in liberados}
    for caminho in caminhos_reais(pasta):
        if caminho not in abertos:
            os.chmod(caminho, os.stat(caminho).st_mode & ~0o222)


def destravar(pasta):
    for caminho in caminhos_reais(pasta):
        os.chmod(caminho, os.stat(caminho).st_mode | 0o200)


def caminhos_reais(pasta):
    for raiz, _, arquivos in os.walk(pasta):
        for caminho in (raiz, *(os.path.join(raiz, nome) for nome in arquivos)):
            if not os.path.islink(caminho):
                yield caminho


def abrir_mesa(estado):
    mesa = Path(estado["mesa"])
    mesa.mkdir(parents=True)
    os.rename(estado["origem"], mesa / "pr")
    git("-C", str(mesa), "init", "-q")
    git("-C", str(mesa), "commit", "-q", "--allow-empty", "-m", "mesa", env={**os.environ, **IDENTIDADE})
    (mesa / "package.json").write_text("{}\n", encoding="utf-8")
    travar(mesa / "pr", estado["conflitos"])


def devolver(estado):
    pasta = Path(estado["mesa"]) / "pr"
    destravar(pasta)
    os.rename(pasta, estado["origem"])


def motivo_nao_gravavel(caminho, modos):
    if caminho.startswith(VEDADAS) or PROTEGIDOS & set(caminho.split("/")):
        return "lugar vedado ao agente"
    if any(modos.get(lado) not in {"100644", "100755"} for lado in ("2", "3")):
        return "apagado, renomeado, link ou submódulo"
    if b"\0" in Path(caminho).read_bytes():
        return "binário"
    return None


def conferir_gravaveis(conflitos):
    modos = {}
    for item in lista_z("ls-files", "-u"):
        dados, caminho = item.split("\t", 1)
        modo, _, lado = dados.split()
        modos.setdefault(caminho, {})[lado] = modo
    motivos = ((caminho, motivo_nao_gravavel(caminho, modos.get(caminho, {}))) for caminho in conflitos)
    if vedados := [f"`{caminho}` ({motivo})" for caminho, motivo in motivos if motivo]:
        raise Recusa(f"o agente não pode gravar o conflito em {', '.join(vedados)}")


def preparar_merge(head, base, mensagem):
    if git("rev-parse", "HEAD") != head:
        raise RamoAndou("o ramo andou antes do merge")
    if rodar("merge-base", "--is-ancestor", base, head).returncode == 0:
        return None
    resultado = rodar("merge", "--no-ff", "--no-commit", base, env={**os.environ, **IDENTIDADE})
    conflitos = lista_z("diff", "--name-only", "--diff-filter=U")
    if resultado.returncode and not conflitos:
        raise Recusa("git merge falhou sem informar conflito")
    if not conflitos:
        git("commit", "-qm", mensagem, env={**os.environ, **IDENTIDADE})
    return conflitos


def concluir_merge(estado):
    head, base, conflitos = estado["head"], estado["base"], estado["conflitos"]
    atual = [rodar("rev-parse", "--verify", nome).stdout.strip() for nome in ("HEAD", "MERGE_HEAD")]
    if atual != [head, base]:
        raise Recusa("o agente mexeu no commit ou o merge deixou de estar em andamento")
    if indice() != estado["indice"]:
        raise Recusa("o índice mudou durante a resolução")
    mudados = lista_z("diff", "--name-only") + lista_z("ls-files", "--others", "--exclude-standard")
    if fora := sorted(set(mudados) - set(conflitos)):
        raise Recusa(f"o agente mudou arquivo fora do conflito: {citar(fora)}")
    if trocados := [nome for nome in conflitos if Path(nome).is_symlink() or not Path(nome).is_file()]:
        raise Recusa(f"o conflito deixou de ser arquivo comum: {citar(trocados)}")
    git("--literal-pathspecs", "add", "--", *conflitos)
    git("commit", "-qm", estado["mensagem"], env={**os.environ, **IDENTIDADE})
    conferir_pasta(head, base)


def indice():
    return sha256(git("ls-files", "-s", "-z").encode()).hexdigest()


def citar(caminhos):
    return ", ".join(f"`{caminho}`" for caminho in caminhos)


def entregar(comentario, empurrar_merge):
    pasta = Path(os.environ["OUTPUT_DIR"])
    pasta.mkdir(parents=True, exist_ok=True)
    if comentario:
        (pasta / "comment.md").write_text(comentario, encoding="utf-8")
    (pasta / "should_push.txt").write_text("true" if empurrar_merge else "false", encoding="utf-8")


def preparar():
    head, base, ref, ramo = (os.environ[nome] for nome in ("HEAD_SHA", "BASE_SHA", "BASE_REF", "BRANCH"))
    mensagem = f"chore: merge origin/{ref} into {ramo}"
    conflitos = preparar_merge(head, base, mensagem)
    if conflitos is None:
        return entregar(f"`agent:update-branch`: branch is already up to date with `origin/{ref}`.", False)
    if not conflitos:
        aviso = f"`agent:update-branch`: merged `origin/{ref}` (`{base[:7]}`) into `{ramo}` cleanly — no conflicts."
        return entregar(aviso, True)
    if os.environ.get("FABRICA_ATUALIZA") != "tudo":
        raise Recusa(f"o conflito em {citar(conflitos)} só é resolvido no modo tudo")
    conferir_gravaveis(conflitos)
    estado = dict(head=head, base=base, conflitos=conflitos, indice=indice(), mensagem=mensagem)
    estado |= dict(origem=os.getcwd(), mesa=str(Path(os.environ["RUNNER_TEMP"]) / "mesa"))
    abrir_mesa(estado)
    return estado


def concluir(estado):
    os.chdir(estado["origem"])
    concluir_merge(estado)
    entregar(None, True)


def main(acao):
    try:
        if acao == "preparar":
            print(json.dumps(preparar()))
        else:
            {"devolver": devolver, "concluir": concluir}[acao](json.load(sys.stdin))
    except Recusa as erro:
        print(f"::error::{erro}", file=sys.stderr)
        entregar(f"A atualização automática parou: {erro}. O chief deve juntar à mão.", False)
        if acao == "preparar":
            print("null")


def remoto(url, ramo):
    return git("ls-remote", "--refs", url, f"refs/heads/{ramo}").split("\t")[0]


def empurrar(destino, head, novo, token):
    url, ramo = destino
    if remoto(url, ramo) != head:
        raise RamoAndou("Branch advanced during update-branch run.")
    auth = b64encode(f"x-access-token:{token}".encode()).decode()
    with tempfile.TemporaryDirectory() as pasta:
        hook = Path(pasta) / "pre-push"
        hook.write_text(TRAVA, encoding="utf-8")
        hook.chmod(0o700)
        git(
            "-c",
            f"core.hooksPath={pasta}",
            "-c",
            f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}",
            "push",
            "--porcelain",
            url,
            f"{novo}:refs/heads/{ramo}",
            env={**os.environ, "HEAD_ESPERADO": head},
        )


if __name__ == "__main__":
    main(sys.argv[1])
