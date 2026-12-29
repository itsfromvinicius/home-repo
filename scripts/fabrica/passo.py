import os
import subprocess
from urllib.parse import quote

from scripts.fabrica import entrada, laco, porteiro
from scripts.freios.github_api import Cliente, ler_pr
from scripts.freios.registro_da_pr import com_veredito, entrada_na_base, grave, instante, veredito_que_reprova
from scripts.freios.registro_texto import falta_do_head


def gh(*args):
    feito = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    return feito.returncode, (feito.stderr or feito.stdout).strip()


def exigir(*args):
    codigo, dito = gh(*args)
    if codigo:
        raise SystemExit(f"o gh recusou {' '.join(args[:2])}: {dito[:300]}")


def autorizada(cliente, pr):
    repo = cliente.repositorio
    if not porteiro.no_laco(pr, repo) or entrada.permissao_por_id(repo, pr["user"]) not in entrada.PERMISSOES:
        return False
    for evento in reversed(cliente.todas(f"issues/{pr['number']}/events")):
        if evento["event"] == "labeled" and evento["label"]["name"] in porteiro.DE_PR:
            pessoa = evento.get("actor")
            return bool(pessoa) and entrada.permissao_por_id(repo, pessoa) in entrada.PERMISSOES
    return False


def pr_do_ramo(cliente, ramo):
    if not ramo:
        return None
    dono = cliente.repositorio.split("/")[0]
    abertas = cliente.pedir("GET", f"pulls?state=open&head={dono}:{quote(ramo)}&per_page=2")
    if len(abertas) != 1 or abertas[0]["head"]["ref"] != ramo or not autorizada(cliente, abertas[0]):
        return None
    return abertas[0]["number"]


def veredito_do_head(registros, head):
    todos = com_veredito(registros)
    reprovado = veredito_que_reprova(todos, head)
    if reprovado:
        return reprovado
    return laco.LIMPO if any(not falta_do_head(textos, head, "") for textos in todos) else None


def grave_antiga(cliente, pr):
    desde = instante(entrada_na_base("main", ".", "scripts/freios/graves.py", True))
    criada = instante(pr.get("created_at"))
    if desde and criada and criada > desde:
        return False
    dados = ler_pr(cliente, pr["number"])
    return dados["head"] != pr["head"]["sha"] or grave(dados["arquivos"])


def autor_permitido(cliente, pr):
    autor = pr["user"]["login"]
    repo = cliente.repositorio
    return autor == repo.split("/")[0] or (
        autor == "github-actions[bot]" and porteiro.da_implementacao(pr, repo, lambda rota: cliente.pedir("GET", rota))
    )


def automatico(cliente, numero, acao, head):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    repo = cliente.repositorio
    if pr["head"]["sha"] != head or pr["state"] != "open":
        return
    if (pr["head"].get("repo") or {}).get("full_name") != repo:
        return
    if pr["draft"] or pr["base"]["ref"] != "main" or porteiro.parada(pr) or acao == "sem-escrita":
        if pr["auto_merge"]:
            exigir("pr", "merge", str(numero), "--disable-auto")
        return
    if acao not in ("opened", "ready_for_review") or pr["auto_merge"]:
        return
    if acao == "ready_for_review" and grave_antiga(cliente, pr):
        return
    if not autor_permitido(cliente, pr):
        return
    exigir("pr", "merge", str(numero), "--auto", "--merge", "--match-head-commit", head)


def continuar(cliente, ramo, fluxo):
    numero = pr_do_ramo(cliente, ramo)
    if not numero:
        return
    dados = ler_pr(cliente, numero)
    if not grave(dados["arquivos"]) or dados["etiquetas"] & laco.OCUPADA:
        return
    veredito = veredito_do_head(dados["registros"], dados["head"])
    if veredito == laco.LIMPO:
        return
    pedido = "agent:implement" if veredito else "agent:review"
    motivo = entrada.teto_da_pr(cliente, {"head": {"ref": ramo}}, pedido, None)
    if fluxo == "agent-implement-pr.yml" and veredito:
        motivo = "o conserto não resolveu os achados"
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["head"]["sha"] != dados["head"] or pr["head"]["ref"] != ramo or not autorizada(cliente, pr):
        return
    if any(item["name"] in laco.OCUPADA for item in pr["labels"]):
        return
    exigir("pr", "edit", str(numero), "--add-label", "needs-a-human" if motivo else pedido)
    if motivo:
        exigir(
            "pr", "comment", str(numero), "--body", f"A Fábrica parou: {motivo}. Confira o parecer de {dados['head']}."
        )


def main(env):
    cliente = Cliente(env)
    if env.get("ACAO"):
        escrita = (
            env["ACAO"] != "synchronize"
            or entrada.permissao_por_id(cliente.repositorio, {"login": env["ATOR"], "id": int(env["ATOR_ID"])})
            in entrada.PERMISSOES
        )
        automatico(cliente, env["PR"], env["ACAO"] if escrita else "sem-escrita", env["HEAD_SHA"])
    elif "PR_URL" in env:
        numero = env["PR_URL"].rsplit("/", 1)[1]
        dados = ler_pr(cliente, numero)
        if dados["head"] == env["HEAD_SHA"] and grave(dados["arquivos"]) and not dados["etiquetas"] & laco.OCUPADA:
            exigir("pr", "edit", numero, "--add-label", "agent:review")
    else:
        continuar(cliente, env["BRANCH"], env["FLUXO"].split("/")[-1])


if __name__ == "__main__":
    main(dict(os.environ))
