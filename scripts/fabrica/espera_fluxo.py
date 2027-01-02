import contextlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import entrega, espera_sim, estado, fluxos, historico_paradas, pergunta_do_dono, porteiro, recibo
from scripts.fabrica import repo_de_trabalho as rt

RAIZ = Path(__file__).resolve().parents[2]

PUBLICADO = "<!-- fabrica:fluxo-publicado {} -->"
DA_ISSUE = "agent-implement.yml"
DE_PR = {"agent-implement-pr.yml": "agent:implement", "agent-review.yml": "agent:review"}
TEXTO_DE = {DA_ISSUE: "pr-body.md", "agent-implement-pr.yml": "pr-reply.md", "agent-review.yml": "review-verdict.md"}
COM_ESCRITA = {"OWNER", "MEMBER", "COLLABORATOR"}
CREDENCIAL = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")
MAIOR_DIFF = 50000


class Recusa(Exception):
    pass


class Pendencia(NamedTuple):
    numero: int
    sha: str
    base: str
    execucao: str
    item: dict


def gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def remoto(repo):
    return f"https://github.com/{repo}.git"


def url_da_execucao(repo, execucao):
    return f"https://github.com/{rt.da_fabrica(repo)}/actions/runs/{execucao}"


def fluxo_da(execucao):
    return execucao.get("path", "").partition("@")[0].removeprefix(fluxos.PASTA)


def baixar(repo, execucao, pasta):
    try:
        gh("run", "download", str(execucao), "--repo", rt.da_fabrica(repo), "-n", "delivery", "-D", str(pasta))
    except subprocess.CalledProcessError as erro:
        raise Recusa(f"o artefato delivery da execução {execucao} venceu ou não existe") from erro


def abrir(pasta, base):
    try:
        novo = entrega.ponta_do_pacote(pasta, base)
        entrega.conferir_commits(base, novo)
        for texto in [*pasta.glob("*.md"), *pasta.glob("*.json")]:
            if not texto.is_symlink():
                entrega.limpar_texto(texto)
    except (entrega.Recusa, subprocess.CalledProcessError) as erro:
        raise Recusa(f"o pacote não passou na conferência: {erro}") from erro
    return novo


def mudanca_nos_fluxos(base, novo):
    nomes = [nome for nome in entrega.mexidos_no_conserto(base, novo) if fluxos.e_fluxo(nome)]
    comando = ("--literal-pathspecs", "diff", "--no-ext-diff", "--no-textconv", "--no-renames", base, novo, "--")
    return nomes, entrega.git(*comando, *nomes) if nomes else ""


def bloco_do_diff(diff):
    cerca = "~" * max([4, *(len(achada) + 1 for achada in re.findall(r"~{4,}", diff))])
    corte = "\n\nDiff cortado: veja o resto no artefato `delivery`." if len(diff) > MAIOR_DIFF else ""
    return f"{cerca}diff\n{diff[:MAIOR_DIFF].rstrip()}\n{cerca}{corte}"


def cartao_da_entrega(pasta, fluxo):
    texto = pasta / TEXTO_DE[fluxo]
    if texto.is_symlink() or not texto.is_file():
        return ""
    return pergunta_do_dono.escrever_cartao(texto.read_text(encoding="utf-8", errors="replace"))


def pergunta(repo, pendencia, mudanca, cartao):
    nomes, diff = mudanca
    lista = ", ".join(f"`{porteiro.caminho_seguro(nome)}`" for nome in nomes)
    return (
        f"<!-- fabrica:fluxo-espera-sim {pendencia.sha} {pendencia.base} {pendencia.execucao} -->\n"
        "O robô quer mudar um fluxo protegido, e a Fábrica não publica isso sozinha. "
        "O trabalho está guardado e nada foi publicado.\n\n"
        f"{cartao}"
        f"- Decisão nova: publicar a mudança que o robô fez em {lista}?\n"
        f"- Quer mudar: {lista}\n"
        f"- Commit entregue: `{pendencia.sha}`\n"
        f"- Execução: {url_da_execucao(repo, pendencia.execucao)}\n"
        f'- Para publicar: `python3 scripts/crew.py sim {repo}#{pendencia.numero} "<fala do dono>"`\n\n'
        f"Este sim só publica. A mescla continua pedindo o dela.\n\n{bloco_do_diff(diff)}"
    )


def perguntar(cliente, escrita, parada, execucao):
    if fluxo_da(execucao) not in (DA_ISSUE, *DE_PR):
        return False
    repo, numero = cliente.repositorio, parada.numero
    base = parada.head or execucao["head_sha"]
    with tempfile.TemporaryDirectory() as temporaria:
        baixar(repo, execucao["id"], temporaria)
        novo = abrir(Path(temporaria), base)
        cartao = cartao_da_entrega(Path(temporaria), fluxo_da(execucao))
    pendencia = Pendencia(numero, novo, base, str(execucao["id"]), {})
    feitas = recibo.esperam_sim_do_fluxo(cliente.todas(f"issues/{numero}/comments"))
    if not any(achada[1] == novo for achada in feitas):
        corpo = pergunta(repo, pendencia, mudanca_nos_fluxos(base, novo), cartao)
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": corpo})
    atuais = {item["name"] for item in cliente.pedir("GET", f"issues/{numero}")["labels"]}
    estado.via_api(escrita.pedir, numero, atuais, estado.PESSOA)
    return True


def sem_resposta(comentarios):
    achadas = recibo.esperam_sim_do_fluxo(comentarios)
    if not achadas:
        return None
    publicada = PUBLICADO.format(achadas[-1][1])
    de_pessoa = (item for item in comentarios if item.get("author_association") in COM_ESCRITA)
    if any((item["body"] or "").startswith(publicada) for item in de_pessoa):
        return None
    return achadas[-1]


def explica_a_parada(cliente, pr):
    if {marca["name"] for marca in pr["labels"]} & historico_paradas.PARADAS != {estado.PESSOA}:
        return False
    achada = sem_resposta(cliente.todas(f"issues/{pr['number']}/comments"))
    return bool(achada) and achada[2] == pr["head"]["sha"]


def mescla_espera_na_ponta_nova(cliente, pendencia, comentarios):
    da_mescla = espera_sim.anotada(comentarios)
    if not da_mescla or "pull_request" not in pendencia.item:
        return False
    ponta = cliente.pedir("GET", f"pulls/{pendencia.numero}")["head"]["sha"]
    return da_mescla[1] == ponta and ponta not in (pendencia.base, pendencia.sha)


def esperando(cliente, numero):
    comentarios = cliente.todas(f"issues/{numero}/comments")
    achada = sem_resposta(comentarios)
    if not achada:
        return None
    pendencia = Pendencia(numero, *achada.groups(), cliente.pedir("GET", f"issues/{numero}"))
    if estado.PESSOA not in {marca["name"] for marca in pendencia.item["labels"]}:
        return None
    return None if mescla_espera_na_ponta_nova(cliente, pendencia, comentarios) else pendencia


def conferir_execucao(cliente, pendencia, pr):
    numero = pendencia.numero
    execucao = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{pendencia.execucao}")
    titulo = execucao.get("display_title") or ""
    fluxo = fluxo_da(execucao)
    if pr:
        etiqueta = DE_PR.get(fluxo)
        pelo_titulo = titulo.startswith(f"{etiqueta} #{numero} ")
        dela = etiqueta and (pelo_titulo or execucao.get("head_branch") == pr["head"]["ref"])
    else:
        dela = fluxo == DA_ISSUE and titulo.endswith(f"#{numero}")
    if not dela:
        raise Recusa(f"a execução {pendencia.execucao} não é a entrega de #{numero}")


def pr_parada(cliente, pendencia):
    if "pull_request" not in pendencia.item:
        return None
    pr = cliente.pedir("GET", f"pulls/{pendencia.numero}")
    if pr["head"]["sha"] not in (pendencia.base, pendencia.sha):
        raise Recusa(
            "o ramo da PR andou depois da entrega; peça agent:implement ou agent:review de novo, "
            "ou retire needs-a-human se o sim é o da mescla"
        )
    if (pr["head"].get("repo") or {}).get("full_name") != cliente.repositorio:
        raise Recusa("o ramo da PR é de outro repositório")
    return pr


def empurrar(repo, ramo, sha, esperado):
    url, ref = remoto(repo), f"refs/heads/{ramo}"
    atual = entrega.git(*CREDENCIAL, "ls-remote", url, ref).partition("\t")[0]
    if atual == sha:
        return
    if atual != esperado:
        raise Recusa(f"o ramo {ramo} andou ou já existe com outro commit")
    try:
        entrega.git(*CREDENCIAL, "push", f"--force-with-lease={ref}:{esperado}", url, f"{sha}:{ref}")
    except subprocess.CalledProcessError as erro:
        raise Recusa(f"o GitHub recusou o push: {erro.stderr.strip()[-300:]}") from erro


def corpo_da_entrega(repo, pendencia, pacote):
    arquivo = pacote / "pr-body.md"
    if not arquivo.is_file() or not arquivo.stat().st_size:
        arquivo.write_text("Built by the implementer workflow.\n", encoding="utf-8")
    link = entrega.completar(arquivo, pendencia.sha)
    corpo = arquivo.read_text(encoding="utf-8").replace("/tmp/evidence/", f"{pacote / 'evidence'}/")
    rodape = (
        f"\n---\n\n{link} https://github.com/{repo}/issues/{pendencia.numero}\n\n"
        f"Built unattended by [this run]({url_da_execucao(repo, pendencia.execucao)}).\n"
    )
    arquivo.write_text(corpo + rodape, encoding="utf-8")
    return arquivo


def abrir_pr(repo, pendencia, pacote):
    ramo = f"agent/issue-{pendencia.numero}-{pendencia.execucao}"
    empurrar(repo, ramo, pendencia.sha, "")
    filtro = ("--json", "url", "--jq", ".[0].url // empty")
    if aberta := gh("pr", "list", "--repo", repo, "--head", ramo, "--state", "open", *filtro).strip():
        return aberta
    corpo = corpo_da_entrega(repo, pendencia, pacote)
    comando = ["pr", "create", "--repo", repo, "--base", "main", "--head", ramo]
    comando += ["--title", pendencia.item["title"], "--body-file", str(corpo)]
    fotos = [parte for foto in sorted((pacote / "evidence").glob("*.png")) for parte in ("--attach", str(foto))]
    try:
        return gh(*comando, *fotos).strip()
    except subprocess.CalledProcessError:
        if not fotos:
            raise
        return gh(*comando).strip()


def atualizar_pr(repo, pr, pendencia, pacote):
    empurrar(repo, pr["head"]["ref"], pendencia.sha, pendencia.base)
    resposta = pacote / "pr-reply.md"
    if resposta.is_file() and resposta.stat().st_size:
        origem = url_da_execucao(repo, pendencia.execucao)
        with resposta.open("a", encoding="utf-8") as arquivo:
            arquivo.write(f"\n---\n\nPublicado com o sim do dono: [logs]({origem}).\n")
        gh("pr", "comment", str(pr["number"]), "--repo", repo, "--body-file", str(resposta))
    return f"https://github.com/{repo}/pull/{pr['number']}"


def ambiente_do_registro(cliente, pendencia, pr, temporaria):
    repo = cliente.repositorio
    ambiente = dict(os.environ, GITHUB_REPOSITORY=repo, GH_REPO=repo, RAIZ=str(RAIZ), SEM_RESERVA="sim")
    ambiente |= dict(PR_NUMBER=str(pendencia.numero), HEAD_SHA=pendencia.base, LEFT_SHA=pendencia.sha)
    ambiente |= dict(GITHUB_RUN_ID=pendencia.execucao, RUN_URL=url_da_execucao(repo, pendencia.execucao))
    ambiente["GITHUB_OUTPUT"] = str(temporaria / "saida")
    if token := getattr(cliente, "token", None):
        ambiente["GITHUB_TOKEN"] = token
    if autor := (pr.get("user") or {}).get("login"):
        ambiente["PR_AUTHOR"] = autor
    return ambiente


def registrar_pacote(ambiente, pacote):
    comando = [sys.executable, "-P", "-m", "scripts.fabrica.registro_do_revisor", str(pacote)]
    return subprocess.run(comando, env=dict(ambiente, PYTHONPATH=ambiente["RAIZ"]), check=False).returncode


def registrar_a_revisao(cliente, pendencia, pr, pacote):
    ambiente = ambiente_do_registro(cliente, pendencia, pr, pacote.parent)
    if registrar_pacote(ambiente, pacote):
        numero = pendencia.numero
        cliente.pedir("POST", f"issues/{numero}/labels", {"labels": [estado.BLOQUEIO]})
        texto = f"O registro da revisão de `{pendencia.sha}` falhou ao rodar. Nenhuma revisão nova é pedida; chief: confira."
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})


def entregar(cliente, pendencia, pr, temporaria):
    repo = cliente.repositorio
    pacote, clone = temporaria / "delivery", temporaria / "repo"
    baixar(repo, pendencia.execucao, pacote)
    entrega.git(*CREDENCIAL, "clone", "-q", "--no-checkout", remoto(repo), str(clone))
    with contextlib.chdir(clone):
        if abrir(pacote, pendencia.base) != pendencia.sha:
            raise Recusa("o commit do artefato não é o do comentário")
        if not pr:
            return abrir_pr(repo, pendencia, pacote)
        url = atualizar_pr(repo, pr, pendencia, pacote)
        if (pacote / "review-findings.json").is_file():
            registrar_a_revisao(cliente, pendencia, pr, pacote)
        return url


def registrar_fala(cliente, pendencia, fala):
    numero = pendencia.numero
    corpo = (
        f"{PUBLICADO.format(pendencia.sha)}\nO dono autorizou publicar o commit `{pendencia.sha}`:\n\n"
        f"> {fala}\n\nIsto não vale como o sim da mescla."
    )
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": corpo})
    cliente.pedir("DELETE", f"issues/{numero}/labels/{estado.PESSOA}")


def publicar(cliente, pendencia, fala, ambiente):
    if ambiente.get("GITHUB_ACTIONS"):
        raise Recusa("o sim de publicar não roda no Actions")
    fala = fala.strip()
    if not fala or "\n" in fala:
        raise Recusa("passe a fala do dono, numa linha só")
    if pendencia.item["state"] != "open":
        raise Recusa("a issue ou PR não está aberta")
    pr = pr_parada(cliente, pendencia)
    conferir_execucao(cliente, pendencia, pr)
    try:
        with tempfile.TemporaryDirectory() as temporaria:
            url = entregar(cliente, pendencia, pr, Path(temporaria).resolve())
    except subprocess.CalledProcessError as erro:
        raise Recusa(f"a publicação falhou: {(erro.stderr or '').strip()[-300:]}") from erro
    if pr:
        entrega.tentar_revincular(cliente, pendencia.numero, pendencia.execucao, pendencia.sha)
    registrar_fala(cliente, pendencia, fala)
    return url
