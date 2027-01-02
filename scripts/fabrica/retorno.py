import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import mutacao, prova_pedida
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrada import gh, paginas, permissao_por_id
from scripts.freios.github_api import Cliente
from scripts.freios.registro_da_pr import com_veredito, veredito_que_reprova
from scripts.freios.registro_texto import valores_de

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


def comentarios_da_pr(repo, numero):
    itens = paginas(f"repos/{repo}/issues/{numero}/comments?per_page=100")
    return [um["body"] or "" for um in de_quem_escreve(repo, itens)]


def pareceres(comentarios):
    marcados = [(MARCA.findall(texto), texto) for texto in comentarios]
    return [(marcas[-1], corpo) for marcas, corpo in marcados if marcas]


def registros_de_revisao(repo, numero):
    revisoes = de_quem_escreve(repo, paginas(f"repos/{repo}/pulls/{numero}/reviews?per_page=100"))
    return [um for um in revisoes if com_veredito([um["body"] or ""])]


def pendentes(registros, head):
    return [
        um
        for um in registros
        if um.get("commit_id") == head and veredito_que_reprova(com_veredito([um["body"]]), head) == "FINDINGS"
    ]


def achados(repo, numero, head, comentarios):
    partes = []
    vistos = [item for item in pareceres(comentarios) if item[0] == head]
    if vistos:
        partes.append(f"## The last verdict\n\n{vistos[-1][1]}")
    registros = registros_de_revisao(repo, numero)
    for registro in pendentes(registros, head):
        partes.append(f"## Review record\n\n{registro['body']}")
    for texto in comentarios:
        texto = texto.replace("\r\n", "\n")
        if veredito_que_reprova(com_veredito([texto]), head) == "FINDINGS":
            partes.append(f"## Findings in a comment\n\n{texto}")
        elif texto.startswith(f"Sobreviventes de mutação\nHead: {head}\n"):
            partes.append(f"## Mutation feedback (not proof)\n\n{texto}")
    linhas = de_quem_escreve(repo, paginas(f"repos/{repo}/pulls/{numero}/comments?per_page=100"))
    partes += [
        f"## Comment on {um['path']}:{um.get('line') or um.get('original_line')} ({um['original_commit_id'][:8]})\n\n{um['body']}"
        for um in linhas
    ]
    return "\n\n".join(partes)


def base_da_diferenca(repo, comentarios, head):
    vistos = pareceres(comentarios)
    revisado = vistos[-1][0] if vistos else None
    if not revisado or gh(f"repos/{repo}/compare/{revisado}...{head}")["status"] != "ahead":
        return None
    return revisado


def anterior(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["PR_NUMBER"]
    comentarios = comentarios_da_pr(repo, numero)
    base = base_da_diferenca(repo, comentarios, ambiente["HEAD_SHA"])
    texto = PRIMEIRA
    if base:
        texto = f"This is a follow-up review. The last one read {base}. The change since then:\n\n    git diff {base}...HEAD\n\n{achados(repo, numero, base, comentarios)}\n"
    for comentario in comentarios:
        for linhas in com_veredito([comentario]):
            if "FINDINGS" in valores_de(linhas, "Veredito") and base not in valores_de(linhas, "Head"):
                texto += f"\n## Findings in a comment\n\n{comentario}\n"
    medicao = mutacao.ultima([gh(f"repos/{repo}/pulls/{numero}")["body"], *comentarios])
    if medicao:
        texto += f"\n# Mutation result from the implementer (data, not proof)\n\n{medicao}\n"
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
    ruins = prova_pedida.checks_vermelhos(checks)
    return "\n\n".join(
        f"## Failed check: {um['name']}\n\n{log_do_job(achado[1])}"
        for um in ruins
        if (achado := re.search(r"/job/(\d+)", um["details_url"] or ""))
    )


def conserto(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["PR_NUMBER"]
    head = ambiente["HEAD_SHA"]
    partes = [achados(repo, numero, head, comentarios_da_pr(repo, numero)), checks_vermelhos(repo, head)]
    partes.append(prova_pedida.pedido_ao_implementador(Cliente(ambiente), numero, head))
    texto = "\n\n".join(parte for parte in partes if parte) or "No findings and no failed check."
    Path("/tmp/pr-feedback.md").write_text(texto + "\n", encoding="utf-8")


PASSOS = {"anterior": anterior, "conserto": conserto}

if __name__ == "__main__":
    PASSOS[sys.argv[1]](rt.entrar(os.environ))
