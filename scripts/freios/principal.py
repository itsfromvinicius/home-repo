import argparse
import copy
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.freios import (
    autoria,
    binario,
    catraca,
    comentarios,
    contrato,
    dados_pessoais,
    depuracao,
    externos,
    formatacao,
    fronteiras,
    funcoes,
    ganchos,
    links,
    novidade,
    orcamento,
    pasta_pessoal,
    segredo,
    sequencia,
    sintaxe,
    skills,
    tamanho,
    testes,
    vizinhos,
)
from scripts.freios.de_fora import configuracao_de_fora
from scripts.freios.git import montar_contexto, raiz_do_repositorio

POR_ARQUIVO = [
    tamanho,
    funcoes,
    comentarios,
    sintaxe,
    segredo,
    binario,
    dados_pessoais,
    depuracao,
    externos,
    pasta_pessoal,
    contrato,
]
NO_COMMIT = POR_ARQUIVO + [autoria, fronteiras]
NA_SEQUENCIA = [segredo, dados_pessoais]
DO_REPOSITORIO = [formatacao, fronteiras, skills, links, orcamento, autoria, testes]
USO = """Os freios do repositório: tetos de tamanho, sem comentário, sintaxe, segredo, dados pessoais, print() esquecido,
skills, links, orçamento de contexto e autoria dos commits.

--commit confere só os arquivos que estão no commit e quem o assina (gancho pre-commit).
Antes de conferir, --commit formata o que está no stage (ruff format e oxfmt); com mudança fora do stage, só o índice.
--mensagem recusa Co-authored-by na mensagem do commit (gancho commit-msg).
--sequencia confere segredo e dado pessoal no commit de merge, rebase e cherry-pick (ganchos prepare-commit-msg e
pre-applypatch); no merge, só o que difere dos dois lados.
--push confere a formatação e roda os testes vizinhos dos arquivos Python que a branch mudou (gancho pre-push, até 20 s de teste).
--tudo confere o índice inteiro, sem arquivo não rastreado, e os commits da branch contra --base (CI).
Tamanho, comentários, dados pessoais e print() têm como teto a medida do arquivo na main (o ponto em que a branch saiu de --base): encolher passa, crescer reprova e arquivo novo nasce dentro dos limites.
Sai com 0 quando tudo passa e com 1 quando alguma verificação falha."""
LINHAS_POR_VERIFICACAO = 15


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(
        prog="freios.py", description=USO, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    modo = analisador.add_mutually_exclusive_group(required=True)
    modo.add_argument("--commit", action="store_const", dest="modo", const="commit")
    modo.add_argument("--mensagem", metavar="ARQUIVO", help="confere o arquivo com a mensagem do commit")
    modo.add_argument("--sequencia", action="store_const", dest="modo", const="sequencia")
    modo.add_argument("--push", action="store_const", dest="modo", const="push")
    modo.add_argument("--tudo", action="store_const", dest="modo", const="tudo")
    analisador.add_argument("--base", default="origin/main", help="ref contra a qual os commits são conferidos")
    analisador.add_argument("--so", action="append", default=[], metavar="ID", help="roda só esta verificação")
    analisador.add_argument("--completo", action="store_true", help="lista todos os achados, sem cortar")
    analisador.add_argument("--sem-testes", action="store_true", help="não roda python -m unittest discover")
    analisador.add_argument("--raiz", help="raiz do repositório (padrão: a do diretório atual)")
    analisador.add_argument(
        "--repo",
        metavar="DONO/NOME",
        help="confere outro repo com as travas daqui e as exceções dele em scripts/fabrica/lista.json",
    )
    return analisador.parse_args(argv)


def verificacoes_do_modo(args):
    todas = POR_ARQUIVO + DO_REPOSITORIO
    escolhidas = NO_COMMIT if args.modo == "commit" else todas
    if args.so:
        escolhidas = [v for v in todas if v.ID in args.so]
    return [v for v in escolhidas if not (args.sem_testes and v is testes)]


def ids_desconhecidos(args):
    conhecidos = {v.ID for v in POR_ARQUIVO + DO_REPOSITORIO}
    return sorted(set(args.so) - conhecidos)


def descrever(achado):
    onde = achado.arquivo
    if achado.linha:
        onde = f"{onde}:{achado.linha}"
    return f"{onde}: {achado.detalhe}" if onde else achado.detalhe


def propostas(ctx, verificacao, achados):
    propor = getattr(verificacao, "propor", None)
    if propor is None or ctx is None:
        return {}
    por_arquivo = {achado.arquivo: achado for achado in achados}
    return {arquivo: propor(ctx, achado) for arquivo, achado in por_arquivo.items()}


def imprimir_falha(verificacao, achados, completo, ctx=None):
    print(f"✗ {verificacao.ID}: {verificacao.TITULO} ({len(achados)})")
    mostrados = achados if completo else achados[:LINHAS_POR_VERIFICACAO]
    sugeridas = propostas(ctx, verificacao, mostrados)
    for achado in mostrados:
        print("    " + descrever(achado).replace("\n", "\n      "))
        proposta = sugeridas.pop(achado.arquivo, None)
        if proposta:
            print("      " + proposta.replace("\n", "\n      "))
    if len(mostrados) < len(achados):
        print(f"    ... e mais {len(achados) - len(mostrados)} (use --completo para listar todos)")
    print(f"  Conserto: {verificacao.CONSERTO}")


def verificar_com_catraca(ctx, verificacao):
    achados = verificacao.verificar(ctx)
    if achados and verificacao.ID in ctx.limites["catraca"]["verificacoes"]:
        return catraca.aplicar(ctx, verificacao, achados)
    if achados and novidade.vale_para(ctx, verificacao):
        return novidade.aplicar(ctx, verificacao, achados)
    return achados, 0


def linha_de_quem_passou(ctx, verificacao, divida):
    no_teto = f" ({divida} no teto da main)" if divida else ""
    if verificacao.ID in ctx.sem_conferir:
        return f"! {verificacao.ID}{no_teto}: passou só em parte, NÃO conferi {ctx.sem_conferir[verificacao.ID]}"
    return f"✓ {verificacao.ID}{no_teto}"


def conferir_em_separado(ctx, verificacao):
    proprio = copy.copy(ctx)
    proprio.avisos, proprio.sem_conferir = [], {}
    return proprio, verificar_com_catraca(proprio, verificacao)


def conferir(ctx, verificacoes):
    if ctx.execucao != "commit":
        yield from (conferir_em_separado(ctx, verificacao) for verificacao in verificacoes)
        return
    with ThreadPoolExecutor() as fila:
        yield from fila.map(lambda verificacao: conferir_em_separado(ctx, verificacao), verificacoes)


def executar(ctx, verificacoes, completo):
    falhas = []
    for verificacao, (proprio, (achados, divida)) in zip(verificacoes, conferir(ctx, verificacoes)):
        ctx.avisos += proprio.avisos
        ctx.sem_conferir.update(proprio.sem_conferir)
        if achados:
            falhas.append(verificacao)
            imprimir_falha(verificacao, achados, completo, proprio)
        else:
            print(linha_de_quem_passou(proprio, verificacao, divida))
    return falhas


def montar_e_formatar(args):
    raiz = Path(args.raiz) if args.raiz else raiz_do_repositorio(Path.cwd())
    de_fora = configuracao_de_fora(args.repo, args.base, args.modo) if args.repo else None
    ctx = montar_contexto(raiz, args.modo, args.base, de_fora)
    if args.modo == "commit" and not args.so and not args.repo:
        for linha in formatacao.formatar(ctx):
            print(linha)
    return raiz, ctx


def conferir_mensagem(caminho):
    achados = autoria.verificar_mensagem(Path(caminho).read_text(encoding="utf-8", errors="replace"))
    if achados:
        imprimir_falha(autoria, achados, True)
    return 1 if achados else 0


def conferir_sequencia(raiz, base):
    if sequencia.ja_conferido(raiz):
        return 0
    ctx = montar_contexto(raiz, "commit", base)
    caminhos = sequencia.caminhos_para_conferir(raiz)
    ctx.alvos = [e for e in ctx.alvos if e.caminho in caminhos]
    falhou = False
    for verificacao in NA_SEQUENCIA:
        achados, _ = verificar_com_catraca(ctx, verificacao)
        if achados:
            falhou = True
            imprimir_falha(verificacao, achados, False)
    for aviso in ctx.avisos:
        print(f"aviso: {aviso}")
    if falhou:
        print("\n" + sequencia.como_seguir(raiz))
    return 1 if falhou else 0


def conferir_push(raiz, base):
    if not vizinhos.envia_o_head(raiz, sys.stdin.read()):
        return 0
    falhas = executar(montar_contexto(raiz, "tudo", base), [formatacao], False)
    codigo, linhas = vizinhos.conferir(raiz, base)
    print("\n".join(linhas))
    return 1 if falhas else codigo


def marcar_o_conferido(args, raiz):
    if args.modo == "commit" and not args.so:
        sequencia.marcar(raiz)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = ler_argumentos(argv)
    if args.mensagem:
        return conferir_mensagem(args.mensagem)
    desconhecidos = ids_desconhecidos(args)
    if desconhecidos:
        print(f"verificação desconhecida: {', '.join(desconhecidos)}", file=sys.stderr)
        return 2
    if args.modo in {"push", "sequencia"}:
        raiz = Path(args.raiz) if args.raiz else raiz_do_repositorio(Path.cwd())
        return conferir_push(raiz, args.base) if args.modo == "push" else conferir_sequencia(raiz, args.base)
    raiz, ctx = montar_e_formatar(args)
    falhas = executar(ctx, verificacoes_do_modo(args), args.completo)
    if not args.repo and ganchos.desligados(raiz):
        ctx.avisos.append(ganchos.AVISO)
    for aviso in ctx.avisos:
        print(f"aviso: {aviso}")
    if falhas:
        print(f"\n{len(falhas)} verificação(ões) falharam: {', '.join(v.ID for v in falhas)}")
        return 1
    marcar_o_conferido(args, raiz)
    faltou = ", ".join(ctx.sem_conferir.values())
    print(f"\nnada reprovou, mas NÃO conferi {faltou}" if faltou else "\ntudo certo")
    return 0
