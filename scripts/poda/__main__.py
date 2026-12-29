import argparse
import sys
from pathlib import Path

from scripts.poda.candidatos import palavras
from scripts.poda.diagnostico import diagnosticar
from scripts.poda.referencia import Recusa

SEM_PROVA = "O resto é inconclusivo: este comando não julga isso sem um teste comparativo."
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


def _sem_alvo(laudo):
    yield f"Instrução possivelmente sem efeito (comando cujo script não existe): {len(laudo.sem_alvo)}"
    for s in laudo.sem_alvo:
        yield f"  {s.arquivo}:{s.linha}: {s.comando} [{'novo' if s.novo else 'já na referência'}]"
    yield f"  {SEM_PROVA}"


def _alheios(laudo, tarefa):
    titulo = "Conteúdo não pertinente à tarefa (guia sem nenhuma palavra dela)"
    if not palavras(tarefa):
        yield f"{titulo}: inconclusivo, a tarefa não tem palavra para procurar."
        return
    yield f"{titulo}: {len(laudo.alheios)}"
    yield from (f"  {arquivo}" for arquivo in laudo.alheios)
    yield f"  {SEM_PROVA}"


def _custo(custo):
    yield f"Linha da referência que saiu dos guias recebidos: {len(custo.removidas)}"
    yield from (f"  {arquivo}:{linha}: {frase}" for arquivo, linha, frase in custo.removidas)
    yield f"Custo de leitura: {custo.bytes_antes} -> {custo.bytes_agora} bytes"
    yield "Comportamento e proteção: inconclusivo sem um teste comparativo."


def _arquitetura(laudo):
    yield "Fronteira e consumidores (só citação do caminho ou import):"
    for fonte in laudo.fontes:
        yield f"  {fonte.arquivo}: {fonte.fronteira}"
        yield f"    consumidores: {', '.join(fonte.consumidores) or 'nenhum achado, o que não prova desuso'}"
    yield f"Sobreposição (só linha igual entre guias): {len(laudo.sobreposicoes)}"
    for s in laudo.sobreposicoes:
        yield f"  {', '.join(s.arquivos)}: {s.linhas} linha(s)"
        criterio = f"{s.canonica} (candidata: a mais citada)" if s.canonica else "inconclusiva"
        yield f"    fonte canônica: {criterio}"


def relatorio(laudo, tarefa, ref):
    linhas = [f"Frente: {len(laudo.lidos)} guia(s) lido(s), comparado(s) com {ref}. Tarefa: {tarefa}"]
    linhas += [f"  não analisado: {caminho} ({motivo})" for caminho, motivo in laudo.fora]
    if laudo.lidos:
        linhas += [*_quebrados(laudo), *_repeticoes(laudo)]
    else:
        linhas += ["Caminho quebrado: inconclusivo, nenhum guia lido.", "Afirmação repetida: inconclusivo."]
    if laudo.lidos:
        linhas += [*_sem_alvo(laudo), *_alheios(laudo, tarefa)]
    else:
        linhas += ["Instrução possivelmente sem efeito: inconclusivo.", "Conteúdo não pertinente: inconclusivo."]
    linhas += _custo(laudo.custo)
    if laudo.fontes:
        linhas += _arquitetura(laudo)
    return "\n".join([*linhas, RODAPE])


def main(argv=None):
    analisador = argparse.ArgumentParser(
        prog="python -m scripts.poda",
        description="Lista candidatos a poda nos guias de uma frente e o que saiu deles. Só lê.",
    )
    analisador.add_argument("arquivos", nargs="+", help="arquivos da frente, a partir da raiz")
    analisador.add_argument("--tarefa", required=True, help="o que a frente está fazendo")
    analisador.add_argument("--ref", required=True, help="referência git anterior à mudança")
    analisador.add_argument(
        "--cenario",
        choices=("guia", "arquitetura"),
        default="guia",
        help="arquitetura: revisão por período ou mudança de modelo",
    )
    analisador.add_argument("--raiz", type=Path, default=Path.cwd(), help="raiz do repositório")
    args = analisador.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        laudo = diagnosticar(args)
    except Recusa as erro:
        print(f"recusado: {erro}", file=sys.stderr)
        return 2
    print(relatorio(laudo, args.tarefa, args.ref))
    return 0


if __name__ == "__main__":
    sys.exit(main())
