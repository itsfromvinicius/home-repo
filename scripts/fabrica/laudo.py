import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from scripts.fabrica import (
    decisao,
    destravar,
    entrada,
    estado,
    porteiro,
    recibo,
    relato,
    resolvido,
    retorno,
    tentativas,
)
from scripts.fabrica import diagnostico as d
from scripts.fabrica.achado import arquivos_do_onde
from scripts.fabrica.entrega import Recusa
from scripts.freios.github_api import Cliente

PEDIDO = "<!-- fabrica:diagnostico-pedido -->"
INSTRUCAO = "### Instrução para a próxima execução\n\n"
DOSSIE = Path("/tmp/destrava")
ULTIMAS_LETRAS = 30000
AREAS = {
    "dinheiro",
    "publicação",
    "segredo",
    "permissão",
    "ação sem volta",
    "regra de mescla",
    "skill novo",
    "produto",
}
SEMPRE = {"causa", "prova", "proximo"}
CAMPOS = {
    "retomar": SEMPRE,
    "parar": SEMPRE,
    "resolvido": SEMPRE | {"commit", "teste"},
    "pessoa": SEMPRE | {"area", "pergunta", "recomendacao"},
}


def parada_sem_commit(cliente, numero):
    parada = destravar.ler_parada(cliente, numero, estado.ATIVA)
    comentarios = cliente.todas(f"issues/{numero}/comments") if parada else []
    comentario, tentativa = destravar.ultimo(numero, comentarios)
    if not tentativa or tentativa.achado.causa != d.SEM_COMMIT or not tentativa.achado.travada:
        return None
    if tentativa.head != parada.head or destravar.retomada(cliente, numero, comentario):
        return None
    if not parada.head and entrada.implementando(cliente.repositorio, numero):
        return None
    solta = tentativa._replace(achado=tentativa.achado._replace(travada=False))
    if tentativas.com_limite(solta, tentativas.recibos(numero, comentarios)).achado.travada:
        return None
    return parada, comentario, solta


def pedido_da_issue(repo, numero):
    issue = entrada.ler_issue(repo, numero)
    return (entrada.em_texto(issue), "") if issue else None


def pedido_da_pr(cliente, parada):
    repo, numero = cliente.repositorio, parada.numero
    pr = cliente.pedir("GET", f"pulls/{numero}")
    achados = retorno.achados(repo, numero, parada.head, retorno.comentarios_da_pr(repo, numero))
    return f"# {pr['title']}\n\n{pr['body'] or ''}\n\n{achados}\n", estado.gh("pr", "diff", str(numero), "--repo", repo)


def preparar(cliente, parada, tentativa):
    pedido = pedido_da_pr(cliente, parada) if parada.head else pedido_da_issue(cliente.repositorio, parada.numero)
    if not pedido:
        return False
    log = d.ler(*tentativa.execucao.split(":")).log
    DOSSIE.mkdir(parents=True, exist_ok=True)
    for nome, texto in zip(("pedido.md", "mudanca.diff", "log.txt"), (*pedido, log[-ULTIMAS_LETRAS:]), strict=True):
        (DOSSIE / nome).write_text(texto, encoding="utf-8")
    return True


def escolher(contexto):
    if destravar.sem_vaga_no_dia(contexto):
        return None
    cliente = contexto.cliente
    rota = f"issues?state=open&labels={quote(estado.ATIVA)}&sort=updated&direction=asc&per_page=100"
    for item in cliente.pedir("GET", rota):
        try:
            if execucao := pedir_diagnostico(cliente, item["number"]):
                return item["number"], execucao
        except destravar.NAO_LIDA as erro:
            print(f"::warning::#{item['number']} não foi lida para diagnóstico: {erro}")
    return None


def ja_pedido(comentarios, execucao):
    return any(marca[4] == execucao and PEDIDO in corpo for marca, corpo in recibo.lidos(comentarios))


def pedir_diagnostico(cliente, numero):
    achada = parada_sem_commit(cliente, numero)
    if not achada:
        return None
    parada, comentario, tentativa = achada
    if ja_pedido(cliente.todas(f"issues/{numero}/comments"), tentativa.execucao):
        return None
    if not preparar(cliente, parada, tentativa):
        return None
    corpo = {"body": f"{comentario['body']}\n{PEDIDO}"}
    cliente.pedir("PATCH", f"issues/comments/{comentario['id']}", corpo)
    return tentativa.execucao


def valido(laudo):
    destino = laudo.pop("destino")
    if set(laudo) != CAMPOS[destino] or not all(laudo.values()):
        return None
    if destino == "pessoa" and (laudo["area"] not in AREAS or laudo["pergunta"].count("?") != 1):
        return None
    return laudo | {"destino": destino}


def ler_laudo(arquivo):
    try:
        bruto = json.loads(arquivo.read_text(encoding="utf-8"))
        return valido({nome: relato.conferir(texto) for nome, texto in bruto.items()})
    except (OSError, ValueError, KeyError, AttributeError, Recusa):
        return None


def conferir(laudo, repositorio):
    if not laudo or laudo["destino"] != "resolvido":
        return {}
    try:
        return {"prova": resolvido.conferir(f"{laudo['commit']} {laudo['teste']}", repositorio)}
    except resolvido.Falta as falta:
        return {"falta": str(falta)}


def no_onde(cliente, numero, commit, conferido):
    corpo = cliente.pedir("GET", f"issues/{numero}").get("body") or ""
    try:
        resolvido.mexe_no_onde(commit, arquivos_do_onde(corpo))
    except resolvido.Falta as falta:
        return {"falta": str(falta)}
    return conferido


def ao_chief(contexto, alvo, motivo, acao):
    parada, tentativa = alvo
    parou = tentativa._replace(achado=tentativa.achado._replace(travada=True))
    texto = decisao.em_texto(motivo, decisao.Decisao("chief", acao, decisao.VOLTA))
    destravar.gravar(contexto, parou, f"{texto}\n{PEDIDO}", contexto.agora)
    destravar.mudar(contexto, parada, estado.BLOQUEIO, motivo)


def retomar(contexto, parada, tentativa, laudo):
    texto = f"{em_texto(laudo)}\n\n{INSTRUCAO}{laudo['proximo']}"
    destravar.gravar(contexto, tentativa, texto, contexto.agora)
    execucao = contexto.cliente.pedir("GET", f"actions/runs/{tentativa.execucao.partition(':')[0]}")
    destravar.retomar(contexto, parada, tentativa, execucao)


def perguntar(contexto, parada, laudo):
    acao = f"({laudo['area']}) {laudo['pergunta']} Recomendo: {laudo['recomendacao']}"
    texto = decisao.em_texto(em_texto(laudo), decisao.Decisao("dono", acao, "a resposta registrada aqui."))
    comentar(contexto, parada, texto)
    destravar.mudar(contexto, parada, estado.PESSOA, laudo["pergunta"])


def encerrar(contexto, parada, laudo, prova):
    comentar(contexto, parada, f"{em_texto(laudo)}\n\n{prova}\n\nChief: confira o pedido e feche a issue.")
    contexto.escrita.pedir("DELETE", f"issues/{parada.numero}/labels/{estado.ATIVA}")


def comentar(contexto, parada, texto):
    contexto.cliente.pedir("POST", f"issues/{parada.numero}/comments", {"body": f"{texto}\n\n{entrada.AVISO}"})


def em_texto(laudo):
    return f"O agente terminou sem commit. {laudo['causa']} Prova: {laudo['prova']}"


def aplicar(contexto, escolhida, laudo, conferido):
    numero, execucao = escolhida
    achada = parada_sem_commit(contexto.cliente, numero)
    if not achada or achada[2].execucao != execucao:
        return print(f"#{numero}: mudou durante o diagnóstico; nada foi feito")
    parada, _, tentativa = achada
    if not laudo:
        return ao_chief(
            contexto, (parada, tentativa), "O diagnóstico não terminou ou veio fora do formato.", "Leia a execução."
        )
    if laudo["destino"] == "retomar":
        return retomar(contexto, parada, tentativa, laudo)
    if laudo["destino"] == "pessoa":
        return perguntar(contexto, parada, laudo)
    if conferido.get("prova") and not parada.head:
        conferido = no_onde(contexto.cliente, numero, laudo["commit"], conferido)
        if "prova" in conferido:
            return encerrar(contexto, parada, laudo, conferido["prova"])
    falta = f" Não encerro como resolvido: {conferido.get('falta', 'isto é uma PR')}."
    motivo = em_texto(laudo) + (falta if laudo["destino"] == "resolvido" else "")
    return ao_chief(contexto, (parada, tentativa), motivo, laudo["proximo"])


def instrucao(numero, head, comentarios):
    comentario, tentativa = destravar.ultimo(numero, comentarios)
    if not tentativa or tentativa.head != head or tentativa.achado.travada:
        return ""
    texto = comentario["body"].partition(INSTRUCAO)[2].partition(entrada.AVISO)[0].strip()
    if not texto:
        return ""
    aviso = "Sugestão de um agente que leu a execução anterior, que terminou sem commit. O pedido vale mais que ela."
    return f"\n## Instrução do diagnóstico\n\n{aviso}\n\n{texto}\n"


def anexar(cliente, numero, head, arquivo):
    with arquivo.open("a", encoding="utf-8") as saida:
        saida.write(instrucao(numero, head, cliente.todas(f"issues/{numero}/comments")))


def do_ambiente(ambiente):
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["MUTACAO_PAT"]})
    return destravar.Contexto(Cliente(ambiente), escrita, ambiente, datetime.now(UTC))


def main(comando, ambiente):
    if comando == "anexar":
        numero, head = ambiente["NUMERO"], ambiente.get("HEAD_SHA", "")
        return anexar(Cliente(ambiente), numero, head, Path(ambiente["ARQUIVO"]))
    if ambiente.get("FABRICA_DESTRAVA") != porteiro.LIGADA:
        return print("desligado")
    if comando == "escolher":
        escolhida = escolher(do_ambiente(ambiente))
        if escolhida:
            with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
                saida.write("numero={}\nexecucao={}\n".format(*escolhida))
        return None
    laudo, conferido = ler_laudo(Path(ambiente["LAUDO"])), Path(ambiente["CONFERIDO"])
    if comando == "conferir":
        return conferido.write_text(json.dumps(conferir(laudo, ambiente["GH_REPO"])), encoding="utf-8")
    visto = json.loads(conferido.read_text(encoding="utf-8")) if conferido.is_file() else {}
    return aplicar(do_ambiente(ambiente), (int(ambiente["NUMERO"]), ambiente["EXECUCAO"]), laudo, visto)


if __name__ == "__main__":
    main(sys.argv[1], dict(os.environ))
