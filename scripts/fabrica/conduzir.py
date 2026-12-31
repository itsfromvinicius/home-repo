import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import (
    cartografia,
    documentos_rodada,
    entrada,
    estado,
    etapa,
    fila,
    passo_do_mapa,
    porteiro,
    rodada,
)
from scripts.fabrica.entrega import Recusa
from scripts.freios.github_api import Cliente

ENTRADA = Path("/tmp/entrada.json")
SAIDA = Path("/tmp/saida.json")


def avancar(atual, evento):
    if not atual:
        return "comment" not in evento
    if atual.fase == "claro" or not atual.resposta:
        return False
    return "comment" not in evento or evento["comment"]["id"] == atual.resposta_id


class Sessao(NamedTuple):
    issue: dict
    mapa: dict
    tipo: str
    atual: rodada.Rodada | None
    robo: int


def concluir(git, sessao):
    issue, mapa, _, atual, robo = sessao
    if not atual.confirmada:
        raise Recusa("sem confirmação")
    n = issue["number"]
    documentos_rodada.abrir_pr(git, n)
    if atual.tipo == "wayfinder":
        criado = cartografia.criar(git, n, robo, atual.plano)
        avisar(git, n, robo, f"Mapa criado: [{criado['title']}]({criado['html_url']}). Nenhum ticket iniciado.")
        return
    lista = atual.texto.split("### Lista final", 1)[1].partition("Confirma a lista?")[0]
    resumo = " ".join(lista.split())[:240].removeprefix("- ")
    link = f"https://github.com/{git.repositorio}/issues/{n}#issuecomment-{atual.id}"
    if not mapa:
        avisar(
            git, n, robo, f"Entrevista confirmada: [lista final]({link}). Para implementar, ponha `agent:implement`."
        )
        for marca in sorted(fila.etiquetas(issue) & {"agent:grilling", estado.PESSOA}):
            git.pedir("DELETE", f"issues/{n}/labels/{marca}")
        return
    if motivo := passo_do_mapa.fechar(git, mapa, issue, (link, resumo, None)):
        raise Recusa(motivo)


def avisar(git, n, robo, texto):
    rota = f"issues/{n}/comments"
    if not any(c["body"] == texto and c["user"]["id"] == robo for c in git.todas(rota)):
        etapa.privacidade([texto])
        git.pedir("POST", rota, {"body": texto})


def pai(git, issue, tipo):
    tipos = {x for x in fila.etiquetas(issue) if x.startswith("wayfinder:")}
    if not tipos and not issue.get("parent_issue_url"):
        return {}
    prefixo = f"https://api.github.com/repos/{git.repositorio}/"
    url = issue.get("parent_issue_url") or ""
    if tipo == "grilling" and tipos == {"wayfinder:grilling"} and re.fullmatch(re.escape(prefixo) + r"issues/\d+", url):
        mapa = git.pedir("GET", url.removeprefix(prefixo))
        if mapa["state"] == "open" and "wayfinder:map" in fila.etiquetas(mapa):
            return mapa
    return None


def contexto(sessao, comentarios, docs):
    issue, mapa, tipo, atual, _ = sessao
    return dict(
        tipo=tipo,
        titulo=issue["title"],
        ticket=issue["body"],
        mapa=mapa.get("body"),
        comentarios=[
            x["body"]
            for x in comentarios
            if not rodada.RESPOSTA.fullmatch(x["body"] or "") or x["id"] == getattr(atual, "resposta_id", None)
        ],
        resposta=atual.resposta if atual else None,
        glossario=docs["glossario"],
        base=docs["base"],
        fases=sorted(rodada.fases(tipo, atual)),
    )


def aplicar(git, sessao, docs, dados):
    issue, _, tipo, atual, _ = sessao
    n = issue["number"]
    numero = atual.numero + 1 if atual else 1
    texto = rodada.montar(tipo, numero, dados, atual)
    marca = f"Documentar entrevista {n}, rodada {numero}"
    arquivos = {}
    if atual and docs["mensagem"] != marca:
        arquivos = documentos_rodada.mudancas(docs, dados)
    etapa.privacidade([texto, *arquivos.values()])
    documentos_rodada.salvar(git, docs, arquivos, marca)
    git.pedir("POST", f"issues/{n}/comments", {"body": texto})


def executar(git, sessao, comentarios, modo):
    n = sessao.issue["number"]
    docs = documentos_rodada.contexto(git, n, os.environ["GITHUB_SHA"])
    pedido = json.dumps(contexto(sessao, comentarios, docs), ensure_ascii=False)
    if modo == "apply":
        if ENTRADA.read_text(encoding="utf-8") != pedido:
            raise Recusa("entrevista mudou")
        aplicar(git, sessao, docs, json.loads(SAIDA.read_text(encoding="utf-8")))
        return
    teto = porteiro.numero_do_teto(os.environ.get("FABRICA_TETO"))
    if not teto or entrada.execucoes_de_hoje(git.repositorio, teto=teto + 1) > teto:
        raise Recusa("teto diário")
    ENTRADA.write_text(pedido, encoding="utf-8")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write("gerar=sim\n")


def admitir(git, evento, pode):
    n = evento["issue"]["number"]
    issue = git.pedir("GET", f"issues/{n}")
    if not pode(evento["sender"]) or not pode(issue["user"]) or issue["state"] != "open" or "pull_request" in issue:
        return
    marcas = fila.etiquetas(issue) & {"agent:grilling", "agent:wayfinder"}
    if len(marcas) != 1:
        return
    (marca,) = marcas
    if evento.get("label", {}).get("name", marca) != marca or not entrada.livre(git.repositorio, n):
        return
    return issue, marca.removeprefix("agent:")


def main(modo):
    evento = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    git = Cliente(os.environ)
    pode = fila.pode_pedir(git)
    if not (pedido := admitir(git, evento, pode)):
        return
    issue, tipo = pedido
    n = issue["number"]
    robo = entrada.gh("user")["id"]
    mapa = pai(git, issue, tipo)
    if mapa is None:
        if modo == "preparar":
            return acao_sem_modelo()
        avisar(
            git,
            n,
            robo,
            "Use agent:grilling numa ideia sem tipo ou num filho wayfinder:grilling de mapa aberto; agent:wayfinder só em ideia sem tipo.",
        )
        return
    comentarios = ler_comentarios(git, issue, pode)
    atual = rodada.ler(comentarios, robo, pode)
    if atual and atual.tipo != tipo:
        raise Recusa("entrevista de outro tipo")
    sessao = Sessao(issue, mapa, tipo, atual, robo)
    pode_avancar = avancar(atual, evento)
    if pode_avancar and not (atual and atual.confirmada):
        return executar(git, sessao, comentarios, modo)
    if modo == "preparar":
        return acao_sem_modelo()
    if pode_avancar:
        concluir(git, sessao)
    else:
        duplicada(git, sessao, evento)


def ler_comentarios(git, issue, pode):
    todos = git.todas(f"issues/{issue['number']}/comments")
    if len(todos) != issue["comments"]:
        raise Recusa("comentários incompletos")
    return [c for c in todos if pode(c["user"])]


def acao_sem_modelo():
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        saida.write("gerar=nao\n")


def duplicada(git, sessao, evento):
    n, robo, atual = sessao.issue["number"], sessao.robo, sessao.atual
    resposta = rodada.RESPOSTA.fullmatch(evento.get("comment", {}).get("body", ""))
    if atual and resposta and (int(resposta[1]) < atual.numero or atual.resposta):
        avisar(git, n, robo, f"Esta rodada ({resposta[1]}) já foi respondida. Vale a primeira resposta.")


if __name__ == "__main__":
    main(sys.argv[1])
