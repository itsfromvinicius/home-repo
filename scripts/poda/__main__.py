import argparse
import sys
from pathlib import Path

from scripts.poda.diagnostico import diagnosticar
from scripts.poda.referencia import Recusa

SEM_PROVA = "inconclusivo: este comando não julga isso sem um teste comparativo."
RODAPE = (
    "Nada foi removido nem alterado. Candidato não é permissão para apagar: uma poda só entra com teste comparativo "
    "de comportamento, proteção e custo; sem essa prova, o resultado é inconclusivo."
)


def _quebrados(laudo):
    yield f"Caminho quebrado (candidatos): {len(laudo.quebrados)}"
    for q in laudo.quebrados:
        estado = "novo" if q.novo else "já na referência"
        yield f"  {q.arquivo}:{q.linha}: {q.citado} [{estado}]"


def _repeticoes(laudo):
    yield f"Afirmação repetida (só linha igual, para conferir): {len(laudo.repeticoes)}"
    for r in laudo.repeticoes:
        yield f"  «{r.frase}» [{'nova' if r.nova else 'já na referência'}]"
        yield "    " + ", ".join(f"{arquivo}:{linha}" for arquivo, linha in r.onde)


def relatorio(laudo, tarefa, ref):
    linhas = [f"Frente: {len(laudo.lidos)} guia(s) lido(s), comparado(s) com {ref}. Tarefa: {tarefa}"]
    linhas += [f"  não analisado: {caminho} ({motivo})" for caminho, motivo in laudo.fora]
    if laudo.lidos:
        linhas += [*_quebrados(laudo), *_repeticoes(laudo)]
    else:
        linhas += ["Caminho quebrado: inconclusivo, nenhum guia lido.", "Afirmação repetida: inconclusivo."]
    linhas += [f"Instrução possivelmente sem efeito: {SEM_PROVA}", f"Conteúdo não pertinente à tarefa: {SEM_PROVA}"]
    return "\n".join([*linhas, RODAPE])


def main(argv=None):
    analisador = argparse.ArgumentParser(
        prog="python -m scripts.poda",
        description="Aponta caminhos quebrados e linhas repetidas nos guias de uma frente. Só lê.",
    )
    analisador.add_argument("arquivos", nargs="+", help="arquivos da frente, a partir da raiz")
    analisador.add_argument("--tarefa", required=True, help="o que a frente está fazendo")
    analisador.add_argument("--ref", required=True, help="referência git anterior à mudança")
    analisador.add_argument("--raiz", type=Path, default=Path.cwd(), help="raiz do repositório")
    args = analisador.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        laudo = diagnosticar(args.raiz, args.ref, args.arquivos)
    except Recusa as erro:
        print(f"recusado: {erro}", file=sys.stderr)
        return 2
    print(relatorio(laudo, args.tarefa, args.ref))
    return 0


if __name__ == "__main__":
    sys.exit(main())
