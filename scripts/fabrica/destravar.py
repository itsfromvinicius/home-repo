import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from typing import NamedTuple
from urllib.parse import quote

from scripts.fabrica import diagnostico as d
from scripts.fabrica import decisao, entrada, estado, fila, historico_paradas, porteiro, recibo, tentativas, travas
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr

RECENTE = timedelta(hours=24)
MAIS_LONGA = timedelta(hours=6)
SEM_HORA = timedelta(hours=5)
LIMITE_DO_GITHUB = timedelta(hours=1)
DE_PR = {"agent-review.yml": "agent:review", "agent-implement-pr.yml": "agent:implement"}
REPETE = {d.PASSAGEIRA, d.TEMPO, d.MORTO, d.NAO_GRAVADO, d.RAMO_ATRASADO}
RUINS = ("failure", "cancelled")
NAO_TOCAR = {"do-not-merge", "agent:chief"}
HORA = re.compile(r"resets (?:([A-Z][a-z]{2}) (\d{1,2}),? (?:at )?)?(\d{1,2})(?::(\d{2}))?(am|pm) \(UTC\)")
VOLTA = re.compile(r"(?m)^<!-- fabrica:volta (\S+) -->$")


class Contexto(NamedTuple):
    cliente: object
    escrita: object
    ambiente: dict
    agora: datetime


class Parada(NamedTuple):
    numero: int
    etiquetas: frozenset
    evento: int
    quando: datetime
    head: str
    ramo: str


def ler_parada(cliente, numero):
    item = cliente.pedir("GET", f"issues/{numero}")
    marcas = fila.etiquetas(item)
    da_pr = "pull_request" in item
    outras = marcas & {*estado.ESTADOS, *NAO_TOCAR} - {estado.BLOQUEIO}
    if item["state"] != "open" or estado.BLOQUEIO not in marcas or outras - (set() if da_pr else {fila.ESPERA}):
        return None
    eventos = cliente.todas(f"issues/{numero}/events")
    marcados = [e for e in eventos if e["event"] == "labeled" and e["label"]["name"] == estado.BLOQUEIO]
    if not marcados:
        return None
    head = ramo = ""
    if da_pr:
        pr = cliente.pedir("GET", f"pulls/{numero}")
        evento = {"pull_request": pr, "repository": pr["base"]["repo"]}
        if pr["draft"] or porteiro.da_pr(evento, cliente.repositorio):
            return None
        head, ramo = pr["head"]["sha"], pr["head"]["ref"]
    quando = datetime.fromisoformat(marcados[-1]["created_at"])
    return Parada(numero, marcas, marcados[-1]["id"], quando, head, ramo)


def bloqueou(cliente, execucao, parada):
    jobs = cliente.pedir("GET", f"actions/runs/{execucao}/jobs?per_page=100")["jobs"]
    fim = next((j for j in jobs if j["name"] == "finish"), None)
    if not fim or not fim["started_at"] or not fim["completed_at"]:
        return False
    return datetime.fromisoformat(fim["started_at"]) <= parada.quando <= datetime.fromisoformat(fim["completed_at"])


def candidatas(cliente, parada):
    if parada.head:
        for fluxo in DE_PR:
            lote = cliente.pedir("GET", entrada.historico(fluxo, parada.ramo))["workflow_runs"]
            yield from (uma for uma in lote if uma["head_sha"] == parada.head)
        return
    desde = quote(f">={(parada.quando - MAIS_LONGA).isoformat()}", safe="")
    rota = f"repos/{cliente.repositorio}/actions/workflows/agent-implement.yml/runs?event=issues&created={desde}"
    for pagina in entrada.gh(f"{rota}&per_page=100", "--paginate", "--slurp"):
        titulo = f"Implementar issue #{parada.numero}"
        yield from (uma for uma in pagina["workflow_runs"] if uma["display_title"] == titulo)


def causadora(cliente, parada):
    ruins = (uma for uma in candidatas(cliente, parada) if uma["conclusion"] in RUINS)
    return next((uma for uma in ruins if bloqueou(cliente, uma["id"], parada)), None)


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
    pr, dados = cliente.pedir("GET", f"pulls/{parada.numero}"), ler_pr(cliente, parada.numero)
    if pedido := d.espera_pessoa(dados, cliente, pr):
        return f"espera uma pessoa: {pedido}"
    pedido = pedido_de(parada, execucao)
    if "agent-implement-pr" in execucao["path"] and (aviso := travas.sem_robo(cliente, pr, dados)):
        return aviso.motivo
    return entrada.teto_da_pr(cliente, pr, pedido, str(execucao["id"]))


def impedimento(contexto, parada, execucao):
    return da_pr(contexto, parada, execucao) if parada.head else da_issue(contexto, parada)


def pedido_de(parada, execucao):
    return DE_PR[execucao["path"].split("/")[-1]] if parada.head else fila.ESPERA


def explicar(contexto, nova, motivo, volta):
    achado = nova.achado
    url = f"https://github.com/{contexto.cliente.repositorio}/actions/runs/{nova.execucao.partition(':')[0]}"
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


def classificar(contexto, parada, historico):
    execucao = causadora(contexto.cliente, parada)
    if not execucao:
        print(f"#{parada.numero}: nenhuma execução da Fábrica pôs este bloqueio; não mexo")
        return
    achado = d.diagnosticar(d.ler(execucao["id"], execucao["run_attempt"]))
    identidade = f"{execucao['id']}:{execucao['run_attempt']}"
    nova = tentativas.com_limite(tentativas.Tentativa(parada.numero, parada.head, achado, identidade), historico)
    age = achado.causa in REPETE and not nova.achado.travada
    motivo = impedimento(contexto, parada, execucao) if age else None
    volta = quando_volta(achado, execucao)
    if not recibo.AGE[contexto.ambiente["FABRICA_DESTRAVA"]]:
        recibo.ensaiar(contexto.cliente, parada.numero, identidade, explicar(contexto, nova, motivo, volta))
        return
    nova = anotar(contexto, nova, motivo, volta)
    if not nova.achado.travada and volta <= contexto.agora:
        retomar(contexto, parada, nova, execucao)


def sem_vaga_no_dia(contexto):
    teto = porteiro.numero_do_teto(contexto.ambiente.get("FABRICA_TETO"))
    ligada = contexto.ambiente.get("FABRICA_FILA") == porteiro.LIGADA
    return entrada.execucoes_de_hoje(contexto.cliente.repositorio, ligada, teto) >= teto


def ramo_em_dia(contexto, parada, antigo):
    if parada.head == antigo:
        corpo = {"expected_head_sha": antigo}
        contexto.escrita.pedir("PUT", f"pulls/{parada.numero}/update-branch", corpo)
        print(f"#{parada.numero}: pedi a atualização do ramo; o trabalho volta na próxima varredura")
        return False
    pais = [pai["sha"] for pai in contexto.cliente.pedir("GET", f"commits/{parada.head}")["parents"]]
    return len(pais) == 2 and pais[0] == antigo


def ramo_pronto(contexto, parada, nova):
    if not parada.head:
        return True
    if nova.achado.causa != d.RAMO_ATRASADO:
        return parada.head == nova.head
    try:
        return ramo_em_dia(contexto, parada, nova.head)
    except ErroDoGitHub as erro:
        anotar(contexto, nova, f"o ramo não pôde ser atualizado ({erro})", contexto.agora)
        return False


def retomar(contexto, parada, nova, execucao):
    if motivo := impedimento(contexto, parada, execucao):
        anotar(contexto, nova, motivo, contexto.agora)
        return
    if parada.head and sem_vaga_no_dia(contexto):
        print(f"#{parada.numero}: teto diário atingido; espera a próxima varredura")
        return
    if not ramo_pronto(contexto, parada, nova):
        return
    if ler_parada(contexto.cliente, parada.numero) != parada:
        print(f"#{parada.numero}: mudou durante a decisão; nada foi feito")
        return
    trocar(contexto, parada, pedido_de(parada, execucao))


def trocar(contexto, parada, pedido):
    rota = f"issues/{parada.numero}/labels"
    if parada.head:
        contexto.escrita.pedir("DELETE", f"{rota}/{estado.BLOQUEIO}")
        contexto.escrita.pedir("POST", rota, {"labels": [pedido]})
        corpo = historico_paradas.da_fabrica("Liberação", "retomada automática")
        contexto.cliente.pedir("POST", f"issues/{parada.numero}/comments", {"body": corpo})
    else:
        fila.criar_etiqueta(contexto.escrita)
        estado.trocar(parada.etiquetas, pedido, estado.por_api(contexto.escrita.pedir, parada.numero), conflito=True)
    print(f"#{parada.numero}: {pedido}")


def espera_acabou(contexto, corpo):
    volta = VOLTA.search(corpo)
    return bool(volta) and datetime.fromisoformat(volta[1]) <= contexto.agora


def tratar(contexto, numero):
    cliente = contexto.cliente
    parada = ler_parada(cliente, numero)
    if not parada:
        return
    comentarios = cliente.todas(f"issues/{numero}/comments")
    historico = tentativas.recibos(numero, comentarios)
    ultima = historico[-1] if historico else None
    execucao = ultima and ultima.execucao.partition(":")[0]
    if not ultima or not bloqueou(cliente, execucao, parada):
        if contexto.agora - parada.quando <= RECENTE:
            classificar(contexto, parada, historico)
        return
    corpo = [corpo for _, corpo in recibo.lidos(comentarios)][-1]
    ligada = recibo.AGE[contexto.ambiente["FABRICA_DESTRAVA"]]
    if ligada and not ultima.achado.travada and espera_acabou(contexto, corpo):
        retomar(contexto, parada, ultima, cliente.pedir("GET", f"actions/runs/{execucao}"))


NAO_LIDA = (ErroDoGitHub, subprocess.CalledProcessError, OSError, HTTPException, ValueError)


def varrer(contexto):
    rota = f"issues?state=open&labels={quote(estado.BLOQUEIO)}&sort=updated&direction=desc&per_page=100"
    falhas = 0
    for item in contexto.cliente.pedir("GET", rota):
        try:
            tratar(contexto, item["number"])
        except NAO_LIDA as erro:
            falhas += 1
            print(f"::warning::#{item['number']} não foi tratada: {erro}")
    return falhas


def main(ambiente):
    if ambiente.get("FABRICA_DESTRAVA") not in recibo.AGE:
        return print("desligado")
    escrita = Cliente({**ambiente, "GITHUB_TOKEN": ambiente["MUTACAO_PAT"]})
    if varrer(Contexto(Cliente(ambiente), escrita, ambiente, datetime.now(UTC))):
        raise SystemExit("algumas paradas não foram tratadas; a próxima varredura tenta de novo")
    return None


if __name__ == "__main__":
    main(dict(os.environ))
