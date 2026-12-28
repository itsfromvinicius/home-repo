import os
import re
import subprocess
import tempfile
from base64 import b64encode
from pathlib import Path


class Recusa(RuntimeError):
    pass


class RamoAndou(Recusa):
    pass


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
    if rodar("merge-base", "--is-ancestor", base, head).returncode == 0:
        return None
    resultado = rodar("merge-tree", "--write-tree", head, base)
    if resultado.returncode == 1:
        return False
    if resultado.returncode != 0:
        raise Recusa("git merge-tree falhou sem produzir conflito")
    return git(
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


def conferir(head, base, novo):
    if git("show", "-s", "--format=%P", novo) != f"{head} {base}":
        raise Recusa("o resultado não é um único merge do head com a principal")
    if rodar("diff", "--quiet", "--no-ext-diff", base, novo, "--", ".github").returncode:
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
