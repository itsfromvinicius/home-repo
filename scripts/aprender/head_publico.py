import json
import re
import subprocess

REPO = "itsfromvinicius/home-repo"
CONSULTA = """
query($ramo: String!, $ref: String!) {
  repository(owner: "itsfromvinicius", name: "home-repo") {
    id nameWithOwner isPrivate isFork
    ref(qualifiedName: $ref) { prefix name target { __typename oid } }
    pullRequests(states: OPEN, headRefName: $ramo, first: 2) {
      totalCount nodes {
        number state headRefName headRefOid headRepository { id } baseRepository { id }
      }
    }
  }
}
"""


def _unico(pares):
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ValueError
    return objeto


def _confirmado(resposta, ramo):
    if set(resposta) != {"data"}:
        return None
    repo = resposta["data"]["repository"]
    if repo["nameWithOwner"] != REPO or repo["isPrivate"] is not False or repo["isFork"] is not False:
        return None
    identidade = repo["id"]
    if not isinstance(identidade, str) or not identidade:
        return None
    return _head(repo, identidade, ramo)


def _head(repo, identidade, ramo):
    pedidos = repo["pullRequests"]
    if type(pedidos["totalCount"]) is not int or pedidos["totalCount"] != 1:
        return None
    (pr,) = pedidos["nodes"]
    if type(pr["number"]) is not int or pr["number"] <= 0 or pr["state"] != "OPEN" or pr["headRefName"] != ramo:
        return None
    if pr["headRepository"]["id"] != identidade or pr["baseRepository"]["id"] != identidade:
        return None
    ref = repo["ref"]
    if ref["prefix"] != "refs/heads/" or ref["name"] != ramo or ref["target"]["__typename"] != "Commit":
        return None
    sha = pr["headRefOid"]
    if sha == ref["target"]["oid"] and re.fullmatch("[0-9a-f]{40}", sha) and sha != "0" * 40:
        return sha
    return None


def da_pr_aberta(do_sistema):
    def _git(*args):
        return (
            do_sistema("git", "--no-replace-objects", "-c", "protocol.allow=never", *args).decode().removesuffix("\n")
        )

    try:
        ref = _git("symbolic-ref", "--quiet", "HEAD")
        if not ref.startswith("refs/heads/"):
            return None
        ramo = ref.removeprefix("refs/heads/")
        origem = _git("remote", "get-url", "origin").removesuffix(".git")
        if origem not in (f"https://github.com/{REPO}", f"git@github.com:{REPO}", f"ssh://git@github.com/{REPO}"):
            return None
        pedido = [
            "gh",
            "api",
            "--hostname",
            "github.com",
            "graphql",
            "-f",
            f"query={CONSULTA}",
            "-f",
            f"ramo={ramo}",
            "-f",
            f"ref={ref}",
        ]
        dados = do_sistema(*pedido)
        sha = _confirmado(json.loads(dados, object_pairs_hook=_unico), ramo)
        if sha and _git("cat-file", "-t", sha) == "commit" and _git("symbolic-ref", "--quiet", "HEAD") == ref:
            return sha
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
        return None
    return None
