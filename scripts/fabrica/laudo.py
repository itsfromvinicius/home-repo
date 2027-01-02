import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from scripts.fabrica import (
    atualiza_aviso,
    decisao,
    destravar,
    entrada,
    espera_conserto,
    estado,
    investigacao,
    porteiro,
    principal_quebrada,
    recibo,
    relato,
    resolvido,
    retorno,
    tentativas,
)
from scripts.fabrica import diagnostico as d
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.achado import arquivos_do_onde
from scripts.fabrica.entrega import Recusa
from scripts.freios.github_api import Cliente

PEDIDO = "<!-- fabrica:diagnostico-pedido -->"
INSTRUCAO = "### Instrução para a próxima execução\n\n"
DOSSIE = Path("/tmp/destrava")
ULTIMAS_LETRAS = 30000
LOGS_ANTERIORES = 2
SLUG = re.compile(r"[a-z0-9-]{3,80}")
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
DA_PERGUNTA = {"area", "pergunta", "recomendacao"}
CAMPOS = {
    "retomar": SEMPRE,
    "parar": SEMPRE,
    "resolvido": SEMPRE | {"commit", "teste"},
    "pessoa": SEMPRE | DA_PERGUNTA,
    "investigado": SEMPRE | {"destinos", "titulo", "comando", "trecho", "chave"},
}


def parada_a_diagnosticar(cliente, numero):
    parada = destravar.ler_parada(cliente, numero, estado.ATIVA)
    comentarios = cliente.todas(f"issues/{numero}/comments") if parada else []
    comentario, tentativa = destravar.ultimo(numero, comentarios)
    if not tentativa or not tentativa.achado.travada or estado.ESPERA_CONSERTO in parada.etiquetas:
        return None
    if tentativa.head != parada.head or destravar.retomada(cliente, numero, comentario):
        return None
    if not parada.head and entrada.implementando(cliente.repositorio, numero):
        return None
    solta = tentativa._replace(achado=tentativa.achado._replace(travada=False))
    limitada = tentativas.com_limite(solta, tentativas.recibos(numero, comentarios))
    if investigacao.pede(limitada.achado):
        if investigacao.e_conserto(cliente, parada):
            return None
    elif limitada.achado.causa != d.SEM_COMMIT:
        return None
    return parada, comentario, limitada


def pedido_da_issue(repo, numero):
    issue = entrada.ler_issue(repo, numero)
    return (entrada.em_texto(issue), "") if issue else None


def pedido_da_pr(cliente, parada):
    repo, numero = cliente.repositorio, parada.numero
    pr = cliente.pedir("GET", f"pulls/{numero}")
    achados = retorno.achados(repo, numero, parada.head, retorno.comentarios_da_pr(repo, numero))
    return f"# {pr['title']}\n\n{pr['body'] or ''}\n\n{achados}\n", estado.gh("pr", "diff", str(numero), "--repo", repo)


def logs_anteriores(comentarios, tentativa):
    vistas = [t.execucao for t in tentativas.recibos(tentativa.pr, comentarios) if t.execucao != tentativa.execucao]
    partes = []
    for execucao in list(dict.fromkeys(vistas))[-LOGS_ANTERIORES:]:
        try:
            log = d.ler(*execucao.split(":")).log[-ULTIMAS_LETRAS:]
        except destravar.NAO_LIDA as erro:
            log = f"log não lido: {type(erro).__name__}"
        partes.append(f"## Execução {execucao}\n\n{log}\n")
    return "\n".join(partes)


def investigar(cliente, parada, tentativa):
    comentarios = cliente.todas(f"issues/{parada.numero}/comments")
    repetida = tentativas.mesma_falha(tentativa, tentativas.recibos(parada.numero, comentarios))
    return {
        "caso.md": investigacao.caso(tentativa.achado, repetida),
        "anteriores.txt": logs_anteriores(comentarios, tentativa),
        "consertos.md": investigacao.lista(cliente),
    }


def preparar(cliente, parada, tentativa):
    pedido = pedido_da_pr(cliente, parada) if parada.head else pedido_da_issue(cliente.repositorio, parada.numero)
    if not pedido:
        return False
    log = d.ler(*tentativa.execucao.split(":")).log
    if not log.strip():
        log = atualiza_aviso.recusa_publicada(cliente.todas(f"issues/{parada.numero}/comments"))
    arquivos = {"pedido.md": pedido[0], "mudanca.diff": pedido[1], "log.txt": log[-ULTIMAS_LETRAS:]}
    arquivos |= {"caso.md": "Modo: sem commit\n", "anteriores.txt": "", "consertos.md": ""}
    if investigacao.pede(tentativa.achado):
        arquivos |= investigar(cliente, parada, tentativa)
    DOSSIE.mkdir(parents=True, exist_ok=True)
    for nome, texto in arquivos.items():
        (DOSSIE / nome).write_text(texto, encoding="utf-8")
    return True


def escolher(contexto):
    com_vaga = not destravar.sem_vaga_no_dia(contexto)
    cliente = contexto.cliente
    rota = f"issues?state=open&labels={quote(estado.ATIVA)}&sort=updated&direction=asc&per_page=100"
    for item in cliente.pedir("GET", rota):
        try:
            if execucao := pedir_diagnostico(contexto, item["number"], com_vaga):
                return item["number"], execucao
        except destravar.NAO_LIDA as erro:
            print(f"::warning::#{item['number']} não foi lida para diagnóstico: {erro}")
    return None


def ja_pedido(comentarios, execucao):
    pedido = False
    for comentario in comentarios:
        if any(tipo == recibo.DESISTIU for tipo, _ in recibo.do_conserto([comentario])):
            pedido = False
        pedido |= any(marca[4] == execucao and PEDIDO in corpo for marca, corpo in recibo.lidos([comentario]))
    return pedido


def pedir_diagnostico(contexto, numero, com_vaga):
    cliente = contexto.cliente
    achada = parada_a_diagnosticar(cliente, numero)
    if not achada:
        return None
    parada, comentario, tentativa = achada
    if ja_pedido(cliente.todas(f"issues/{numero}/comments"), tentativa.execucao):
        return None
    if ja_consertada(contexto, (parada, tentativa)):
        return None
    if not com_vaga or not preparar(cliente, parada, tentativa):
        return None
    corpo = {"body": f"{comentario['body']}\n{PEDIDO}"}
    cliente.pedir("PATCH", f"issues/comments/{comentario['id']}", corpo)
    return tentativa.execucao


def ja_consertada(contexto, alvo, causa="", contado=""):
    parada, tentativa = alvo
    if not investigacao.pede(tentativa.achado):
        return False
    cliente, chave = contexto.cliente, tentativa.achado.chave
    marcas = list(recibo.do_conserto(cliente.todas(f"issues/{parada.numero}/comments")))
    desistidos = {numero for tipo, numero in marcas if tipo == recibo.DESISTIU}
    achados = [n for n in investigacao.a_caminho(cliente, chave, causa) if n not in desistidos]
    if achados:
        espera_conserto.esperar(contexto, alvo, achados[0], contado or "Já há um conserto desta causa.")
        return True
    fechados = [n for n in investigacao.iguais(cliente, chave, causa) if n not in desistidos]
    if not fechados:
        return False
    if entrou := next((n for n in fechados if (recibo.ENTROU, n) in marcas), None):
        destravar.chamar_dono(contexto, alvo, entrou, contado or f"Causa: `{chave}`.")
        return True
    numero = fechados[0]
    motivo = f"Não abro outro conserto: já há o conserto #{numero} para esta causa."
    ao_chief(contexto, alvo, motivo, f"Confira o #{numero}; se ele não resolveu, investigue a causa.")
    return True


def campos(destino, destinos):
    extras = set()
    if destino == "investigado":
        extras |= {"tamanho"} if "maior" in destinos else set()
        extras |= DA_PERGUNTA if "dono" in destinos else set()
    return CAMPOS[destino] | extras


def investigacao_valida(laudo):
    destinos = laudo["destinos"]
    if not isinstance(destinos, list) or not set(destinos) <= set(investigacao.NOMES) or set(destinos) <= {"dono"}:
        return False
    return bool(SLUG.fullmatch(laudo["chave"])) and "\n" not in laudo["titulo"]


def pergunta_valida(laudo):
    return "area" not in laudo or (laudo["area"] in AREAS and laudo["pergunta"].count("?") == 1)


def valido(laudo):
    destino = laudo.pop("destino")
    if set(laudo) != campos(destino, laudo.get("destinos", ())) or not all(laudo.values()):
        return None
    if destino == "investigado" and not investigacao_valida(laudo):
        return None
    return laudo | {"destino": destino} if pergunta_valida(laudo) else None


def ler_laudo(arquivo):
    try:
        bruto = json.loads(arquivo.read_text(encoding="utf-8"))
        return valido({nome: t if nome == "destinos" else relato.conferir(t) for nome, t in bruto.items()})
    except (OSError, ValueError, KeyError, TypeError, AttributeError, Recusa):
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
    texto = f"{em_texto(laudo, tentativa)}\n\n{INSTRUCAO}{laudo['proximo']}"
    destravar.gravar(contexto, tentativa, texto, contexto.agora)
    execucao = rt.cliente_da_fabrica(contexto.cliente).pedir(
        "GET", f"actions/runs/{tentativa.execucao.partition(':')[0]}"
    )
    destravar.retomar(contexto, parada, tentativa, execucao)


def perguntar(contexto, parada, laudo, contado):
    acao = f"({laudo['area']}) {laudo['pergunta']} Recomendo: {laudo['recomendacao']}"
    texto = decisao.em_texto(contado, decisao.Decisao("dono", acao, "a resposta registrada aqui."))
    comentar(contexto, parada, texto)
    destravar.mudar(contexto, parada, estado.PESSOA, laudo["pergunta"])


def encaminhar(contexto, alvo, laudo):
    parada, tentativa = alvo
    if ja_consertada(contexto, alvo, laudo["chave"], em_texto(laudo, tentativa)):
        return
    numero = investigacao.abrir(contexto.escrita, laudo, tentativa.achado.chave, parada.numero)
    maior = "maior" in laudo["destinos"]
    feito = f"Problema maior aberto em #{numero}." if maior else f"Conserto aberto em #{numero}."
    contado = f"{em_texto(laudo, tentativa)} {feito}"
    if "dono" in laudo["destinos"]:
        perguntar(contexto, parada, laudo, contado)
        return
    espera_conserto.esperar(contexto, alvo, numero, contado)


def encerrar(contexto, parada, contado, prova):
    comentar(contexto, parada, f"{contado}\n\n{prova}\n\nChief: confira o pedido e feche a issue.")
    contexto.escrita.pedir("DELETE", f"issues/{parada.numero}/labels/{estado.ATIVA}")


def comentar(contexto, parada, texto):
    contexto.cliente.pedir("POST", f"issues/{parada.numero}/comments", {"body": f"{texto}\n\n{entrada.AVISO}"})


def em_texto(laudo, tentativa):
    investiga = investigacao.pede(tentativa.achado)
    inicio = "O diagnóstico investigou a falha." if investiga else "O agente terminou sem commit."
    return f"{inicio} {laudo['causa']} Prova: {laudo['prova']}"


def aplicar(contexto, escolhida, laudo, conferido):
    numero, execucao = escolhida
    achada = parada_a_diagnosticar(contexto.cliente, numero)
    if not achada or achada[2].execucao != execucao:
        return print(f"#{numero}: mudou durante o diagnóstico; nada foi feito")
    parada, _, tentativa = achada
    if not laudo:
        return ao_chief(
            contexto, (parada, tentativa), "O diagnóstico não terminou ou veio fora do formato.", "Leia a execução."
        )
    return seguir(contexto, (parada, tentativa), laudo, conferido)


def seguir(contexto, alvo, laudo, conferido):
    parada, tentativa = alvo
    destino, investiga = laudo["destino"], investigacao.pede(tentativa.achado)
    contado = em_texto(laudo, tentativa)
    if destino == "retomar" and not investiga:
        return retomar(contexto, parada, tentativa, laudo)
    if destino == "investigado" and investiga:
        return encaminhar(contexto, alvo, laudo)
    if destino == "pessoa":
        return perguntar(contexto, parada, laudo, contado)
    if conferido.get("prova") and investiga:
        acao = "Confira o conserto e libere esta parada; o pedido dela continua por fazer."
        return ao_chief(contexto, alvo, f"{contado} {conferido['prova']}", acao)
    if conferido.get("prova") and not parada.head:
        conferido = no_onde(contexto.cliente, parada.numero, laudo["commit"], conferido)
        if "prova" in conferido:
            return encerrar(contexto, parada, contado, conferido["prova"])
    return ao_chief(contexto, alvo, contado + o_que_nao_fiz(destino, conferido), laudo["proximo"])


def o_que_nao_fiz(destino, conferido):
    if destino == "resolvido":
        return f" Não encerro como resolvido: {conferido.get('falta', 'isto é uma PR')}."
    if destino == "parar":
        return ""
    return f" Não faço `{destino}`: a investigação não repete o trabalho, e o sem commit não abre conserto."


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


def vigiar_a_main(contexto):
    try:
        principal_quebrada.vigiar(contexto)
    except destravar.NAO_LIDA as erro:
        print(f"::warning::a main não foi conferida: {erro}")


def vigiar_os_consertos(contexto):
    try:
        for aviso in espera_conserto.vigiar(contexto):
            print(f"::warning::{aviso}")
    except destravar.NAO_LIDA as erro:
        print(f"::warning::quem espera conserto não foi conferido: {erro}")


def main(comando, ambiente):
    if comando == "anexar":
        numero, head = ambiente["NUMERO"], ambiente.get("HEAD_SHA", "")
        return anexar(Cliente(ambiente), numero, head, Path(ambiente["ARQUIVO"]))
    if ambiente.get("FABRICA_DESTRAVA") != porteiro.LIGADA:
        return print("desligado")
    if comando == "escolher":
        contexto = do_ambiente(ambiente)
        vigiar_a_main(contexto)
        vigiar_os_consertos(contexto)
        escolhida = escolher(contexto)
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
    main(sys.argv[1], dict(rt.entrar(os.environ)))
