import datetime as dt
import logging
import re
from http.client import HTTPException
from typing import NamedTuple

from scripts.fabrica import medicao
from scripts.freios.github_api import QUEM_REGISTRA, ErroDoGitHub

PARADAS = {"agent:blocked", "needs-a-human"}
BOT = "github-actions[bot]"
MARCA = "<!-- fabrica:historico-parada -->"
FORMATO = re.compile(r"(Parada|Liberação) · (\S+) · (Fábrica|agente|dono|desconhecido) · (.+)")


LIBERA_O_CONFLITO = "atualizar o ramo em conflito"
TIROU_O_BLOQUEIO = f"{LIBERA_O_CONFLITO}; a PR estava em agent:blocked"


def do_conflito(bloqueada):
    return TIROU_O_BLOQUEIO if bloqueada else LIBERA_O_CONFLITO


class Registro(NamedTuple):
    acao: str
    hora: dt.datetime
    papel: str
    motivo: str

    def texto(self):
        hora = self.hora.strftime(medicao.FORMATO)
        motivo = " ".join(self.motivo.split())
        return f"{MARCA}\n{self.acao} · {hora} · {self.papel} · {motivo}"


def da_fabrica(acao, motivo):
    return Registro(acao, dt.datetime.now(dt.timezone.utc), "Fábrica", motivo).texto()


def confiavel(item):
    return (item.get("user") or {}).get("login") == BOT or item.get("author_association") in QUEM_REGISTRA


def ler(item):
    marca, _, linha = (item.get("body") or "").replace("\r", "").partition("\n")
    if marca != MARCA or not confiavel(item) or not (campos := FORMATO.fullmatch(linha.strip())):
        return None
    acao, hora, papel, motivo = campos.groups()
    try:
        return Registro(acao, medicao.instante(hora), papel, motivo)
    except ValueError:
        return None


def transicoes(eventos):
    ligadas = set()
    for evento in sorted(eventos, key=lambda e: (e["created_at"], e["event"])):
        nome = (evento.get("label") or {}).get("name")
        if nome not in PARADAS:
            continue
        antes = bool(ligadas)
        if evento["event"] == "labeled":
            ligadas.add(nome)
        elif evento["event"] == "unlabeled":
            ligadas.discard(nome)
        if antes != bool(ligadas):
            yield evento, "Liberação" if antes else "Parada"


def papel(evento, eventos):
    if (evento.get("actor") or {}).get("login") == BOT:
        return "Fábrica"
    hora = medicao.instante(evento["created_at"])
    for outro in eventos:
        if outro["event"] == "labeled" and (outro.get("label") or {}).get("name") == "equipe:externa":
            if abs((medicao.instante(outro["created_at"]) - hora).total_seconds()) <= 60:
                return "agente"
    return "desconhecido"


def associar(eventos, comentarios):
    passos = list(transicoes(eventos))
    ligados = {}
    registros = [r for item in comentarios if (r := ler(item))]
    for registro in sorted(registros, key=lambda r: r.papel == "desconhecido"):
        distancias = [
            (abs(medicao.instante(evento["created_at"]) - registro.hora), i)
            for i, (evento, acao) in enumerate(passos)
            if acao == registro.acao and i not in ligados
        ]
        if distancias:
            distancia, indice = min(distancias)
            if distancia <= dt.timedelta(minutes=1):
                ligados[indice] = registro
    for indice, (evento, acao) in enumerate(passos):
        yield evento, acao, ligados.get(indice)


def completar(cliente, env):
    if env.get("ACAO") not in ("labeled", "unlabeled") or env.get("ETIQUETA") not in PARADAS:
        return
    if env["LIGADA"] != "true":
        return
    try:
        completar_recentes(cliente, f"issues/{env['PR']}")
    except (ErroDoGitHub, OSError, HTTPException) as erro:
        logging.warning("Não conferi o histórico da PR #%s: %s", env["PR"], erro)


def completar_recentes(cliente, rota):
    eventos = cliente.todas(f"{rota}/events")
    comentarios = cliente.todas(f"{rota}/comments")
    desde = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    for evento, acao, registro in associar(eventos, comentarios):
        hora = medicao.instante(evento["created_at"])
        if registro or hora < desde:
            continue
        verbo = {"labeled": "aplicada", "unlabeled": "retirada"}[evento["event"]]
        motivo = f"etiqueta {evento['label']['name']} {verbo}; motivo não declarado"
        corpo = Registro(acao, hora, papel(evento, eventos), motivo).texto()
        cliente.pedir("POST", f"{rota}/comments", {"body": corpo})
