import argparse
import datetime as dt
import json
import sys
import tempfile

from scripts.fabrica import changelog, medicao, resgate, retrabalho, retro
from scripts.fabrica.ensaio import ensaiar
from scripts.fabrica.etiqueta import (
    ETIQUETA,
    OFICIAL,
    commit_da_etiqueta,
    commit_inteiro,
    exigir_avanco,
    exigir_checks,
    exigir_main,
    mover,
    proteger_etiquetas,
)
from scripts.fabrica.ligar import com_o_repo, ligar
from scripts.fabrica.ligar_agente import ensaiar_agente
from scripts.fabrica.regra_da_main import Troca, trocar_protecao
from scripts.freios import saida_utf8
from scripts.freios.de_fora import DONO_DA_FABRICA, ler_lista
from scripts.freios.instalar import Falha

USO = """A fábrica do home-repo nos outros repositórios.

  ligar <dono/repo>   põe o arquivo de chamada por PR e, depois do merge, protege a main; rodar de novo não muda nada
  ligar <dono/repo> --agente
                      só ensaio: mostra o arquivo que ligaria o agente por etiqueta e o que falta no repo; não muda nada
  trocar-protecao <dono/repo> --app <App ID>
                      mostra a troca da proteção antiga da main por um ruleset com os mesmos checks, em que só esse app
                      pula; só muda o GitHub com --aplicar, e só tira a antiga depois de reler o ruleset
  ensaio              roda as travas de um commit contra todos os repos de lista.json; não muda nada
  andar               confere os checks do commit, faz o ensaio e só então leva a etiqueta até ele, nunca para trás
  medir --desde <data> [--ate <data>]
                      trabalhos, minutos, espera e pushes por PR mesclada, custo por tarefa e cota por mapa (UTC); só lê
  retro --entrada <dia.json> --desde <data> --ate <data>
                      exceções, tempo parado, aceite e intervenções do recorte (UTC, --ate fica de fora); só lê
  resgate --desde <data> --ate <data>
                      entregas sem resgate por dia, motivos e quem destravou (UTC, --ate fica de fora); só lê
  retrabalho --desde <data> --ate <data>
                      consertos, idade e origem das linhas, devoluções e frentes das PRs mescladas; só lê
  changelog <AAAA-MM-DD>
                      entregas do dia (Fortaleza) por projeto, área e tipo, e pedidos sem par; só lê

Para voltar atrás: desfaça a mudança por PR no home-repo (git revert) e rode andar de novo."""


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(
        prog="python -m scripts.fabrica", description=USO, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    comandos = analisador.add_subparsers(dest="comando", required=True)
    um = comandos.add_parser("ligar")
    um.add_argument("repo")
    um.add_argument("--simular", action="store_true")
    um.add_argument("--agente", action="store_true", help="ensaia o agente por etiqueta; nunca muda nada")
    um.add_argument("--etiqueta", default=ETIQUETA)
    troca = comandos.add_parser("trocar-protecao")
    troca.add_argument("repo")
    troca.add_argument("--app", type=int, required=True, help="App ID do GitHub App que faz a versão")
    troca.add_argument("--aplicar", action="store_true", help="muda o GitHub; sem isto, só mostra")
    outro = comandos.add_parser("ensaio")
    outro.add_argument("--commit", default="origin/main")
    anda = comandos.add_parser("andar")
    anda.add_argument("--commit", default="origin/main")
    anda.add_argument("--etiqueta", default=ETIQUETA)
    mede = comandos.add_parser("medir")
    mede.add_argument("--desde", required=True, type=medicao.instante)
    mede.add_argument("--ate", type=medicao.instante)
    mede.add_argument("--repo", default=DONO_DA_FABRICA)
    mede.add_argument("--json", action="store_true")
    olha = comandos.add_parser("retro")
    olha.add_argument("--entrada", required=True)
    olha.add_argument("--desde", required=True, type=medicao.instante)
    olha.add_argument("--ate", required=True, type=medicao.instante)
    for nome, modulo in (("retrabalho", retrabalho), ("resgate", resgate)):
        volta = comandos.add_parser(nome)
        volta.set_defaults(relatorio=modulo)
        volta.add_argument("--desde", required=True, type=medicao.instante)
        volta.add_argument("--ate", required=True, type=medicao.instante)
    comandos.add_parser("changelog").add_argument("dia", type=dt.date.fromisoformat)
    return analisador.parse_args(argv)


def ensaio_passa(commit):
    with tempfile.TemporaryDirectory(prefix="fabrica-") as pasta:
        return ensaiar(commit, ler_lista()["repos"], pasta)


def andar(etiqueta, commit):
    exigir_main(etiqueta, commit)
    atual = commit_da_etiqueta(etiqueta)
    if atual == commit:
        print(f"em dia: a {etiqueta} já está em {commit[:7]}, nada mudou")
        return 0
    exigir_avanco(etiqueta, commit, atual)
    exigir_checks(commit)
    if not ensaio_passa(commit):
        print(f"✗ ensaio reprovado: a {etiqueta} fica em {(atual or 'lugar nenhum')[:12]}")
        return 1
    if OFICIAL.fullmatch(etiqueta) and proteger_etiquetas():
        print("as etiquetas oficiais agora não podem ser apagadas nem andar para trás")
    mover(etiqueta, commit, atual)
    print(f"a {etiqueta} andou de {(atual or 'nada')[:7]} para {commit[:7]}")
    return 0


def medir(args):
    medida = medicao.medir(args.repo, args.desde, args.ate or dt.datetime.now(dt.timezone.utc))
    print(json.dumps(medida, ensure_ascii=False) if args.json else medicao.texto(medida))


def olhar_retro(args):
    print(retro.texto(retro.consolidar(retro.carregar(args.entrada), args.desde, args.ate)))


def relatar_periodo(args):
    modulo = args.relatorio
    medida = modulo.medir(DONO_DA_FABRICA, args.desde, args.ate, ler=medicao.ler_do_github)
    print(modulo.texto(medida))


def relatar_o_dia(args):
    print(changelog.gerar(args.dia))


SO_LEEM = {
    "medir": medir,
    "retro": olhar_retro,
    "retrabalho": relatar_periodo,
    "resgate": relatar_periodo,
    "changelog": relatar_o_dia,
}


def main(argv=None):
    args = ler_argumentos(argv)
    try:
        if args.comando in SO_LEEM:
            SO_LEEM[args.comando](args)
            return 0
        if args.comando == "ligar" and args.agente:
            ensaiar_agente(args.repo, args.etiqueta, sys.stdout)
            return 0
        if args.comando == "ligar":
            ligar(args.repo, args.etiqueta, args.simular)
            return 0
        if args.comando == "trocar-protecao":
            com_o_repo(
                args.repo, sys.stdout, lambda saida: trocar_protecao(Troca(args.repo, args.app), args.aplicar, saida)
            )
            return 0
        commit = commit_inteiro(args.commit)
        if args.comando == "andar":
            return andar(args.etiqueta, commit)
        return 0 if ensaio_passa(commit) else 1
    except Falha as erro:
        print(f"✗ {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main())
