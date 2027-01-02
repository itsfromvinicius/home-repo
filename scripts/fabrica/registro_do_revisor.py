import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from scripts.fabrica import estado, funciona, prova_pedida, reserva_pr, segunda, ultima_revisao
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.fabrica.entrega import git, parecer_da_ponta
from scripts.fabrica.porteiro import da_fabrica, no_laco
from scripts.fabrica.testes_do_parecer import nota_dos_testes
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr
from scripts.freios.registro_da_pr import COMPLETA, DEPOIS, achado_reservado, com_veredito
from scripts.freios.registro_texto import falta_do_head

ACHADOS = "/tmp/achados.json"
SECOES = ("Standards", "Spec")
OUTRO_COMMIT = "A PR recebeu outro commit durante a revisão: este parecer não vale para ele."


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


def commits_conferidos(pasta, inicial, ponta):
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
    return ultima_revisao.commits_do_revisor(inicial, ponta)


def nota_das_provas(parecer, medidas):
    linhas = [f"- Comando: {uma_linha(p['command'])} | {uma_linha(p['result'])}" for p in parecer["proofs"]]
    linhas += [f"- Só depois do merge: {uma_linha(falta)}" for falta in parecer.get("proofAfterMerge", [])]
    if medidas:
        linhas += ["", f"Provas medidas pelo script:{medidas}"]
    return "\n".join(["Provas que o revisor diz ter rodado:", "", *linhas])


def falta_o_teste(ambiente, provas):
    if not prova_pedida.reprovada(provas):
        return False
    dados = ler_pr(Cliente(ambiente), ambiente["PR_NUMBER"])
    return prova_pedida.falta_no_commit(dados, dados["head"], None)


def anotar_prova(ambiente, parecer, limpo, provas):
    if not limpo or not parecer.get("proofs"):
        return
    if not parecer.get("proofAfterMerge") and falta_o_teste(ambiente, provas):
        return
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print(f"prova={DEPOIS if parecer.get('proofAfterMerge') else COMPLETA}", file=saida)


def prova_da_porta(parecer):
    dita = parecer.get("doorProof")
    return [f"Prova da porta e do alcance: {uma_linha(dita)}"] if dita else []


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
    if commits := ambiente.get("COMMITS_DO_REVISOR"):
        notas.append("\n".join(f"- Commit do revisor: {commit}" for commit in commits.split()))
    if serio := ambiente.get("CASO_SERIO"):
        notas.append(f"{ultima_revisao.PEDE_SEGUNDA}{serio}")
    if sem_teste := ambiente.get("SEM_TESTE"):
        notas.append(f"{ultima_revisao.SEM_TESTE}{sem_teste}")
    qual.extend(["--muda-produto", parecer.get("product", "dúvida")])
    qual.extend(["--exige-pessoa", parecer.get("requiresHuman", "dúvida")])
    qual.extend(["--porta", parecer.get("door", "one-way"), "--alcance", parecer.get("blastRadius", "grande")])
    notas.extend(prova_da_porta(parecer))
    if parecer.get("proofs"):
        notas.append(nota_das_provas(parecer, ambiente.get("PROVA_MEDIDA", "")))
    if parecer["findings"]:
        achados = [dict(um, security=achado_reservado(em_achado(um))) for um in parecer["findings"]]
        notas.append(nota_dos_testes(achados))
    if notas:
        nota = Path(ACHADOS).with_suffix(".md")
        nota.write_text("\n\n".join(notas), encoding="utf-8")
        qual.extend(["--nota", str(nota)])
    raiz = ambiente.get("RAIZ")
    return subprocess.run(
        [*comando, *quem, *qual, *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        cwd=raiz,
        env=dict(ambiente) if raiz else None,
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


def pedir_a_segunda(ambiente, serio):
    texto = (
        f"Conserto sério na primeira revisão, de `{ambiente['HEAD_SHA']}` para `{ambiente['LEFT_SHA']}`: {serio} "
        f"([execução]({ambiente['RUN_URL']})). A Fábrica pede a segunda e última revisão."
        f"\n{segunda.MARCA.format(ambiente['LEFT_SHA'])}"
    )
    Cliente(ambiente).pedir("POST", f"issues/{ambiente['PR_NUMBER']}/comments", {"body": texto})
    return texto


def parar(ambiente, pr, motivo):
    if ambiente.get("SEM_RESERVA"):
        rota = f"issues/{ambiente['PR_NUMBER']}/labels"
        Cliente(ambiente).pedir("POST", rota, {"labels": [estado.BLOQUEIO]})
    estado.na_pr(estado.gh, pr, estado.BLOQUEIO, motivo=motivo)


def parar_sem_prova(ambiente, faltam):
    cliente, numero = Cliente(ambiente), ambiente["PR_NUMBER"]
    motivo = "conserto de código da segunda revisão sem teste que falhe sem ele e passe com ele"
    parar(ambiente, cliente.pedir("GET", f"pulls/{numero}"), motivo)
    commits = ", ".join(f"`{commit}`" for commit in faltam)
    texto = (
        f"A PR parou: {motivo} (commits {commits}; [execução]({ambiente['RUN_URL']})). "
        "Não há terceira revisão: complete o teste no mesmo ramo."
    )
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    return texto


def responder_se_funciona(ambiente, parecer):
    if not (resposta := parecer.get("works")):
        return None
    cliente, numero = Cliente(ambiente), ambiente["PR_NUMBER"]
    pr = cliente.pedir("GET", f"pulls/{numero}")
    corpo = funciona.no_alto(pr["body"] or "", funciona.secao(parecer))
    cliente.pedir("PATCH", f"pulls/{numero}", {"body": corpo})
    if not (motivo := funciona.motivo_da_parada(resposta)):
        return None
    if not ambiente.get("SEM_RESERVA"):
        reserva_pr.main(dict(ambiente, PONTA=ambiente["LEFT_SHA"]), ["vigiar"])
    parar(ambiente, pr, motivo)
    texto = f"A PR parou: {motivo} ([execução]({ambiente['RUN_URL']})). Não abre outra revisão por isso."
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    return texto


def na_segunda(ambiente):
    return ultima_revisao.foi_a_segunda(ler_pr(Cliente(ambiente), ambiente["PR_NUMBER"])["registros"])


def julgar_conserto(ambiente, pasta, parecer, limpo):
    inicial, head = ambiente["HEAD_SHA"], ambiente["LEFT_SHA"]
    commits = commits_conferidos(pasta, inicial, head)
    faltam = ultima_revisao.sem_prova(pasta, inicial, head)
    segunda = na_segunda(ambiente)
    serio = None if segunda else ultima_revisao.caso_serio(parecer.get("fixed") or [], commits, faltam)
    sem_teste = faltam if segunda else []
    if limpo and (sem_teste or serio):
        if not ambiente.get("SEM_RESERVA"):
            reserva_pr.main(dict(ambiente, PONTA=head), ["vigiar"])
        return ambiente, parar_sem_prova(ambiente, sem_teste) if segunda else pedir_a_segunda(ambiente, serio)
    notas = {"COMMITS_DO_REVISOR": " ".join(commits), "CASO_SERIO": serio or "", "SEM_TESTE": " ".join(sem_teste)}
    return dict(ambiente, **notas), None


def registrar(ambiente, pasta):
    inicial, head = ambiente["HEAD_SHA"], ponta_da_revisao(ambiente, pasta)
    if head_e_registros(ambiente)[0] != head:
        return OUTRO_COMMIT
    parecer = json.loads((pasta / "review-findings.json").read_text(encoding="utf-8"))
    Path(ACHADOS).write_text(json.dumps([em_achado(um) for um in parecer["findings"]]), encoding="utf-8")
    provas = ultima_revisao.provas_medidas(pasta, head)
    ambiente = dict(ambiente, PROVA_MEDIDA=prova_pedida.linhas_da_prova(provas))
    saida = registrador(ambiente, parecer)
    ensaio = re.findall(r"(?m)^ *Veredito: (CLEAN|FINDINGS)$", saida)
    if len(ensaio) != 1:
        raise recusa("o registrador não aceitou os achados deste parecer", parecer, saida)
    limpo = "CLEAN" in ensaio
    conferir_coerencia(parecer, (pasta / "review-verdict.md").read_text(encoding="utf-8"), limpo)
    if parada := responder_se_funciona(ambiente, parecer):
        return parada
    if inicial != head:
        ambiente, encaminhado = julgar_conserto(ambiente, pasta, parecer, limpo)
        if encaminhado:
            return encaminhado
    publicado = registrador(ambiente, parecer, "--publicar")
    if "Publicado; " not in publicado:
        raise recusa("o registrador não confirmou a publicação", parecer, publicado)
    atual, registros = head_e_registros(ambiente)
    if atual != head or not any(not falta_do_head(textos, head, "") for textos in registros):
        raise Recusa("o registro não apareceu na PR")
    anotar_prova(ambiente, parecer, limpo, provas)
    return f"Registro publicado no head {head}."


FALHAS = (Recusa, ErroDoGitHub, subprocess.CalledProcessError, OSError, ValueError, KeyError)


def dito_da_falha(erro):
    return str(erro) if isinstance(erro, Recusa) else type(erro).__name__


def dizer_a_falha(cliente, ambiente, motivo):
    texto = (
        f"O registro desta revisão falhou: {motivo}. A revisão entregue conta no teto e nenhuma outra é pedida "
        f"para cobrir o registro; o chief confere ([execução]({ambiente.get('RUN_URL', '')}))."
    )
    cliente.pedir("POST", f"issues/{ambiente['PR_NUMBER']}/comments", {"body": texto})


def esperar_a_ponta(cliente, ambiente):
    for pausa in (1, 2, 4, 8, 0):
        if cliente.pedir("GET", f"pulls/{ambiente['PR_NUMBER']}")["head"]["sha"] == ambiente["LEFT_SHA"]:
            return
        time.sleep(pausa)


def motivo_sem_registro(cliente, ambiente, pasta):
    try:
        esperar_a_ponta(cliente, ambiente)
        dito = registrar(ambiente, pasta)
    except FALHAS as erro:
        return dito_da_falha(erro)
    return dito if dito == OUTRO_COMMIT else None


def registrar_guardada(cliente, ambiente, pasta):
    motivo = motivo_sem_registro(cliente, ambiente, pasta)
    if motivo:
        numero = ambiente["PR_NUMBER"]
        cliente.pedir("POST", f"issues/{numero}/labels", {"labels": [estado.BLOQUEIO]})
        dizer_a_falha(cliente, ambiente, motivo)


def main(ambiente):
    cliente = Cliente(ambiente)
    pr = cliente.pedir("GET", f"pulls/{ambiente['PR_NUMBER']}")
    rascunho = pr["draft"] and da_fabrica(pr, cliente.repositorio)
    if not no_laco({**pr, "draft": False} if rascunho else pr, cliente.repositorio):
        return 0
    try:
        print(registrar(ambiente, Path("/tmp/delivery")))
    except FALHAS as erro:
        dizer_a_falha(cliente, ambiente, dito_da_falha(erro))
        if not isinstance(erro, Recusa):
            raise
        print(f"::error::{erro}")
        return 1
    return 0


def comando(argumentos, ambiente):
    if not argumentos:
        return main(ambiente)
    registrar_guardada(Cliente(ambiente), ambiente, Path(argumentos[0]))
    return 0


if __name__ == "__main__":
    sys.exit(comando(sys.argv[1:], dict(rt.entrar(os.environ))))
