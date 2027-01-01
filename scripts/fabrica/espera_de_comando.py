import json
import math
import re
import shlex
import sys
import unicodedata
from pathlib import Path

MAXIMO_DE_MODULOS = 10
MAXIMO_DE_SLEEP_S = 60
VOLTAS_DO_LACO = 10
PEDIDO = Path("/var/lib/fabrica-pedido.md")
DECLARACAO = re.compile(r"^medir a suite: sim\s*$", re.MULTILINE)
SAIDA = "Rode só os testes do que mudou (`python3 -m unittest <módulos afetados>`) e deixe o resto para o CI."
MUITOS = f"Recusado antes de começar: mais de {MAXIMO_DE_MODULOS} módulos de teste, ou uma lista sem tamanho. {SAIDA}"
LONGO = (
    f"Recusado: `sleep` acima de {MAXIMO_DE_SLEEP_S} s (em laço, conta {VOLTAS_DO_LACO} vezes). Não espere parado: rode o comando em primeiro plano, "
    f"com `timeout` na própria chamada. {SAIDA}"
)
PONTUACAO = "();<>|&\n"
ANTES_DO_PROGRAMA = set("do then else elif if while until ! { } time nohup env nice stdbuf setsid exec sudo".split())
UNIDADES = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
HEREDOC = re.compile(r"(<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*\n).*?^[ \t]*\3[ \t]*$", re.MULTILINE | re.DOTALL)
ASPAS_OU_COMENTARIO = re.compile(r"""('[^']*'|"(?:\\.|[^"\\])*"|\\.)|(?<![^\s;|&()])#[^\n]*""", re.DOTALL)


def palavras(comando):
    texto = HEREDOC.sub(r"\1", comando.replace("\\\n", " "))
    texto = ASPAS_OU_COMENTARIO.sub(lambda achado: achado[1] or "", texto)
    leitor = shlex.shlex(texto, posix=True, punctuation_chars=PONTUACAO)
    leitor.whitespace, leitor.whitespace_split, leitor.commenters = " \t\r", True, ""
    return list(leitor)


def comandos(comando):
    atual, redireciona = [], False
    for palavra in [*palavras(comando), "\n"]:
        if set(palavra) <= set(PONTUACAO) and palavra:
            redireciona = "<" in palavra or ">" in palavra
            if redireciona and atual and atual[-1].isdigit():
                atual.pop()
            elif not redireciona and atual:
                yield atual
                atual = []
        elif redireciona:
            redireciona = False
        else:
            atual.append(palavra)


def programa(partes):
    for indice, parte in enumerate(partes):
        nome = parte.rsplit("/", 1)[-1]
        if nome == "timeout" or nome in ANTES_DO_PROGRAMA:
            continue
        if not re.fullmatch(r"\w+=.*|-.*|[0-9.]+[smhd]?|[A-Z]+", parte):
            return nome, partes[indice + 1 :]
    return "", []


def do_xargs(argumentos):
    indice = 0
    while indice < len(argumentos) and argumentos[indice].startswith("-"):
        indice += 2 if argumentos[indice] in ("-P", "-n", "-I", "-L", "-d", "-a", "-E", "-s") else 1
    return argumentos[indice:]


def nomes_de_teste(argumentos, com_valor):
    nomes, pular = [], False
    for argumento in argumentos:
        if not pular and not argumento.startswith("-"):
            nomes.append(argumento)
        pular = argumento in com_valor
    return nomes


def modulos_do_unittest(argumentos):
    if {"-h", "--help"} & set(argumentos):
        return set()
    nomes = nomes_de_teste(argumentos, ("-k",))
    if not nomes or "discover" in nomes or any(re.search(r"[$*?`{]", nome) for nome in nomes):
        return {math.inf}
    return {re.sub(r"(\.test_\w+?)\..*", r"\1", nome) for nome in nomes}


def modulos_do_pytest(argumentos):
    nomes = nomes_de_teste(argumentos, ("-k", "-m", "-n"))
    if not nomes or any(".py" not in nome or re.search(r"[$*?`{]", nome) for nome in nomes):
        return {math.inf}
    return {nome.split("::")[0] for nome in nomes}


def modulos_do_python(argumentos):
    for indice, argumento in enumerate(argumentos):
        resto = argumentos[indice + 1 :]
        if argumento == "-m" and resto:
            if resto[0] == "unittest":
                return modulos_do_unittest(resto[1:])
            if resto[0] == "pytest":
                return modulos_do_pytest(resto[1:])
            argumento, resto = resto[0].replace(".", "/") + ".py", resto[1:]
        if argumento.endswith(".py"):
            suite = argumento.endswith("freios/freios.py") and "--tudo" in resto and "--sem-testes" not in resto
            return {math.inf} if suite else set()
    return set()


def segundos(argumentos):
    total = 0
    for argumento in argumentos:
        if argumento in ("inf", "infinity"):
            return math.inf
        medida = re.fullmatch(r"([0-9]*\.?[0-9]+)([smhd]?)", argumento)
        total += float(medida[1]) * UNIDADES[medida[2]] if medida else 0
    return total


def medir(partes, em_lote=False):
    nome, argumentos = programa(partes)
    if nome == "xargs":
        return medir(do_xargs(argumentos), True)
    if nome in ("bash", "sh", "zsh"):
        for indice, argumento in enumerate(argumentos[:-1]):
            if re.fullmatch(r"-\w*c", argumento):
                return somar(argumentos[indice + 1], em_lote)
    if nome == "sleep":
        return set(), segundos(argumentos)
    modulos = set()
    if re.fullmatch(r"python[0-9.]*", nome):
        modulos = modulos_do_python(argumentos)
    elif nome == "pytest":
        modulos = modulos_do_pytest(argumentos)
    return ({math.inf} if modulos and em_lote else modulos), 0


def abre_ou_fecha_laco(partes):
    for parte in partes:
        if parte in ("for", "while", "until"):
            return 1
        if parte not in ANTES_DO_PROGRAMA:
            return -1 if parte == "done" else 0
    return 0


def somar(comando, em_lote=False):
    modulos, espera, lacos = set(), 0, 0
    for partes in comandos(comando):
        lacos += abre_ou_fecha_laco(partes)
        novos, tempo = medir(partes, em_lote)
        modulos |= novos
        espera += tempo * VOLTAS_DO_LACO if lacos > 0 else tempo
    return modulos, espera


def recusa(comando):
    try:
        modulos, espera = somar(comando)
    except ValueError:
        return ""
    if math.inf in modulos or len(modulos) > MAXIMO_DE_MODULOS:
        return MUITOS
    return LONGO if espera > MAXIMO_DE_SLEEP_S else ""


def pede_a_medida(pedido):
    try:
        texto = pedido.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return bool(DECLARACAO.search(sem_acento.lower()))


def decidir(entrada, pedido, erro):
    try:
        comando = json.loads(entrada)["tool_input"]["command"]
        motivo = recusa(comando)
    except (ValueError, KeyError, TypeError, AttributeError):
        return 0
    if not motivo or pede_a_medida(pedido):
        return 0
    print(motivo, file=erro)
    return 2


if __name__ == "__main__":
    sys.exit(decidir(sys.stdin.read(), PEDIDO, sys.stderr))
