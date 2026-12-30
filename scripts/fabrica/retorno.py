import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import laco
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrada import gh, paginas, permissao_por_id
from scripts.freios.registro_da_pr import com_veredito

MARCA = re.compile(r"<!-- factory:reviewed ([0-9a-f]{40}) -->")
ULTIMAS_LETRAS = 15000
PRIMEIRA = "This is the first review of this pull request: review all of it.\n"


def de_quem_escreve(repo, itens):
    vistos = {}
    for item in itens:
        chave = (item["user"] or {}).get("id")
        if chave not in vistos:
            vistos[chave] = permissao_por_id(repo, item["user"]) in PERMISSOES
        if vistos[chave]:
            yield item


def pareceres(repo, numero):
    comentarios = de_quem_escreve(repo, paginas(f"repos/{repo}/issues/{numero}/comments?per_page=100"))
    marcados = [(MARCA.findall(um["body"] or ""), um["body"]) for um in comentarios]
    return [(marcas[-1], corpo) for marcas, corpo in marcados if marcas]


def registros_de_revisao(repo, numero):
    revisoes = de_quem_escreve(repo, paginas(f"repos/{repo}/pulls/{numero}/reviews?per_page=100"))
    return [um for um in revisoes if com_veredito([um["body"] or ""])]


def achados(repo, numero):
    partes = []
    vistos = pareceres(repo, numero)
    if vistos:
        partes.append(f"## The last verdict\n\n{vistos[-1][1]}")
    registros = registros_de_revisao(repo, numero)
    if registros:
        partes.append(f"## The last review record\n\n{registros[-1]['body']}")
    linhas = de_quem_escreve(repo, paginas(f"repos/{repo}/pulls/{numero}/comments?per_page=100"))
    partes += [
        f"## Comment on {um['path']}:{um.get('line') or um.get('original_line')} ({um['original_commit_id'][:8]})\n\n{um['body']}"
        for um in linhas
    ]
    return "\n\n".join(partes)


def base_da_diferenca(repo, numero, head):
    vistos = pareceres(repo, numero)
    revisado = vistos[-1][0] if vistos else None
    if not revisado or gh(f"repos/{repo}/compare/{revisado}...{head}")["status"] != "ahead":
        return None
    return revisado


def anterior(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["PR_NUMBER"]
    base = base_da_diferenca(repo, numero, ambiente["HEAD_SHA"])
    texto = PRIMEIRA
    if base:
        texto = f"This is a follow-up review. The last one read {base}. The change since then:\n\n    git diff {base}...HEAD\n\n{achados(repo, numero)}\n"
    Path("/tmp/review-previous.md").write_text(texto, encoding="utf-8")


def log_do_job(job):
    feito = subprocess.run(
        ["gh", "run", "view", "--job", job, "--log-failed"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return feito.stdout[-ULTIMAS_LETRAS:] or "(the log could not be read)"


def checks_vermelhos(repo, head):
    checks = gh(f"repos/{repo}/commits/{head}/check-runs?per_page=100")["check_runs"]
    ruins = [um for um in checks if laco.situacao(um) == laco.VERMELHO and um["name"] != laco.REGISTRO]
    return "\n\n".join(
        f"## Failed check: {um['name']}\n\n{log_do_job(achado[1])}"
        for um in ruins
        if (achado := re.search(r"/job/(\d+)", um["details_url"] or ""))
    )


def conserto(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["PR_NUMBER"]
    partes = [achados(repo, numero), checks_vermelhos(repo, ambiente["HEAD_SHA"])]
    texto = "\n\n".join(parte for parte in partes if parte) or "No findings and no failed check."
    Path("/tmp/pr-feedback.md").write_text(texto + "\n", encoding="utf-8")


PASSOS = {"anterior": anterior, "conserto": conserto}

if __name__ == "__main__":
    PASSOS[sys.argv[1]](os.environ)
