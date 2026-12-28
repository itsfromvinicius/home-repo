import argparse
import json
import os
import sys
from pathlib import Path

from scripts.aprender import atualizada, caderno
from scripts.freios import saida_utf8
from scripts.video.escrita import avaliacao, conferencia, leitura, memoria, neon, revisor, tabela

AJUDA = "avisa, frase por frase, onde um roteiro, post ou página foge das regras de escrita do dono: o código e o revisor Neon, num comando só (não barra)"
USO = (
    AJUDA
    + """

Para reler evidências locais sem chamar o modelo: escrita --avaliacao entrada.json. Devolve o mesmo relatório JSON do app.
Lê roteiro ou mapa de fala (.json), Markdown, texto e HTML, em inglês ou português. Cada aviso traz a frase, a regra, o porquê e uma versão melhor.
Primeiro sai o que o código pega; as regras dele moram em scripts/video/escrita/tabela.py. Depois o Neon revisa em sessões limpas: a spec, a voz com os padrões de copy, e a função de cada frase com os 4 U's. No CI o Neon não roda.
A exceção do código fica na própria linha, com o motivo:
  <!-- escrita-ok curta: é citação -->        no Markdown, no texto e no HTML
  "escrita_ok": ["curta: é citação"]          no ponto do roteiro em .json
A última linha diz se a voz do dono foi atualizada hoje; "voz-hoje" mostra só isso.
Em post, o lado volta também só avisa: no texto novo de 26/12 ele não separou o que o dono aprova do que ele recusa. A resposta fica anotada no caderno, ao lado da decisão do dono.
Para economizar Neon, post sem --post é rascunho e passa só no código. Com --post, roda a revisão inteira uma vez; se o texto mudar, só os lados que reprovaram, uma vez. Depois disso ele vai ao dono com o aviso, e só uma devolução do dono abre outra revisão.
O mesmo texto, no mesmo lado e com as mesmas perguntas, usa a resposta guardada, em qualquer tipo.
Sai com 0 mesmo com os outros avisos; com 2 quando não consegue ler um arquivo ou quando uma parte da revisão não terminou."""
)


def construir_parser():
    parser = argparse.ArgumentParser(
        prog="escrita", description=USO, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("arquivo", help="o texto: .json, .md, .txt ou .html")
    parser.add_argument("--tipo", required=True, choices=conferencia.TIPOS)
    parser.add_argument("--idioma", choices=("en", "pt"), help="padrão: descobre pelo texto")
    parser.add_argument(
        "--todas",
        action="store_true",
        help="liga também as regras desligadas, por aviso falso ou porque o dono liberou",
    )
    parser.add_argument("--so-codigo", action="store_true", help="rascunho: só o código, sem chamar o Neon")
    parser.add_argument(
        "--post",
        help="id do post no app; em post, só com ele o Neon roda: é o texto escolhido para o dono ver. Conta a revisão inteira e uma volta",
    )
    parser.add_argument(
        "--spec", help="o que o texto promete, precisa ter e não pode; modelo em docs/video/revisor/spec-modelo.md"
    )
    parser.add_argument(
        "--antes", help="o roteiro .md que ele já leu; o lado conteudo só avisa nas cenas que mudaram desde ele"
    )
    parser.add_argument(
        "--persona", help=f"arquivo da persona; padrão: a chave {revisor.CHAVE_DA_PERSONA} da pasta pessoal"
    )
    parser.add_argument(
        "--falas", help=f"arquivo com falas reais dele; padrão: a chave {revisor.CHAVE_DAS_FALAS} da pasta pessoal"
    )
    parser.add_argument(
        "--revisoes",
        help=f"arquivo ou pasta .json com as notas e as frases aprovadas dele; padrão: a chave {memoria.CHAVE} da pasta pessoal",
    )
    parser.add_argument(
        "--modelo", default=neon.MODELO, help="quem revisa, sempre em sessão nova (padrão: %(default)s)"
    )
    return parser


def voz_de_hoje():
    try:
        return atualizada.conferir()[1]
    except (OSError, ValueError, KeyError, AttributeError) as erro:
        return f"Voz: não deu para ler a data da última atualização ({type(erro).__name__})."


def lembrar(args):
    try:
        return (*memoria.carregar(args.revisoes, args.spec), True)
    except memoria.ErroDaMemoria as erro:
        sys.stderr.write(f"escrita: {erro}\n")
        return memoria.Memoria(), memoria.SEM_REVISOES, False


def revisao_do_neon(args, frases, lembrada, pedidos):
    rascunho = args.tipo in revisor.VOLTA_NO_TIPO and not args.post
    if args.so_codigo or rascunho or os.environ.get("CI") or not (frases or pedidos):
        motivo = (
            "pedido só o código"
            if args.so_codigo
            else "rascunho: só o código; no texto escolhido para o dono, passe --post ID"
            if rascunho
            else "não roda no CI"
            if frases or pedidos
            else "o texto não tem frase"
        )
        sys.stdout.write(f"revisor: não rodou ({motivo})\n")
        return True, None
    try:
        return revisor.rodar(frases, args, lembrada, pedidos)
    except revisor.ErroDoRevisor as erro:
        sys.stderr.write(f"escrita: {erro}\n")
        return False, None


def do_post(args, frases, nao):
    if args.tipo not in revisor.VOLTA_NO_TIPO or nao is None:
        return ""
    voltou = len(nao) >= revisor.VOLTA_A_PARTIR_DE
    caderno.guardar_check("\n".join(frase.texto for frase in frases), nao, voltou)
    spec = Path(args.spec).read_text(encoding="utf-8") if args.spec else ""
    aviso = (
        f"AVISO: {len(nao)} “não” no lado volta ({', '.join(nao)}); leia os motivos antes de levar ao dono\n"
        if voltou
        else ""
    )
    return aviso + caderno.conferir_leitura(spec) + "\n"


def _relatorio(argv):
    try:
        if len(argv) != 2:
            raise ValueError
        entrada = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        sys.stdout.write(json.dumps(avaliacao.relatorio(entrada), ensure_ascii=False, allow_nan=False) + "\n")
    except (OSError, ValueError, TypeError, RecursionError):
        sys.stderr.write("escrita: use --avaliacao entrada.json com um relatório válido\n")
        return 2
    return 0


def main(argv):
    saida_utf8.configurar()
    if argv and argv[0] == "--avaliacao":
        return _relatorio(argv)
    args = construir_parser().parse_args(argv)
    try:
        frases, pedidos = leitura.ler(args.arquivo, args.tipo), leitura.ler_pedidos(args.arquivo, args.tipo)
    except (OSError, ValueError) as erro:
        sys.stderr.write(f"escrita: {args.arquivo}: {erro}\n")
        return 2
    lembrada, resumo, lembrou = lembrar(args)
    regras = memoria.ligar(tabela.do_tipo(args.tipo), lembrada)
    sys.stdout.write(
        "\n".join([*conferencia.linhas(conferencia.conferir(frases, args.idioma, regras, todas=args.todas)), resumo])
        + "\n"
    )
    if pedidos:
        sys.stdout.write(
            "\n".join(
                conferencia.linhas(conferencia.conferir(pedidos, args.idioma, tabela.DO_PEDIDO), "pedidos ao agente")
            )
            + "\n"
        )
    revisada, nao = revisao_do_neon(args, frases, lembrada, pedidos)
    inteira = revisada and lembrou
    sys.stdout.write(do_post(args, frases, nao))
    sys.stdout.write(
        ("" if inteira else "revisão incompleta: uma parte não terminou; o motivo está acima\n") + voz_de_hoje() + "\n"
    )
    return 0 if inteira else 2
