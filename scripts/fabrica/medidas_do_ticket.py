import json
import subprocess
import sys

from scripts.freios.contexto import TEMPO_MEDIDO

CITACOES = ("scripts.freios.partes", "tempos.json")
ARQUIVO = "ticket-tempos.txt"
BUSCA = ("--workflow", "freios.yml", "--branch", "main", "--event", "push", "--status", "success", "--limit", "1")
CAMPOS = "databaseId,conclusion,headBranch,event"
PRAZO_EM_SEGUNDOS = 120


def gh(*argumentos):
    return subprocess.run(
        ["gh", *argumentos],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        timeout=PRAZO_EM_SEGUNDOS,
    ).stdout


def rodada_verde(repo):
    for rodada in json.loads(gh("run", "list", "--repo", repo, *BUSCA, "--json", CAMPOS)):
        if (rodada["conclusion"], rodada["headBranch"], rodada["event"]) == ("success", "main", "push"):
            return rodada["databaseId"]
    return None


def baixar(repo, destino):
    numero = rodada_verde(repo)
    if numero is None:
        return "Não há medidas do CI: nenhuma rodada verde de freios.yml na main por push."
    medidas = [achado[0] for achado in TEMPO_MEDIDO.finditer(gh("run", "view", str(numero), "--repo", repo, "--log"))]
    if not medidas:
        return f"Não há medidas do CI: o log da rodada {numero} de freios.yml não tem linhas de tempo."
    destino.write_text("\n".join([str(numero), *medidas]) + "\n", encoding="utf-8")
    return f"As medidas do CI estão em {destino}, tiradas da rodada {numero} de freios.yml na main."


def anexar(texto, repo, pasta):
    if not any(citacao in texto for citacao in CITACOES):
        return texto
    try:
        frase = baixar(repo, pasta / ARQUIVO)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as erro:
        sys.stderr.write(f"::warning::medidas do CI não lidas: {type(erro).__name__}\n")
        frase = "Não há medidas do CI: a leitura da rodada de freios.yml falhou."
    return f"{texto}\n{frase}\n"
