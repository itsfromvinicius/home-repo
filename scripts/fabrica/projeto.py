import json
import os
import subprocess
import sys
import time
from pathlib import Path

from scripts.fabrica import entrada, entrega, porteiro

PERMITIDOS = ("docs/agents/", "testes/")
DO_PRODUTO = ("Testes rápidos", "Testes do complemento", "e2e", "Regras do Firestore", "Fábrica / Auditoria")
OBRIGATORIO = "Testes rápidos"
BONS = ("success", "skipped", "neutral")
RISCOS = ("BAIXA", "MÉDIA", "ALTA")


def recusa(chaves, paradas, issue):
    if chaves["fabrica"] != porteiro.LIGADA:
        return "a Fábrica está desligada"
    if chaves["projeto"] != porteiro.LIGADA:
        return "este projeto está desligado"
    if chaves["parada"] in paradas:
        return f"este projeto está parado pela etiqueta {chaves['parada']}"
    if issue["state"] != "open" or "pull_request" in issue:
        return "a issue não está aberta"
    return None


def fora_do_ensaio(nomes):
    return [nome for nome in nomes if not nome.startswith(PERMITIDOS)]


def situacao(checks):
    do_produto = [um for um in checks if um["name"].startswith(DO_PRODUTO)]
    falhas = [um["name"] for um in do_produto if um["status"] == "completed" and um["conclusion"] not in BONS]
    if falhas:
        return "falhou", falhas
    abertos = [um["name"] for um in do_produto if um["status"] != "completed"]
    if abertos or not any(um["name"] == OBRIGATORIO for um in do_produto):
        return "espera", abertos or [OBRIGATORIO]
    return "passou", []


def parecer(dados, head):
    if dados.get("risco") not in RISCOS or not isinstance(dados.get("achados"), list):
        raise entrega.Recusa("parecer fora do formato")
    achados = [(str(um["arquivo"]), str(um["oque"]), um["barra"] is not False) for um in dados["achados"]]
    veredito = "FINDINGS" if any(barra for _, _, barra in achados) else "CLEAN"
    linhas = [f"- `{arquivo}`{' (barra)' if barra else ''}: {oque}" for arquivo, oque, barra in achados]
    topo = [
        f"Veredito: {veredito}",
        f"Head: {head}",
        "Autor: implementador da Fábrica",
        "Revisor: revisor da Fábrica, em outra execução do modelo",
        f"Risco: {dados['risco']}",
    ]
    return "\n".join([*topo, "", str(dados.get("resumo", "")), "", *(linhas or ["Sem achados."])]) + "\n"


def liberar(ambiente):
    projeto, numero = ambiente["PROJETO"], ambiente["ISSUE"]
    marcas = entrada.gh(f"repos/{ambiente['GITHUB_REPOSITORY']}/issues/{ambiente['CONTROLE']}")["labels"]
    chaves = {"fabrica": ambiente["FABRICA"], "projeto": ambiente["CHAVE_DO_PROJETO"], "parada": ambiente["PARADA"]}
    motivo = recusa(chaves, [um["name"] for um in marcas], entrada.gh(f"repos/{projeto}/issues/{numero}"))
    if motivo:
        raise entrega.Recusa(motivo)
    if not entrada.gh(f"repos/{projeto}")["permissions"]["push"]:
        raise entrega.Recusa(f"a chave da Fábrica não escreve em {projeto}")
    issue = entrada.ler_issue(projeto, numero)
    if issue is None:
        raise entrega.Recusa("quem escreveu a issue não tem escrita no projeto")
    Path("/tmp/ticket.md").write_text(entrada.em_texto(issue), encoding="utf-8")
    base = entrada.gh(f"repos/{projeto}/commits/main")["sha"]
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write(f"base={base}\n")


def caminhos(base, head):
    nomes = entrega.mexidos_no_conserto(base, head)
    if not nomes or (fora := fora_do_ensaio(nomes)):
        raise entrega.Recusa(f"fora do que o ensaio aceita: {', '.join(fora)}" if nomes else "nenhum arquivo mudou")


def escrever_parecer(origem, head, destino):
    entrega.limpar_texto(Path(origem))
    texto = parecer(json.loads(Path(origem).read_text(encoding="utf-8")), head)
    Path(destino).write_text(texto, encoding="utf-8")


def vigiar(projeto, head, prazo="2400"):
    fim = time.monotonic() + int(prazo)
    while time.monotonic() < fim:
        lotes = entrada.gh(f"repos/{projeto}/commits/{head}/check-runs?per_page=100", "--paginate", "--slurp")
        estado, nomes = situacao([um for lote in lotes for um in lote["check_runs"]])
        if estado != "espera":
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
                saida.write(f"estado={estado}\nchecks={', '.join(nomes)}\n")
            return
        time.sleep(30)
    raise entrega.Recusa(f"os testes do projeto não terminaram a tempo: {', '.join(nomes)}")


PASSOS = {
    "liberar": lambda: liberar(os.environ),
    "caminhos": caminhos,
    "parecer": escrever_parecer,
    "vigiar": vigiar,
}


def main(argv):
    try:
        PASSOS[argv[0]](*argv[1:])
    except (entrega.Recusa, subprocess.CalledProcessError) as erro:
        print(f"::error::{erro}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
