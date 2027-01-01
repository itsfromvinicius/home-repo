import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import estado, historico_paradas, reserva_pr
from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.fabrica.entrega import git, parecer_da_ponta
from scripts.fabrica.porteiro import da_fabrica, no_laco
from scripts.fabrica.testes_do_parecer import nota_dos_testes
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr
from scripts.freios.registro_da_pr import COMPLETA, DEPOIS, achado_reservado, com_veredito, grave
from scripts.freios.registro_texto import falta_do_head

ACHADOS = "/tmp/achados.json"
SECOES = ("Standards", "Spec")


class Recusa(Exception):
    pass


def uma_linha(texto):
    return re.sub(r"\s+", " ", texto.replace("|", "/").replace("<!--", "")).strip()


def em_achado(um):
    return {
        "arquivo": re.sub(r"\s", "_", um["path"]),
        "linha": um["line"],
        "oque": uma_linha(um["title"]),
        "repeticao": um["repetition"],
        "perigo": um["danger"],
        "prova": uma_linha(um["proof"]),
        "seguranca": um["security"],
    }


def conferir_coerencia(parecer, texto, limpo):
    ditos = {nome: re.findall(rf"(?m)^## {nome}: (PASS|CHANGES REQUESTED)\b", texto) for nome in SECOES}
    if any(len(dito) != 1 for dito in ditos.values()):
        raise Recusa("o parecer não tem as duas seções com o resultado")
    passou = all(dito == ["PASS"] for dito in ditos.values())
    passou_nos_dados = parecer["standards"] == parecer["spec"] == "PASS"
    if not passou == passou_nos_dados == limpo:
        raise Recusa("o parecer se contradiz: o texto, os dados e a conta dos achados não dão o mesmo resultado")


def arquivos_do_revisor(pasta, inicial, ponta):
    pacote = git("bundle", "list-heads", str(pasta / "commits.bundle"), "HEAD").split()
    if pacote != [ponta, "HEAD"]:
        raise Recusa("a ponta não é a entregue pela revisão")
    faixa = f"{inicial}..{ponta}"
    anterior = inicial
    formato = "--format=%H%x00%P%x00%an%x00%ae%x00%cn%x00%ce"
    identidade = [IDENTIDADE[f"GIT_{quem}_{campo}"] for quem in ("AUTHOR", "COMMITTER") for campo in ("NAME", "EMAIL")]
    for linha in git("log", "--reverse", formato, faixa).splitlines():
        atual, *origem = linha.split("\0")
        if origem != [anterior, *identidade]:
            raise Recusa("histórico alheio ao conserto do revisor")
        anterior = atual
    if inicial == ponta or anterior != ponta:
        raise Recusa("a revisão não entregou essa sequência de commits")
    nomes = git("log", "--format=", "--name-only", "--no-renames", "-z", faixa)
    return set(nomes.split("\0")) - {""}


def nota_das_provas(parecer):
    linhas = [f"- Comando: {uma_linha(p['command'])} | {uma_linha(p['result'])}" for p in parecer["proofs"]]
    linhas += [f"- Só depois do merge: {uma_linha(falta)}" for falta in parecer.get("proofAfterMerge", [])]
    return "\n".join(["Provas que o revisor diz ter rodado:", "", *linhas])


def anotar_prova(ambiente, parecer, limpo):
    if not limpo or ambiente["HEAD_SHA"] != ambiente["LEFT_SHA"] or not parecer.get("proofs"):
        return
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print(f"prova={DEPOIS if parecer.get('proofAfterMerge') else COMPLETA}", file=saida)


def registrador(ambiente, parecer, *extra):
    comando = [sys.executable, "-m", "scripts.freios.registrar_na_pr", "revisao", "--achados", ACHADOS]
    quem = [
        "--autor",
        ambiente.get("PR_AUTHOR", "agent-implement"),
        "--revisor",
        f"agent-review (execução {ambiente['GITHUB_RUN_ID']})",
    ]
    ponta = ambiente.get("LEFT_SHA", ambiente["HEAD_SHA"])
    qual = ["--pr", ambiente["PR_NUMBER"], "--head", ponta, "--risco", parecer["risk"]]
    notas = []
    if ponta != ambiente["HEAD_SHA"]:
        notas.append(f"SHA inicial lido: {ambiente['HEAD_SHA']}. Os commits seguintes são do próprio revisor.")
    qual.extend(["--muda-produto", parecer.get("product", "dúvida")])
    qual.extend(["--exige-pessoa", parecer.get("requiresHuman", "dúvida")])
    if parecer.get("proofs"):
        notas.append(nota_das_provas(parecer))
    if parecer["findings"]:
        achados = [dict(um, security=achado_reservado(em_achado(um))) for um in parecer["findings"]]
        notas.append(nota_dos_testes(achados))
    if notas:
        nota = Path(ACHADOS).with_suffix(".md")
        nota.write_text("\n\n".join(notas), encoding="utf-8")
        qual.extend(["--nota", str(nota)])
    return subprocess.run(
        [*comando, *quem, *qual, *extra], capture_output=True, text=True, encoding="utf-8", check=False
    ).stdout


def recusa(motivo, parecer, saida):
    linha = next((um.strip() for um in saida.splitlines() if um.startswith("✗")), "")
    linha = re.sub(r'".*"', '"…"', linha)
    reservado = any(achado_reservado(em_achado(um)) for um in parecer["findings"])
    texto = dict(arquivo="", linha=0, oque=linha, repeticao=0, perigo=1, prova="")
    if linha and (reservado or achado_reservado(texto)):
        linha = "✗ motivo reservado"
    return Recusa(f"{motivo}: {linha}" if linha else motivo)


def head_e_registros(ambiente):
    pr = ler_pr(Cliente(ambiente), ambiente["PR_NUMBER"])
    return pr["head"], com_veredito(pr["registros"])


def ponta_da_revisao(ambiente, pasta):
    head = ambiente["LEFT_SHA"]
    if not parecer_da_ponta(pasta, head):
        raise Recusa("parecer incompatível com a entrega")
    return head


def encaminhar(ambiente, parecer):
    cliente = Cliente(ambiente)
    numero, inicial, head = ambiente["PR_NUMBER"], ambiente["HEAD_SHA"], ambiente["LEFT_SHA"]
    produto, pessoa = (parecer.get(campo, "dúvida") for campo in ("product", "requiresHuman"))
    texto = (
        f"- Causa: correção do revisor em arquivo grave, de `{inicial}` para `{head}`. A correção não é aprovação.\n"
        f"- O revisor marcou: risco {parecer['risk']}, muda o produto: {produto}, exige pessoa: {pessoa}.\n"
        f"- Quem age: chief. Leve a ponta a outro revisor independente na VPS, com os achados e testes "
        f"da [execução]({ambiente['RUN_URL']}).\n"
        "- O que libera: CLEAN independente e prova deste SHA, decisão humana quando devida e checks verdes."
    )
    reserva_pr.main(ambiente, ["vigiar"])
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    reserva_pr.main(ambiente, ["vigiar"])
    estado.via_api(cliente.pedir, numero, {estado.ATIVA}, estado.BLOQUEIO)
    registro = historico_paradas.da_fabrica("Parada", "correção do revisor em arquivo grave")
    try:
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": registro})
    except ErroDoGitHub as erro:
        logging.warning("Não gravei Parada na PR #%s: %s", numero, erro)
    return texto


def registrar(ambiente, pasta):
    inicial, head = ambiente["HEAD_SHA"], ponta_da_revisao(ambiente, pasta)
    if head_e_registros(ambiente)[0] != head:
        return "A PR recebeu outro commit durante a revisão: este parecer não vale para ele."
    parecer = json.loads((pasta / "review-findings.json").read_text(encoding="utf-8"))
    Path(ACHADOS).write_text(json.dumps([em_achado(um) for um in parecer["findings"]]), encoding="utf-8")
    saida = registrador(ambiente, parecer)
    ensaio = re.findall(r"(?m)^ *Veredito: (CLEAN|FINDINGS)$", saida)
    if len(ensaio) != 1:
        raise recusa("o registrador não aceitou os achados deste parecer", parecer, saida)
    limpo = "CLEAN" in ensaio
    conferir_coerencia(parecer, (pasta / "review-verdict.md").read_text(encoding="utf-8"), limpo)
    correcao_grave = inicial != head and grave(arquivos_do_revisor(pasta, inicial, head))
    if correcao_grave:
        ambiente = dict(ambiente, PONTA=head)
        if limpo:
            return encaminhar(ambiente, parecer)
        reserva_pr.main(ambiente, ["vigiar"])
    publicado = registrador(ambiente, parecer, "--publicar")
    if "Publicado; " not in publicado:
        raise recusa("o registrador não confirmou a publicação", parecer, publicado)
    atual, registros = head_e_registros(ambiente)
    if atual != head or not any(not falta_do_head(textos, head, "") for textos in registros):
        raise Recusa("o registro não apareceu na PR")
    if correcao_grave:
        return encaminhar(ambiente, parecer)
    anotar_prova(ambiente, parecer, limpo)
    return f"Registro publicado no head {head}."


def main(ambiente):
    cliente = Cliente(ambiente)
    pr = cliente.pedir("GET", f"pulls/{ambiente['PR_NUMBER']}")
    rascunho = pr["draft"] and da_fabrica(pr, cliente.repositorio)
    if not no_laco({**pr, "draft": False} if rascunho else pr, cliente.repositorio):
        return 0
    try:
        print(registrar(ambiente, Path("/tmp/delivery")))
    except Recusa as erro:
        print(f"::error::{erro}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(dict(os.environ)))
