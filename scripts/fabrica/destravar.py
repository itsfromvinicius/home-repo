import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from typing import NamedTuple
from urllib.parse import quote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import decisao, entrada, estado, etiqueta_repetida, fila, historico_paradas, investigacao
from scripts.fabrica import porteiro, recibo
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica import tentativas, travas
from scripts.freios.github_api import Cliente, ErroDoGitHub
from scripts.freios.sim_no_pedido import ler_julgada

PRAZO_DO_DIAGNOSTICO = timedelta(hours=6)
SEM_HORA = timedelta(hours=5)
LIMITE_DO_GITHUB = timedelta(hours=1)
DE_PR = {
    "agent-review.yml": "agent:review",
    "agent-implement-pr.yml": "agent:implement",
    "agent-update-branch.yml": estado.ATUALIZAR,
}
REPETE = {d.PASSAGEIRA, d.TEMPO, d.MORTO, d.NAO_GRAVADO, d.RAMO_ATRASADO, d.CANCELADA}
RUINS = ("failure", "cancelled")
NAO_TOCAR = {"do-not-merge", "agent:chief"}
PROPRIO_CONSERTO = "é o próprio conserto, e a falha nele não abre outro"
LIMITE = "acabou o limite de tentativas automáticas, com falhas diferentes; abra a execução e ache a causa"
HORA = re.compile(r"resets (?:([A-Z][a-z]{2}) (\d{1,2}),? (?:at )?)?(\d{1,2})(?::(\d{2}))?(am|pm) \(UTC\)")


class Contexto(NamedTuple):
    cliente: object
    escrita: object
    ambiente: dict
    agora: datetime


class Parada(NamedTuple):
    numero: int
    etiquetas: frozenset
    marca: str
    head: str
    ramo: str


def ler_parada(cliente, numero, marca):
    item = cliente.pedir("GET", f"issues/{numero}")
    marcas = fila.etiquetas(item)
    if item["state"] != "open" or marca not in marcas or marcas & {*estado.ESTADOS, *NAO_TOCAR} - {marca}:
        return None
    head = ramo = ""
    if "pull_request" in item:
        pr = cliente.pedir("GET", f"pulls/{numero}")
        evento = {"pull_request": pr, "repository": pr["base"]["repo"]}
        if pr["draft"] or porteiro.da_pr(evento, cliente.repositorio):
            return None
        head, ramo = pr["head"]["sha"], pr["head"]["ref"]
    return Parada(numero, marcas, marca, head, ramo)


def ultimo(numero, comentarios):
    nossos = [item for item in comentarios if list(recibo.lidos([item]))]
    if not nossos:
        return None, None
    return nossos[-1], tentativas.recibos(numero, nossos)[-1]


def retomada(cliente, numero, comentario):
    return any(
        e["event"] == "labeled" and e["label"]["name"] == estado.ATIVA and e["created_at"] > comentario["created_at"]
        for e in cliente.todas(f"issues/{numero}/events")
    )


def volta_da_cota(texto, fim):
    achado = HORA.search(texto)
    if not achado:
        return fim + SEM_HORA
    mes, dia, hora, minuto, metade = achado.groups()
    try:
        volta = fim.replace(hour=int(hora) % 12 + {"am": 0, "pm": 12}[metade], minute=int(minuto or 0), second=0)
        if mes:
            volta = volta.replace(month=datetime.strptime(mes, "%b").month, day=int(dia))
        if volta <= fim:
            volta = volta.replace(year=volta.year + 1) if mes else volta + timedelta(days=1)
    except ValueError:
        return fim + SEM_HORA
    return volta if volta <= fim + timedelta(days=8) else fim + SEM_HORA


def quando_volta(achado, execucao):
    fim = datetime.fromisoformat(execucao["updated_at"])
    if achado.chave == "cota":
        return volta_da_cota(achado.evidencia, fim)
    return fim + LIMITE_DO_GITHUB if achado.chave == "limite-do-github" else fim


def da_issue(contexto, parada):
    if contexto.ambiente.get("FABRICA_FILA") != porteiro.LIGADA:
        return "a fila de implementações está desligada"
    repo = contexto.cliente.repositorio
    for pr in entrada.paginas(f"repos/{repo}/pulls?state=open&per_page=100"):
        ramo = porteiro.RAMO.fullmatch(pr["head"]["ref"])
        if ramo and int(ramo[1]) == parada.numero:
            return f"a PR #{pr['number']} já está aberta para esta issue"
    return None


def da_pr(contexto, parada, execucao):
    cliente = contexto.cliente
    pr, dados = cliente.pedir("GET", f"pulls/{parada.numero}"), ler_julgada(cliente, parada.numero)
    if pedido := d.espera_pessoa(dados, cliente, pr):
        return f"espera uma pessoa: {pedido}"
    pedido = pedido_de(parada, execucao)
    if "agent-implement-pr" in execucao["path"] and (aviso := travas.sem_robo(cliente, pr, dados)):
        return aviso.motivo
    if pedido == estado.ATUALIZAR:
        return None
    return entrada.teto_da_pr(cliente, pr, pedido, str(execucao["id"]))


def impedimento(contexto, parada, execucao):
    return da_pr(contexto, parada, execucao) if parada.head else da_issue(contexto, parada)


def pedido_de(parada, execucao):
    return DE_PR[execucao["path"].split("/")[-1]] if parada.head else fila.ESPERA


def explicar(contexto, nova, motivo, volta):
    achado = nova.achado
    fabrica = rt.da_fabrica(contexto.cliente.repositorio)
    url = f"https://github.com/{fabrica}/actions/runs/{nova.execucao.partition(':')[0]}"
    texto = f"A [execução]({url}) parou por {achado.causa} (`{achado.chave}`)."
    if motivo or achado.travada or achado.causa not in REPETE:
        completo = f"{texto} Não retomo: {motivo}." if motivo else f"{texto} Não retomo."
        return decisao.em_texto(completo, decisao.escolher(achado, motivo))
    espera = f", depois de {volta:%d/%m %H:%M} UTC" if volta > contexto.agora else ""
    return f"{texto} A Fábrica vai {achado.destino}{espera}."


def anotar(contexto, nova, motivo, volta):
    texto = explicar(contexto, nova, motivo, volta)
    if motivo or nova.achado.causa not in REPETE:
        nova = nova._replace(achado=nova.achado._replace(travada=True))
    gravar(contexto, nova, texto, volta)
    return nova


def gravar(contexto, nova, texto, volta):
    marca = f"<!-- fabrica:volta {volta.isoformat()} -->"
    corpo = f"{tentativas.recibo(nova)}\n{marca}\n{texto}\n\n{entrada.AVISO}"
    contexto.cliente.pedir("POST", f"issues/{nova.pr}/comments", {"body": corpo})


def mudar(contexto, parada, destino, motivo=""):
    if destino == fila.ESPERA:
        fila.criar_etiqueta(contexto.escrita)
    estado.trocar(parada.etiquetas, destino, estado.por_api(contexto.escrita.pedir, parada.numero))
    if parada.head and destino in historico_paradas.PARADAS:
        corpo = historico_paradas.da_fabrica("Parada", motivo)
        contexto.cliente.pedir("POST", f"issues/{parada.numero}/comments", {"body": corpo})
    print(f"#{parada.numero}: {destino}")


def destino_de_quem_para(contexto, parada, achado):
    if achado.causa == d.DECISAO:
        return estado.PESSOA
    if parada.head and d.espera_pessoa(ler_julgada(contexto.cliente, parada.numero)):
        return estado.PESSOA
    return estado.BLOQUEIO


def parar(contexto, parada, nova, motivo):
    anotar(contexto, nova, motivo, contexto.agora)
    mudar(contexto, parada, destino_de_quem_para(contexto, parada, nova.achado), motivo)


def sem_investigar(contexto, parada, nova, historico):
    if not investigacao.pede(nova.achado):
        return None
    if investigacao.e_conserto(contexto.cliente, parada):
        return PROPRIO_CONSERTO
    return LIMITE if nova.achado.travada and not tentativas.mesma_falha(nova, historico) else None


def soltar_do_conserto(contexto, parada):
    if estado.ESPERA_CONSERTO not in parada.etiquetas:
        return parada
    contexto.escrita.pedir("DELETE", f"issues/{parada.numero}/labels/{estado.ESPERA_CONSERTO}")
    return parada._replace(etiquetas=parada.etiquetas - {estado.ESPERA_CONSERTO})


def voltou_a_falhar(nova, comentarios):
    for comentario in comentarios:
        for tipo, numero in recibo.do_conserto([comentario]):
            if tipo == recibo.ENTROU and tentativas.recibos(nova.pr, [comentario])[0].achado.chave == nova.achado.chave:
                return numero
    return None


def chamar_dono(contexto, alvo, numero, contado):
    parada, nova = alvo
    parou = nova._replace(achado=nova.achado._replace(travada=True))
    motivo = f"Falhou de novo depois do conserto #{numero}. {contado}"
    acao = f"Decida o que fazer: o #{numero} entrou na main e não resolveu esta causa."
    texto = decisao.em_texto(motivo, decisao.Decisao("dono", acao, "a resposta registrada aqui."))
    gravar(contexto, parou, texto, contexto.agora)
    mudar(contexto, parada, estado.PESSOA, motivo)


def decidir(contexto, parada, execucao, achado):
    numero = parada.numero
    if parada.head and achado.causa in tentativas.POR_PR:
        if pedido := d.espera_pessoa(ler_julgada(contexto.cliente, numero)):
            achado = d.Diagnostico(d.DECISAO, "espera-pessoa", pedido)
    comentarios = contexto.cliente.todas(f"issues/{numero}/comments")
    historico = tentativas.recibos(numero, comentarios)
    identidade = f"{execucao['id']}:{execucao['run_attempt']}"
    nova = tentativas.com_limite(tentativas.Tentativa(numero, parada.head, achado, identidade), historico)
    age = achado.causa in REPETE and not nova.achado.travada
    motivo = impedimento(contexto, parada, execucao) if age else sem_investigar(contexto, parada, nova, historico)
    investiga = investigacao.pede(nova.achado) and not motivo
    volta = quando_volta(achado, execucao)
    if not recibo.AGE[contexto.ambiente["FABRICA_DESTRAVA"]]:
        recibo.ensaiar(contexto.cliente, numero, identidade, explicar(contexto, nova, motivo, volta))
        return False
    parada = soltar_do_conserto(contexto, parada)
    conserto = voltou_a_falhar(nova, comentarios)
    if conserto and achado.causa != d.DECISAO and not (achado.causa in REPETE and not nova.achado.travada):
        chamar_dono(contexto, (parada, nova), conserto, f"Causa: {achado.causa} (`{achado.chave}`).")
        return True
    anotada = anotar(contexto, nova, motivo, volta)
    if age and not motivo:
        if volta <= contexto.agora:
            retomar(contexto, parada, anotada, execucao)
        else:
            mudar(contexto, parada, fila.ESPERA)
    elif investiga or (achado.causa == d.SEM_COMMIT and not motivo and not nova.achado.travada):
        print(f"#{numero}: {achado.causa}; espera o diagnóstico")
    else:
        destino = estado.PESSOA if achado.causa == d.DECISAO else estado.BLOQUEIO
        mudar(contexto, parada, destino, motivo or achado.causa)
    return True


def sem_vaga_no_dia(contexto):
    teto = porteiro.numero_do_teto(contexto.ambiente.get("FABRICA_TETO"))
    ligada = contexto.ambiente.get("FABRICA_FILA") == porteiro.LIGADA
    return entrada.execucoes_de_hoje(contexto.cliente.repositorio, ligada, teto) >= teto


def ramo_em_dia(contexto, parada, antigo):
    if parada.head == antigo:
        corpo = {"expected_head_sha": antigo}
        contexto.escrita.pedir("PUT", f"pulls/{parada.numero}/update-branch", corpo)
        print(f"#{parada.numero}: pedi a atualização do ramo; o trabalho volta na próxima varredura")
        if parada.marca != fila.ESPERA:
            mudar(contexto, parada, fila.ESPERA)
        return False
    pais = [pai["sha"] for pai in contexto.cliente.pedir("GET", f"commits/{parada.head}")["parents"]]
    if len(pais) == 2 and pais[0] == antigo:
        return True
    soltar(contexto, parada)
    return False


def soltar(contexto, parada):
    contexto.escrita.pedir("DELETE", f"issues/{parada.numero}/labels/{parada.marca}")
    print(f"#{parada.numero}: o ramo mudou; o laço decide pela ponta nova")


def ramo_pronto(contexto, parada, nova):
    if not parada.head:
        return True
    if nova.achado.causa != d.RAMO_ATRASADO:
        if parada.head != nova.head:
            soltar(contexto, parada)
        return parada.head == nova.head
    try:
        return ramo_em_dia(contexto, parada, nova.head)
    except ErroDoGitHub as erro:
        parar(contexto, parada, nova, f"o ramo não pôde ser atualizado ({erro})")
        return False


def retomar(contexto, parada, nova, execucao):
    if motivo := impedimento(contexto, parada, execucao):
        parar(contexto, parada, nova, motivo)
        return
    if parada.head and sem_vaga_no_dia(contexto):
        print(f"#{parada.numero}: teto diário atingido; espera a próxima varredura")
        if parada.marca != fila.ESPERA:
            mudar(contexto, parada, fila.ESPERA)
        return
    if not ramo_pronto(contexto, parada, nova):
        return
    if ler_parada(contexto.cliente, parada.numero, parada.marca) != parada:
        print(f"#{parada.numero}: mudou durante a decisão; nada foi feito")
        return
    mudar(contexto, parada, pedido_de(parada, execucao))


def tratar(contexto, numero, marca):
    cliente = contexto.cliente
    parada = ler_parada(cliente, numero, marca)
    if not parada or (marca == fila.ESPERA and not parada.head):
        return
    comentario, ultima = ultimo(numero, cliente.todas(f"issues/{numero}/comments"))
    if not ultima:
        return
    if marca == fila.ESPERA:
        if not ultima.achado.travada and recibo.volta_pendente(comentario, contexto.agora) is False:
            execucao = rt.cliente_da_fabrica(cliente).pedir("GET", f"actions/runs/{ultima.execucao.partition(':')[0]}")
            retomar(contexto, parada, ultima, execucao)
        return
    do_conserto = estado.ESPERA_CONSERTO in parada.etiquetas
    if do_conserto or retomada(cliente, numero, comentario) or recibo.MARCA_DA_ESPERA.search(comentario["body"]):
        return
    if contexto.agora - datetime.fromisoformat(comentario["created_at"]) > PRAZO_DO_DIAGNOSTICO:
        esperava = ultima.achado.causa == d.SEM_COMMIT or investigacao.pede(ultima.achado)
        motivo = "o diagnóstico automático não respondeu" if esperava else "a retomada não terminou"
        parar(contexto, parada, ultima, motivo)


NAO_LIDA = (ErroDoGitHub, subprocess.CalledProcessError, OSError, HTTPException, ValueError)


def varrer(contexto):
    falhas = 0
    for marca in (fila.ESPERA, estado.ATIVA):
        rota = f"issues?state=open&labels={quote(marca)}&sort=updated&direction=desc&per_page=100"
        for item in contexto.cliente.pedir("GET", rota):
            try:
                etiqueta_repetida.acertar(contexto, item)
                tratar(contexto, item["number"], marca)
            except NAO_LIDA as erro:
                falhas += 1
                print(f"::warning::#{item['number']} não foi tratada: {erro}")
    return falhas


def main(ambiente):
    if ambiente.get("FABRICA_DESTRAVA") != porteiro.LIGADA:
        return print("desligado")
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["MUTACAO_PAT"]})
    if varrer(Contexto(Cliente(ambiente), escrita, ambiente, datetime.now(UTC))):
        raise SystemExit("algumas paradas não foram tratadas; a próxima varredura tenta de novo")
    return None


if __name__ == "__main__":
    main(dict(rt.entrar(os.environ)))
