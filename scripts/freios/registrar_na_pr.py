import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.freios import saida_utf8
from scripts.freios.achados import ErroDeAchado, ler_dados, linhas_dos_achados, veredito
from scripts.freios.edicao_da_prova import FIM, ProvaAmbigua, corpo_com_a_prova, falta_no_corpo
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr
from scripts.freios.registro_da_pr import (
    ATENCOES,
    FRASE,
    PROVA_DEPOIS,
    SECAO_DA_PROVA,
    VEREDITO_LIMPO,
    Pr,
    conferir,
    decidir,
    exigir_refs,
    falta_da_prova,
    falta_da_revisao,
    pr_lida,
)
from scripts.freios.registro_texto import (
    SHA_INTEIRO,
    sem_caixa_nem_acento,
)

MARCAS_DE_COBERTURA = {"total": FRASE, "parcial": "BLOQUEADA-parcial", "depois": PROVA_DEPOIS}
RISCOS = {sem_caixa_nem_acento(atencao): atencao for atencao in ATENCOES}
DESCRICAO = (
    "Publica na PR o registro da revisão independente (como uma revisão do tipo comentário, que roda o check "
    "Registro da PR de novo) e a seção Prova real do corpo, sempre com o head lido do GitHub. "
    "Na revisão, o veredito sai de --achados, um arquivo JSON com a lista ([] se não houver) de objetos com arquivo, "
    "linha, oque, repeticao (0 a 5), perigo (1 a 5) e prova (opcional: seguranca). Nota = repeticao × perigo; "
    "5 ou mais, ou perigo 5, dá FINDINGS e é consertado antes da mescla; o resto é CLEAN e fica só no parecer da PR, "
    "sem issue. "
    "Sem --publicar é um ensaio: mostra o texto e o que o check diria depois."
)


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(prog="python -m scripts.freios.registrar_na_pr", description=DESCRICAO)
    analisador.add_argument("comando", choices=["conferir", "revisao", "prova"])
    analisador.add_argument("--pr", required=True, help="número da PR")
    analisador.add_argument("--head", help="SHA inteiro do commit revisado ou provado")
    analisador.add_argument("--autor", help="quem escreveu a mudança")
    analisador.add_argument("--revisor", help="quem revisou; não é o autor nem quem abriu a PR")
    analisador.add_argument(
        "--muda-produto", choices=["sim", "não", "dúvida"], help="avaliação independente do efeito sobre o usuário"
    )
    analisador.add_argument("--exige-pessoa", choices=["sim", "não", "dúvida"], help="veto independente à mescla")
    analisador.add_argument("--porta", choices=["two-way", "one-way"], help="Door que o revisor conferiu")
    analisador.add_argument("--alcance", choices=["pequeno", "grande"], help="blast radius que o revisor conferiu")
    analisador.add_argument("--sim-do-dono", help="só o chief: palavras do dono para esta PR e este head")
    analisador.add_argument("--risco", help="o risco que o revisor viu: baixa, media ou alta")
    analisador.add_argument("--achados", help="arquivo JSON com a lista de achados; o veredito sai da conta deles")
    analisador.add_argument(
        "--cobertura",
        choices=MARCAS_DE_COBERTURA,
        help="total: prova rodada; parcial: bloqueia; depois: nota com Provado agora, Primeiro caso real e Como desfazer",
    )
    analisador.add_argument(
        "--nota", help="arquivo de Markdown: notas livres da revisão (não mudam o veredito) ou o texto da prova"
    )
    analisador.add_argument("--repo", help="<dono/repo>; padrão: GITHUB_REPOSITORY")
    analisador.add_argument("--publicar", action="store_true", help="escreve no GitHub")
    return analisador.parse_args(argv)


def registro_da_revisao(args, head, achados, nota):
    linhas = [
        "Registro de revisão independente",
        "",
        f"Veredito: {veredito(achados)}",
        f"Head: {head}",
        f"Autor: {args.autor}",
        f"Revisor: {args.revisor}",
        f"Risco: {RISCOS[sem_caixa_nem_acento(args.risco)]}",
        *([f"Muda o produto: {args.muda_produto}"] if args.muda_produto else []),
        *([f"Door: {args.porta}"] if args.porta else []),
        *([f"Blast Radius: {args.alcance}"] if args.alcance else []),
        f"Exige pessoa: {args.exige_pessoa or 'dúvida'}",
        *([f"Sim do dono: {args.sim_do_dono}"] if args.sim_do_dono else []),
        *linhas_dos_achados(achados),
    ]
    return "\n".join(linhas + (["", "Notas:", "", nota.strip()] if nota else []))


def secao_da_prova(head, cobertura, nota):
    linhas = [f"## {SECAO_DA_PROVA}", "", MARCAS_DE_COBERTURA[cobertura], f"Head: {head}"]
    return "\n".join(linhas + (["", nota.strip()] if nota else []) + [FIM])


def falta_dos_argumentos(args, head_da_pr):
    if args.sim_do_dono is not None and (
        os.getenv("GITHUB_ACTIONS")
        or args.comando != "revisao"
        or args.exige_pessoa != "sim"
        or not re.fullmatch(r"[^\r\n]*\w[^\r\n]*", args.sim_do_dono)
    ):
        return "Sim do dono exige revisão local do chief, --exige-pessoa sim e uma linha com as palavras do dono"
    pedidos = {"revisao": ("head", "autor", "revisor", "risco", "achados"), "prova": ("head", "cobertura")}
    faltam = [f"--{nome}" for nome in pedidos.get(args.comando, ()) if not getattr(args, nome)]
    if faltam:
        return f"{args.comando} pede {', '.join(faltam)}"
    if args.risco and sem_caixa_nem_acento(args.risco) not in RISCOS:
        return f'--risco é baixa, media ou alta; veio "{args.risco}"'
    return falta_do_head_informado(args.head, head_da_pr)


def falta_do_head_informado(informado, head_da_pr):
    if informado is None or informado.strip().lower() == head_da_pr:
        return None
    if not SHA_INTEIRO.match(informado.strip().lower()):
        return f'--head pede o SHA inteiro, de 40 caracteres (git rev-parse HEAD); veio "{informado}"'
    return (
        f"o head informado é {informado}, e o head da PR agora é {head_da_pr}: "
        "um commit novo muda o head, e o que valia para o anterior não vale; revise ou prove o head novo"
    )


def plano_da_revisao(args, pr, nota):
    try:
        achados = ler_dados(Path(args.achados).read_text(encoding="utf-8"))
    except ErroDeAchado as erro:
        return {"recusa": str(erro)}
    comentario = registro_da_revisao(args, pr.head, achados, nota)
    falta = veredito(achados) == VEREDITO_LIMPO and falta_da_revisao([*pr.registros, comentario], pr.head, pr.autor)
    if falta:
        return {"recusa": f"o check não aceitaria este registro: {falta}"}
    depois = Pr(**{**pr.__dict__, "registros": [*pr.registros, comentario]})
    return {"texto": comentario, "depois": depois, "onde": "O registro da revisão"}


def plano_da_prova(args, pr, nota):
    secao = secao_da_prova(pr.head, args.cobertura, nota)
    try:
        corpo = corpo_com_a_prova(pr.corpo, secao)
    except ProvaAmbigua as erro:
        return {"recusa": str(erro)}
    depois = Pr(**{**pr.__dict__, "corpo": corpo})
    falta = falta_no_corpo(depois)
    if not falta and args.cobertura != "parcial":
        falta = falta_da_prova(secao, pr.head) or falta_da_prova(corpo, pr.head)
    if falta:
        return {"recusa": f"o check não aceitaria esta prova: {falta}"}
    return {"texto": secao, "corpo": corpo, "depois": depois, "onde": "A seção que entra no corpo"}


def conferir_antes_de_gravar(cliente, args, plano, pr):
    if args.comando != "prova":
        return None
    try:
        exigir_refs(cliente, plano["corpo"])
    except ErroDoGitHub as erro:
        return str(erro)
    if args.publicar:
        atual = cliente.pedir("GET", f"pulls/{args.pr}")
        if atual["head"]["sha"] != pr.head or (atual.get("body") or "") != pr.corpo:
            return "o head ou o corpo da PR mudou; releia a PR antes de publicar"
    return None


def gravar(cliente, args, plano, head):
    if args.comando == "revisao":
        corpo = {"body": plano["texto"], "event": "COMMENT", "commit_id": head}
        cliente.pedir("POST", f"pulls/{args.pr}/reviews", corpo)
    else:
        cliente.pedir("PATCH", f"pulls/{args.pr}", {"body": plano["corpo"]})


def escolher_plano(args, pr, nota):
    erro = falta_dos_argumentos(args, pr.head)
    if erro:
        return {"recusa": erro}
    fazer = plano_da_revisao if args.comando == "revisao" else plano_da_prova
    return fazer(args, pr, nota)


def mostrar(args, plano):
    ensaio = "" if args.publicar else " (ensaio: nada foi publicado; repita com --publicar)"
    print(f"{plano['onde']} da PR {args.pr}{ensaio}:\n")
    print(re.sub(r"(?m)^", "    ", plano["texto"]) + "\n")


def executar(cliente, args, nota):
    pr = pr_lida(ler_pr(cliente, args.pr), cliente.repositorio, ".")
    if args.comando == "conferir":
        plano = {"depois": pr}
    else:
        plano = escolher_plano(args, pr, nota)
    if "recusa" in plano:
        print(f"✗ Nada foi publicado na PR {args.pr}: {plano['recusa']}")
        return 1
    if args.comando != "conferir":
        mostrar(args, plano)
    ok, mensagem = decidir(pr) if args.comando == "conferir" else conferir(plano["depois"])
    erro = conferir_antes_de_gravar(cliente, args, plano, pr)
    if erro:
        print(f"✗ Nada foi publicado na PR {args.pr}: {erro}")
        return 1
    if args.publicar and args.comando != "conferir" and plano.get("corpo") != pr.corpo:
        gravar(cliente, args, plano, pr.head)
        print("Publicado; o GitHub roda o check Registro da PR de novo.")
    print(mensagem)
    return 0 if ok else 1


def repositorio_do_origin():
    feito = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, check=False)
    achado = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", feito.stdout.strip())
    return achado.group(1) if achado else None


def main(argv, env):
    args = ler_argumentos(argv)
    repo = args.repo or env.get("GITHUB_REPOSITORY") or repositorio_do_origin()
    if not repo:
        print("não sei qual é o repositório: passe --repo <dono/repo> ou defina GITHUB_REPOSITORY")
        return 2
    try:
        nota = Path(args.nota).read_text(encoding="utf-8") if args.nota else ""
        return executar(Cliente({**env, "GITHUB_REPOSITORY": repo}), args, nota)
    except (ErroDoGitHub, OSError) as erro:
        print(f"✗ {erro}")
        return 2


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main(sys.argv[1:], dict(os.environ)))
