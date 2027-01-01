import argparse
import sys
from pathlib import Path

from scripts.freios import saida_utf8
from scripts.prova_dos_checks import agregado, comparacao, referencia
from scripts.prova_dos_checks.formato import Inconclusivo

ALCANCE = "alcance: só o agregado Freios; gatilhos, passos e matriz dos outros jobs não são julgados"
SAIDAS = {agregado.ACEITO: 0, agregado.REGRESSAO: 1, agregado.INCONCLUSIVO: 2}


def argumentos(argv):
    parser = argparse.ArgumentParser(
        prog="python -m scripts.prova_dos_checks",
        description="Em sombra: prova pelo comportamento o check agregado Freios. Não bloqueia nem dispensa nada.",
    )
    parser.add_argument("--ref", default="origin/main", help="referência git de onde o workflow é lido")
    parser.add_argument(
        "--comparar",
        action="store_true",
        help="planta mutantes em cópia e compara com o teste textual (executa código da referência)",
    )
    return parser.parse_args(argv)


def relatar_parecer(commit, parecer):
    print(f"{parecer.veredito}: {agregado.WORKFLOW} em {commit} (em sombra)")
    if parecer.combinacoes:
        contas = f"{parecer.verdes} verdes (esperadas: {parecer.esperadas})"
        print(f"{parecer.combinacoes} combinações de resultado executadas, {contas}")
    for motivo in parecer.motivos:
        print(f"- {motivo}")
    print(ALCANCE)
    return SAIDAS[parecer.veredito]


def relatar_comparacao(commit, dados):
    print(f"Mutantes plantados em cópia de {commit}\n")
    print("| mudança | tipo | teste textual | controle |\n|---|---|---|---|")
    for linha in dados.linhas:
        tipo = "legítima" if linha.legitimo else "afrouxa"
        textual = "passa" if linha.textual_passou else "reprova"
        print(f"| {linha.nome.replace('|', chr(92) + '|')} | {tipo} | {textual} | {linha.parecer.veredito} |")
    afrouxam = [linha for linha in dados.linhas if not linha.legitimo]
    vivos_textual = sum(linha.textual_passou for linha in afrouxam)
    vivos_controle = sum(linha.parecer.veredito != agregado.REGRESSAO for linha in afrouxam)
    print(f"\nmutantes vivos: teste textual {vivos_textual} de {len(afrouxam)}, controle {vivos_controle}")
    print(f"custo por julgamento: teste textual {dados.textual_s:.2f} s, controle {dados.controle_s:.2f} s")
    print(f"{ALCANCE}; nenhum teste deve sair por causa dele")
    return 0 if all(linha.controle_acertou for linha in dados.linhas) else 1


def main(argv=None, raiz=None):
    args = argumentos(argv)
    try:
        raiz = raiz or Path(referencia.git(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
        commit = referencia.resolver(raiz, args.ref)
        if args.comparar:
            return relatar_comparacao(commit, comparacao.comparar(raiz, commit))
        return relatar_parecer(commit, agregado.julgar(referencia.ler(raiz, commit, agregado.WORKFLOW)))
    except Inconclusivo as motivo:
        print(f"{agregado.INCONCLUSIVO}: {motivo}")
    except Exception as erro:
        print(f"{agregado.INCONCLUSIVO}: erro do verificador: {type(erro).__name__}: {erro}")
    return SAIDAS[agregado.INCONCLUSIVO]


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main())
