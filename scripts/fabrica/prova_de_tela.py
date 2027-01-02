import json
import logging
import os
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
    yield `${JSON.stringify([data.name, situacao(type, data)])}\\n`;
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
        marcas = ("-e", '"--test"', "-e", Path(arquivo).name)
        git("grep", "-qF", "--all-match", *marcas, commit, "--", ":(glob)scripts/**/test_*.py")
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
        ditos[nome] = ERRO if nome in ditos else estado
    return ditos


def comparar(antes, depois, saida):
    antes, depois = estados(antes), estados(depois)
    inteiro = saida == 0 and bool(depois) and set(depois.values()) == {PASSOU}
    if inteiro and any(estado == ASSERCAO and depois.get(nome) == PASSOU for nome, estado in antes.items()):
        return ASSERCAO, PASSOU
    ja_passava = bool(antes) and set(antes.values()) == {PASSOU}
    return PASSOU if ja_passava else ERRO, PASSOU if inteiro else ERRO


def medir(arquivo, base, ponta, eco=None):
    if not roda_na_suite(ponta, arquivo):
        return FORA_DA_SUITE, FORA_DA_SUITE
    antes, _ = executar(base, arquivo, ponta, eco)
    depois, saida = executar(ponta, arquivo, ponta, eco)
    return comparar(antes, depois, saida)


def falhava_e_passa(arquivo, base, ponta):
    return medir(arquivo, base, ponta) == (ASSERCAO, PASSOU)
