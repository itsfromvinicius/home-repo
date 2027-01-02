import json
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path

from scripts.fabrica.entrega import git

VITEST = ".sandcastle"
PRAZO_S = 60
PASSOU, ASSERCAO, ERRO = "passou", "asserção", "erro"
FORA_DA_SUITE = "fora da suíte"
RELATOR = """const situacao = (tipo, dados) => {
  if (tipo === "test:pass") return "passou";
  return dados.details.error.cause?.code === "ERR_ASSERTION" ? "asserção" : "erro";
};

export default async function* relator(eventos) {
  for await (const { type, data } of eventos) {
    if (type !== "test:pass" && type !== "test:fail") continue;
    if (data.details.type === "suite" || data.skip !== undefined || data.todo !== undefined) continue;
    yield `${JSON.stringify([`${data.line} ${data.name}`, situacao(type, data)])}\\n`;
  }
}
"""


def do_vitest(arquivo):
    return arquivo.startswith(f"{VITEST}/agent-workflows/") and arquivo.endswith(".test.ts")


def roda_na_suite(commit, arquivo):
    try:
        git("cat-file", "-e", f"{commit}:{arquivo}")
        if do_vitest(arquivo):
            return True
        if not (arquivo.startswith("scripts/") and arquivo.endswith((".test.cjs", ".test.mjs"))):
            return False
    except subprocess.CalledProcessError:
        return False
    return any(roda_daqui(commit, Path(arquivo), pasta) for pasta in Path(arquivo).parents[:-1])


def roda_daqui(commit, arquivo, pasta):
    partes = [f'["/]{re.escape(parte)}["/]' for parte in arquivo.relative_to(pasta).parts]
    marcas = [um for marca in ('"--test"', *partes) for um in ("-e", marca)]
    try:
        git("grep", "-qE", "--all-match", *marcas, commit, "--", f":(glob){pasta.as_posix()}/test_*.py")
    except subprocess.CalledProcessError:
        return False
    return True


def comando(arquivo):
    return f"vitest run {arquivo}" if do_vitest(arquivo) else f"node --test {arquivo}"


def casos_do_node(recibo):
    return [json.loads(linha) for linha in recibo.read_text(encoding="utf-8").splitlines()]


def casos_do_vitest(recibo):
    casos = []
    for suite in json.loads(recibo.read_text(encoding="utf-8"))["testResults"]:
        for um in suite["assertionResults"]:
            if um["status"] == "passed":
                casos.append((um["fullName"], PASSOU))
            elif um["status"] == "failed":
                falhas = um["failureMessages"]
                afirmou = falhas and all(falha.startswith("AssertionError") for falha in falhas)
                casos.append((um["fullName"], ASSERCAO if afirmou else ERRO))
    return casos


def linha_de_comando(destino, arquivo, recibo):
    if not do_vitest(arquivo):
        relator = recibo.with_name("relator.mjs")
        relator.write_text(RELATOR, encoding="utf-8")
        relatores = (f"--test-reporter={relator}", f"--test-reporter-destination={recibo}")
        eco = ("--test-reporter=spec", "--test-reporter-destination=stderr")
        return ["node", "--test", *relatores, *eco, arquivo]
    modulos = Path(os.environ.get("GITHUB_WORKSPACE", "."), VITEST, "node_modules").resolve()
    Path(destino, VITEST, "node_modules").symlink_to(modulos)
    raiz = Path(destino, VITEST)
    relatores = ("--reporter=default", "--reporter=json", f"--outputFile.json={recibo}")
    alvo = Path(arquivo).relative_to(VITEST).as_posix()
    return [str(modulos / ".bin/vitest"), "run", "--root", str(raiz), "--no-cache", *relatores, alvo]


def executar(head, arquivo, origem, eco=None):
    with tempfile.TemporaryDirectory() as pasta:
        destino, recibo = Path(pasta, "repo"), Path(pasta, "resultado.json")
        git("worktree", "add", "--quiet", "--detach", str(destino), head)
        try:
            git("-C", str(destino), "checkout", origem, "--", arquivo)
            feito = subprocess.run(
                linha_de_comando(destino, arquivo, recibo),
                cwd=destino,
                env={"PATH": os.environ["PATH"], "HOME": pasta, "TMPDIR": pasta},
                stdout=eco or subprocess.DEVNULL,
                stderr=eco or subprocess.DEVNULL,
                timeout=PRAZO_S,
                check=False,
            )
            casos = casos_do_vitest(recibo) if do_vitest(arquivo) else casos_do_node(recibo)
            return casos, feito.returncode
        except (subprocess.TimeoutExpired, OSError, ValueError, KeyError) as erro:
            logging.warning("o teste %s não rodou: %s", arquivo, type(erro).__name__)
            return [], None
        finally:
            git("worktree", "remove", "--force", str(destino))


def estados(casos):
    ditos = {}
    for nome, estado in casos:
        ditos.setdefault(nome, []).append(estado)
    return ditos


def afirmou_antes(antes, depois):
    for nome, vistos in estados(antes).items():
        if ASSERCAO in vistos and ERRO not in vistos and len(depois.get(nome, ())) == len(vistos):
            return True
    return False


def todos_passaram(casos):
    return bool(casos) and all(estado == PASSOU for _, estado in casos)


def comparar(antes, depois, saida):
    inteiro = saida == 0 and todos_passaram(depois)
    if inteiro and afirmou_antes(antes, estados(depois)):
        return ASSERCAO, PASSOU
    return PASSOU if todos_passaram(antes) else ERRO, PASSOU if inteiro else ERRO


def medir(arquivo, base, ponta, eco=None):
    if not roda_na_suite(ponta, arquivo):
        return FORA_DA_SUITE, FORA_DA_SUITE
    antes, _ = executar(base, arquivo, ponta, eco)
    depois, saida = executar(ponta, arquivo, ponta, eco)
    return comparar(antes, depois, saida)


def falhava_e_passa(arquivo, base, ponta):
    return medir(arquivo, base, ponta) == (ASSERCAO, PASSOU)
