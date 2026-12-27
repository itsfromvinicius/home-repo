import base64
import json
import os
import re
import subprocess
import time
from pathlib import Path

from scripts.fabrica import conferencia, entrada, entrega, falha, foto, porta, porteiro, veredito
from scripts.fabrica.agente import proibidos
from scripts.fabrica.comum import (
    CONSERTOS,
    CORRIGIR,
    FEITO,
    HUMANO,
    PARADA,
    ROBO,
    Recusa,
    chamar_a_conferencia,
    comentar,
    gh,
    git,
    paginas,
    saida,
    trocar_etiqueta,
)

REVISAR, PAUSA_S, ESPERA_DO_HEAD_S, MAXIMO_DO_CORPO = "agent:review", 5, 120, 60_000
DE_TESTE = re.compile(
    r"(?:^|/)(?:tests?|e2e|__tests__)/|(?:^|/)(?:test_[^/]*|[^/]*_test|conftest)\.py$|\.(?:test|spec)\.\w+$",
    re.IGNORECASE,
)
DE_LIMITE = re.compile(
    r"(?:^|/)(?:\.sandcastle/|limites\.json|excecoes\.json|equivalentes\.json|\.?eslint[^/]*|\.?ruff[^/]*|pyproject\.toml|setup\.cfg|tox\.ini|pytest\.ini|tsconfig[^/]*|package(?:-lock)?\.json|requirements[^/]*\.txt)",
    re.IGNORECASE,
)
CALA = re.compile(
    r"\bnoqa\b|type:\s*ignore|eslint-disable|@ts-(?:ignore|expect-error|nocheck)|\bnosec\b|pragma:\s*no cover|\bskip(?:If|Unless|Test)?\(|\.(?:skip|only|todo)\(|expectedFailure"
)
FIXAS = re.compile(r"(?im)^.*\b(?:door|close[sd]?|fix(?:e[sd])?|resolve[sd]?|part of)\b.*$")


def feitos(comentarios):
    meus = [um for um in comentarios if (um["user"]["login"], um["user"]["id"]) == ROBO]
    return sum(bool(FEITO.search(um["body"] or "")) for um in meus)


def ultimo_parecer(comentarios, head):
    meus = [um for um in comentarios if (um["user"]["login"], um["user"]["id"]) == ROBO]
    marcas = [marca for marca in (veredito.ler_marca(um["body"]) for um in meus) if marca and marca["head"] == head]
    return marcas[-1] if marcas else None


def desistir(repo, numero, motivo):
    comentar(repo, numero, f"Precisa de gente: {veredito.limpo(motivo)[:600]}")
    trocar_etiqueta(repo, numero, HUMANO)


def ler_a_pr(ambiente):
    repo = ambiente["GITHUB_REPOSITORY"]
    pr = gh(f"repos/{repo}/pulls/{ambiente['NUMERO']}")
    origem = ((pr["head"].get("repo") or {}).get("full_name") or "").lower()
    if pr["state"] != "open" or pr["base"]["ref"] != ambiente["PRINCIPAL"] or origem != repo.lower():
        raise Recusa("não é uma PR aberta da casa para a branch principal")
    if CORRIGIR not in {rotulo["name"] for rotulo in pr["labels"]}:
        raise Recusa(f"a PR não está em {CORRIGIR}")
    return pr


def o_que_quebrou(ambiente, comentarios, head):
    repo, corrida = ambiente["GITHUB_REPOSITORY"], ambiente.get("CORRIDA")
    if corrida:
        classe, log = falha.ler(repo, corrida)
        return classe, f"Os checks reprovaram. Fim do log de cada um:\n\n{log}"
    parecer = ultimo_parecer(comentarios, head)
    if parecer and parecer["veredito"] == veredito.ACHADOS:
        return falha.DEFEITO, "Achados do revisor:\n\n" + json.dumps(
            veredito.a_consertar(parecer["achados"]), ensure_ascii=False, indent=1
        )
    return falha.DEFEITO, "A PR tem conflito com a branch principal de agora."


def liberar(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"]
    if ambiente.get("GITHUB_RUN_ATTEMPT") != "1":
        raise Recusa("execução repetida à mão não vale")
    pr = ler_a_pr(ambiente)
    motivo = porteiro.do_teto({"teto": ambiente.get("FABRICA_TETO"), "hoje": entrada.execucoes_de_hoje(repo)})
    if motivo:
        comentar(
            repo,
            numero,
            f"O conserto não começou: {motivo}. Nenhuma tentativa foi gasta. Amanhã, rode `Corrigir a PR` com o número {numero}.",
        )
        return
    motivo = entrada.revisao_manual(repo, pr)
    if motivo:
        desistir(repo, numero, motivo)
        return
    comentarios = paginas(f"repos/{repo}/issues/{numero}/comments?per_page=100")
    classe, quebrou = o_que_quebrou(ambiente, comentarios, pr["head"]["sha"])
    if classe != falha.DEFEITO:
        comentar(
            repo,
            numero,
            f"O que falhou foi {classe}, não o código da PR: nenhuma tentativa foi gasta. Para voltar, ponha `agent:review`.",
        )
        trocar_etiqueta(repo, numero, PARADA)
        return
    vez = feitos(comentarios) + 1
    if vez > CONSERTOS:
        desistir(repo, numero, f"{CONSERTOS} consertos do agente e ainda não passou. Último motivo: {quebrou[-300:]}")
        return
    Path(ambiente["RUNNER_TEMP"], "quebrou.md").write_text(
        f"{quebrou}\n\n# {pr['title']}\n\n{pr['body'] or ''}", encoding="utf-8"
    )
    saida(ambiente, head=pr["head"]["sha"], ramo=pr["head"]["ref"], vez=vez, corpo=porta.marca_do_corpo(pr["body"]))


def mudados(antes, depois):
    campos = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", antes, depois).split("\0")
    return dict(zip(campos[1::2], campos[::2], strict=False))


def somadas(antes, depois, caminho):
    return {
        linha[1:]
        for linha in git("diff", "-U0", "--no-renames", antes, depois, "--", caminho).splitlines()
        if linha.startswith("+") and not linha.startswith("+++")
    }


def testes_perdidos(head, principal, da_pr, da_main):
    tinha = mudados(git("merge-base", principal, head).strip(), head)
    return {caminho for caminho in da_pr if caminho in tinha and caminho not in da_main and DE_TESTE.search(caminho)}


def afrouxa(head, principal, novo):
    da_pr, da_main = mudados(head, novo), mudados(principal, novo)
    do_agente = {caminho: cabecalho for caminho, cabecalho in da_pr.items() if caminho in da_main}
    ruins = set(
        proibidos("\0".join(campo for caminho, cabecalho in do_agente.items() for campo in (cabecalho, caminho)))
    )
    ruins |= {
        caminho
        for caminho, cabecalho in do_agente.items()
        if caminho.lower().startswith(porteiro.DA_FABRICA)
        or DE_LIMITE.search(caminho)
        or (DE_TESTE.search(caminho) and (not cabecalho.endswith(" A") or caminho.endswith("conftest.py")))
    }
    ruins |= {
        caminho
        for caminho in do_agente
        if any(CALA.search(linha) for linha in somadas(head, novo, caminho) & somadas(principal, novo, caminho))
    }
    return sorted(ruins | testes_perdidos(head, principal, da_pr, da_main))


def corpo_novo(pasta, pr, ambiente):
    arquivo = pasta / "corpo.md"
    if not arquivo.is_file():
        return None
    novo, velho = arquivo.read_text(encoding="utf-8"), pr["body"] or ""
    if porta.marca_do_corpo(velho) != ambiente["CORPO"]:
        raise Recusa("alguém mudou o corpo da PR durante o conserto")
    if FIXAS.findall(novo.replace("\r", "")) != FIXAS.findall(velho.replace("\r", "")):
        raise Recusa("o agente mexeu nas linhas Door, Closes ou Part of")
    if not novo.strip() or len(novo) > MAXIMO_DO_CORPO or veredito.tem_segredo(novo, ()):
        raise Recusa("o corpo novo está vazio, grande demais ou com cara de segredo")
    return novo


def trazer(pasta, head):
    if not (pasta / "commits.bundle").is_file():
        return head
    git("fetch", "-q", "--no-tags", str(pasta / "commits.bundle"), "HEAD")
    return git("rev-parse", "FETCH_HEAD").strip()


def sem_segredo(pasta, head):
    novo = trazer(pasta, head)
    try:
        entrega.conferir_commits(head, novo)
        entrega.texto(*pasta.glob("*.md"))
    except entrega.Recusa as erro:
        raise Recusa(str(erro)) from None
    return novo


def esperar_o_head(repo, numero, novo):
    fim = time.monotonic() + ESPERA_DO_HEAD_S
    while gh(f"repos/{repo}/pulls/{numero}")["head"]["sha"] != novo:
        if time.monotonic() > fim:
            raise Recusa("a PR não chegou ao commit do conserto")
        time.sleep(PAUSA_S)


def conferir_o_revisor(ambiente):
    novo, principal = ambiente["LEFT_SHA"], f"origin/{ambiente['BASE_REF']}"
    ruins = afrouxa(ambiente["HEAD_SHA"], principal, novo)
    if ruins:
        motivo = f"o conserto do revisor mexe no que não pode: {', '.join(ruins)[:300]}"
        with Path(ambiente["VEREDITO"]).open("a", encoding="utf-8") as arquivo:
            arquivo.write(f"\n**Não empurrado:** {motivo}. Precisa de gente.\n")
        raise Recusa(motivo)


def chamar_de_volta(ambiente, novo):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"]
    partida = conferencia.desde(ambiente["HEAD"], f"origin/{ambiente['PRINCIPAL']}", novo)
    if not foto.muda_a_tela(mudados(partida, novo)):
        chamar_a_conferencia(repo, ambiente["PRINCIPAL"], numero)
        return
    gh(
        f"repos/{repo}/issues/{numero}/labels",
        "--input",
        "-",
        entrada=json.dumps({"labels": [REVISAR]}),
        token=ambiente["FABRICA_TOKEN"],
    )


def empurrar(ambiente):
    repo, numero, head = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"], ambiente["HEAD"]
    pasta, pr = Path(ambiente["RUNNER_TEMP"], "conserto"), ler_a_pr(ambiente)
    if pr["head"]["sha"] != head:
        raise Recusa("a branch andou durante o conserto; nada foi empurrado")
    comentar(
        repo,
        numero,
        f"Conserto {ambiente['VEZ']} de {CONSERTOS} feito pelo agente. [Execução](https://github.com/{repo}/actions/runs/{ambiente['GITHUB_RUN_ID']})\n\n<!-- fabrica:conserto {head} -->",
    )
    novo = sem_segredo(pasta, head)
    corpo = corpo_novo(pasta, pr, ambiente)
    if novo == head and corpo is None:
        motivo = pasta / "motivo.md"
        desistir(
            repo,
            numero,
            "o agente não achou conserto permitido. "
            + (motivo.read_text(encoding="utf-8") if motivo.is_file() else ""),
        )
        return
    ruins = afrouxa(head, git("merge-base", f"origin/{ambiente['PRINCIPAL']}", novo).strip(), novo)
    if ruins:
        desistir(
            repo,
            numero,
            "o conserto só ficava verde mexendo em teste, freio ou limite, e não foi empurrado: "
            + ", ".join(ruins)[:300],
        )
        return
    if novo != head:
        senha = base64.b64encode(f"x-access-token:{ambiente['FABRICA_TOKEN']}".encode()).decode()
        chave = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {senha}",
        }
        subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "push",
                "-q",
                f"https://github.com/{repo}.git",
                f"{novo}:refs/heads/{pr['head']['ref']}",
            ],
            env={**os.environ, **chave},
            check=True,
        )
        esperar_o_head(repo, numero, novo)
    if corpo is not None:
        gh(
            f"repos/{repo}/pulls/{numero}",
            "--method",
            "PATCH",
            "--input",
            "-",
            entrada=json.dumps({"body": corpo}),
            token=ambiente["FABRICA_TOKEN"],
        )
    trocar_etiqueta(repo, numero, None)
    chamar_de_volta(ambiente, novo)


def falhou(ambiente):
    repo, numero = ambiente["GITHUB_REPOSITORY"], ambiente["NUMERO"]
    comentar(
        repo,
        numero,
        f"O conserto parou no meio, sem empurrar nada. Precisa de gente. [Execução](https://github.com/{repo}/actions/runs/{ambiente['GITHUB_RUN_ID']})",
    )
    trocar_etiqueta(repo, numero, PARADA)


PASSOS = {
    "conserto-liberar": liberar,
    "conserto-empurrar": empurrar,
    "conserto-falhou": falhou,
    "commits-do-revisor": conferir_o_revisor,
}
