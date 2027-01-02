import datetime
import json
import os
import re
import shlex
import subprocess
import sys

SAIDA = "SUITE_AQUI"
A_PEDIDO = "suite-a-pedido.yml"
ESPERA_DO_GH = 4
ATRIBUICAO = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
HEREDOC = re.compile(r"(?m)^(.*?)<<-?[ \t]*(['\"]?)(\w+)\2(.*)\n((?:.*\n)*?)[ \t]*\3[ \t]*$")
PALAVRAS = {
    "if",
    "then",
    "do",
    "else",
    "elif",
    "while",
    "until",
    "!",
    "{",
    "time",
    "nohup",
    "command",
    "exec",
    "setsid",
    "sudo",
}
COM_VALOR = {
    "nice": {"-n"},
    "ionice": {"-c", "-n"},
    "env": {"-u"},
    "stdbuf": {"-i", "-o", "-e"},
    "flock": {"-w", "-E"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "xvfb-run": {"-s", "-n"},
    "systemd-run": {"-p", "-E", "-u", "--unit", "--property", "--setenv"},
}


def sem_heredoc(texto):
    def trocar(achado):
        antes, depois, corpo = achado[1], achado[4], achado[5]
        para_o_shell = re.search(r"(?:^|[\s;&|(])(?:bash|sh)(?:\s|$)", antes)
        return antes + depois + ("\n" + corpo if para_o_shell else "")

    return HEREDOC.sub(trocar, texto)


def partes(texto):
    texto = sem_heredoc(texto.replace("\\\n", " "))
    texto = re.sub(r"(?m)^[ \t]*#.*$|(?<=[ \t])#[^'\"\n]*$", "", texto)
    leitor = shlex.shlex(texto, posix=True, punctuation_chars="();<>|&\n")
    leitor.whitespace = " \t\r"
    leitor.commenters = ""
    leitor.whitespace_split = True
    return leitor


def comandos(texto):
    atual, pular = [], False
    for parte in partes(texto):
        if pular:
            pular = False
        elif not parte or not set(parte) <= set("();<>|&\n"):
            atual.append(parte)
        elif "<" in parte or ">" in parte:
            if atual and atual[-1].isdigit():
                atual.pop()
            pular = True
        else:
            yield atual
            atual = []
            yield from ([marca] for marca in parte if marca in "()")
    yield atual


def no_texto(texto, pasta, env):
    env, pilha = dict(env), []
    for argv in comandos(texto):
        if argv == ["("]:
            pilha.append(pasta)
        elif argv == [")"]:
            pasta = pilha.pop() if pilha else pasta
        elif argv[:1] == ["cd"]:
            destino = os.path.expanduser(os.path.expandvars(argv[-1] if len(argv) > 1 else "~"))
            pasta = os.path.join(pasta, destino) if pasta else None
        elif argv[:1] == ["export"]:
            env.update(dict(m.groups() for m in map(ATRIBUICAO.fullmatch, argv[1:]) if m))
        else:
            yield from no_argv(argv, pasta, env)


def sem_opcoes(argv, com_valor):
    while argv and argv[0].startswith("-"):
        if argv[0] == "--":
            return argv[1:]
        argv = argv[2 if argv[0] in com_valor else 1 :]
    return argv


def desembrulhado(argv, env):
    while argv:
        nome, atribuicao = os.path.basename(argv[0]), ATRIBUICAO.fullmatch(argv[0])
        if atribuicao:
            env[atribuicao[1]] = atribuicao[2]
            argv = argv[1:]
        elif nome in PALAVRAS:
            argv = argv[1:]
        elif nome in COM_VALOR:
            argv = sem_opcoes(argv[1:], COM_VALOR[nome])
            if nome in ("timeout", "flock"):
                argv = argv[1:]
        else:
            break
    return argv


def no_argv(argv, pasta, env):
    env = dict(env)
    argv = desembrulhado(list(argv), env)
    if not argv or not pasta:
        return
    nome, resto = os.path.basename(argv[0]), argv[1:]
    if nome in ("bash", "sh", "zsh"):
        for i, opcao in enumerate(resto[:-1]):
            if re.fullmatch(r"-[a-z]*c[a-z]*", opcao):
                yield from no_texto(resto[i + 1], pasta, env)
                return
    elif nome == "eval":
        yield from no_texto(" ".join(resto), pasta, env)
    elif nome == "freios.py":
        yield from dos_freios(resto, pasta, env)
    elif re.fullmatch(r"(python[\d.]*|py)(\.exe)?", nome):
        yield from do_python(resto, pasta, env)


def do_python(argv, pasta, env):
    while argv and argv[0].startswith("-") and argv[0] not in ("-m", "-c"):
        argv = argv[2 if argv[0] in ("-X", "-W") else 1 :]
    if argv[:1] == ["-m"]:
        yield from do_modulo(argv[1:], pasta, env)
    elif argv and argv[0] != "-c":
        yield from do_script(argv, pasta, env)


def do_modulo(argv, pasta, env):
    modulo, resto = argv[0] if argv else "", argv[1:]
    if modulo == "unittest":
        yield from do_unittest(resto, pasta, env)
    elif modulo == "scripts.freios.nucleos" and not {"-h", "--help"} & set(resto):
        yield pasta, None, env
    elif modulo in ("scripts.freios.freios", "scripts.freios.principal", "freios"):
        yield from dos_freios(resto, pasta, env)


def do_script(argv, pasta, env):
    nome, resto = os.path.basename(argv[0]), argv[1:]
    if nome == "freios.py":
        yield from dos_freios(resto, pasta, env)
    elif nome == "crew.py" and resto[:1] == ["pesado"]:
        yield from no_argv(sem_opcoes(resto[1:], {"--prioridade", "--max"}), pasta, env)


def opcoes(argv, com_valor):
    valores, soltos = {}, []
    partes = iter(argv)
    for parte in partes:
        nome, igual, valor = parte.partition("=")
        if not parte.startswith("-"):
            soltos.append(parte)
        elif nome in com_valor:
            valores.setdefault(com_valor[nome], []).append(valor if igual else next(partes, ""))
        else:
            valores[nome] = [""]
    return valores, soltos


def do_unittest(argv, pasta, env):
    descobre = argv[:1] == ["discover"]
    curtas = {
        "-s": "s",
        "--start-directory": "s",
        "-p": "p",
        "--pattern": "p",
        "-t": "t",
        "--top-level-directory": "t",
        "-k": "k",
    }
    valores, soltos = opcoes(argv[1:] if descobre else argv, curtas)
    if {"-h", "--help", "k"} & set(valores):
        return
    if not descobre and soltos:
        if any(alvo in ("scripts.freios.partes", "scripts/freios/partes.py") for alvo in soltos):
            yield pasta, None, env
        return
    inicio = valores.get("s", soltos[:1] or ["."])[-1]
    padrao = valores.get("p", soltos[1:2] or ["test*.py"])[-1]
    if padrao == "test*.py":
        yield pasta, os.path.join(pasta, inicio), env


def dos_freios(argv, pasta, env):
    valores, _ = opcoes(argv, {"--so": "so", "--raiz": "raiz", "--repo": "repo", "--base": "base"})
    if "--tudo" not in valores or {"--sem-testes", "-h", "--help", "repo"} & set(valores):
        return
    if "testes" in valores.get("so", ["testes"]):
        yield os.path.join(pasta, valores.get("raiz", ["."])[-1]), None, env


def saida_de(comando, pasta, espera=3):
    feito = subprocess.run(comando, cwd=pasta, capture_output=True, text=True, timeout=espera, check=False)
    return feito.stdout.strip() if feito.returncode == 0 else None


def raiz_do_home_repo(pasta, inicio):
    raiz = saida_de(["git", "rev-parse", "--show-toplevel"], pasta)
    if not raiz or (inicio and os.path.realpath(inicio) != os.path.realpath(raiz)):
        return None
    origem = saida_de(["git", "remote", "get-url", "origin"], raiz) or ""
    return raiz if re.search(r"[/:]home-repo(\.git)?/?$", origem) else None


def tem(raiz, ref):
    return saida_de(["git", "cat-file", "-e", ref], raiz) is not None


def falta_no_ci(raiz, enviado):
    faltas = []
    if saida_de(["git", "rev-list", "--count", f"{enviado}..HEAD"], raiz) != "0":
        faltas.append("há commit sem push")
    if saida_de(["git", "status", "--porcelain"], raiz):
        faltas.append("há arquivo sem commit")
    return f"Atenção: {' e '.join(faltas)}, e o CI ainda não viu isso.\n" if faltas else ""


def onde_rodar(raiz):
    branch = saida_de(["git", "symbolic-ref", "--short", "HEAD"], raiz)
    if not branch:
        return None
    resposta = saida_de(
        ["gh", "pr", "list", "--head", branch, "--state", "open", "--limit", "1", "--json", "number,headRefOid"],
        raiz,
        ESPERA_DO_GH,
    )
    if resposta is None:
        return None
    prs = json.loads(resposta)
    if prs:
        numero = prs[0]["number"]
        return (
            f"{falta_no_ci(raiz, prs[0]['headRefOid'])}Ela roda no CI da PR #{numero}: faça commit e `git push`, e acompanhe com "
            f"`gh pr checks {numero} --watch`. Se o CI já roda neste commit, acompanhe esse, sem pedir outra rodada."
        )
    return a_pedido(raiz, branch)


def a_pedido(raiz, branch):
    fluxo, enviada = f".github/workflows/{A_PEDIDO}", f"origin/{branch}"
    if not tem(raiz, f"origin/main:{fluxo}") or not tem(raiz, enviada):
        return None
    falta = falta_no_ci(raiz, enviada)
    if not tem(raiz, f"{enviada}:{fluxo}"):
        falta += f"A branch enviada ainda não tem {A_PEDIDO}: junte a main (`git merge origin/main`) e dê `git push` antes.\n"
    return (
        f"{falta}Ela roda no GitHub Actions a pedido. Veja antes se já há uma rodada, porque pedir de novo cancela a anterior: "
        f"`gh run list --workflow {A_PEDIDO} --branch {branch}`. Se não há: `gh workflow run {A_PEDIDO} --ref {branch}`, "
        "e acompanhe com `gh run watch <id da lista>`."
    )


def registrar_saida(estado, **campos):
    linha = dict(at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"), **campos)
    os.makedirs(os.path.join(estado, "_log"), exist_ok=True)
    with open(os.path.join(estado, "_log", "suite-aqui.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def julgar(achadas, comando, onde, estado):
    for pasta, inicio, env in achadas:
        if env.get("CREW_CHIEF_AQUI") != "1":
            continue
        raiz = raiz_do_home_repo(pasta, inicio)
        if not raiz:
            continue
        motivo = env.get(SAIDA, "").strip()
        if motivo:
            registrar_saida(
                estado,
                worker=env.get("CREW_AGENT_NAME") or "chief",
                onde=onde,
                pasta=raiz,
                motivo=motivo,
                comando=comando[:500],
            )
            continue
        caminho = onde_rodar(raiz)
        if caminho:
            return (
                "A suíte inteira do home-repo não roda na VPS.\n"
                + caminho
                + "\nTeste focado, por módulo ou classe, segue liberado aqui."
                f'\nSe o CI não serve para este caso, diga o motivo na frente do comando: `{SAIDA}="motivo" <comando>` (fica registrado).'
            )
    return None


def recusa_do_argv(argv, pasta, estado):
    try:
        return julgar(no_argv(argv, pasta, os.environ), shlex.join(argv), "pesado", estado)
    except Exception:
        return None


def recusa_do_texto(texto, pasta, estado):
    try:
        return julgar(no_texto(texto, pasta, os.environ), texto, "agente", estado)
    except Exception:
        return None


def pasta_do_estado():
    ficha = os.environ.get("CREW_STATE_FILE")
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get("CREW_STATE_DIR") or (
        os.path.dirname(os.path.dirname(ficha)) if ficha else os.path.join(raiz, "state", "crew")
    )


if __name__ == "__main__":
    pedido = json.load(sys.stdin)
    print(recusa_do_texto(pedido["comando"], pedido["pasta"], pasta_do_estado()) or "", end="")
