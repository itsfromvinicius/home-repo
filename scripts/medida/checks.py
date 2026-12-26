import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from scripts.freios import principal
from scripts.freios.testes import ambiente_sem_git

EXEMPLOS = {
    "py": ("scripts/freios/links.py", "\nMEDIDA_DE_EXEMPLO = 1\n"),
    "ts": (".pi/extensions/crew-aviso.ts", "\nexport const medidaDeExemplo = 1;\n"),
    "md": ("AGENTS.md", "\nLinha de exemplo da medida.\n"),
}


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def cronometrar(argumentos, rodadas):
    tempos, codigos = [], []
    for _ in range(rodadas):
        inicio = time.perf_counter()
        resposta = subprocess.run([sys.executable, "scripts/freios/freios.py", *argumentos],
                                  env=ambiente_sem_git(), capture_output=True, check=False)
        tempos.append(round(time.perf_counter() - inicio, 3))
        codigos.append(resposta.returncode)
    return {"tempos": tempos, "codigos": codigos, "carga": round(os.getloadavg()[0], 2)}


def ids(verificacoes):
    return [v.ID for v in verificacoes if v.ID != "testes"]


def medir_tudo(rodadas):
    todas = ids(principal.POR_ARQUIVO + principal.DO_REPOSITORIO)
    return {nome: cronometrar(["--tudo", "--so", nome], rodadas) for nome in todas}


def medir_momento(modo, verificacoes, rodadas):
    medidas = {nome: cronometrar([modo, "--so", nome], rodadas) for nome in ids(verificacoes)}
    return {"cada": medidas, "junto": cronometrar([modo], rodadas)}


def medir_exemplo(tipo, rodadas):
    caminho, texto = EXEMPLOS[tipo]
    ponta = git("rev-parse", "HEAD")
    with Path(caminho).open("a", encoding="utf-8") as arquivo:
        arquivo.write(texto)
    git("add", caminho)
    no_commit = medir_momento("--commit", principal.NO_COMMIT, rodadas)
    git("-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "exemplo da medida")
    no_push = medir_momento("--push", principal.NO_PUSH, rodadas)
    git("reset", "-q", "--hard", ponta)
    return {"arquivo": caminho, "commit": no_commit, "push": no_push}


def main():
    analisador = argparse.ArgumentParser()
    analisador.add_argument("--rodadas", type=int, default=5)
    analisador.add_argument("--saida", required=True)
    args = analisador.parse_args()
    if git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("a árvore tem mudança: a medida desfaz arquivos, rode num clone limpo")
    medida = {
        "processadores": os.cpu_count(),
        "tudo": medir_tudo(args.rodadas),
        "exemplos": {tipo: medir_exemplo(tipo, args.rodadas) for tipo in EXEMPLOS},
    }
    Path(args.saida).write_text(json.dumps(medida, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
