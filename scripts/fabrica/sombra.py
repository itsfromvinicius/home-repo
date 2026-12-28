import os
import subprocess
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from urllib.parse import quote

from scripts.fabrica import encaminhar, fila, laco, passo, porteiro
from scripts.fabrica.encaminhar import Caso, Execucao, Motivo, Saida
from scripts.freios.github_api import Cliente, ErroDoGitHub

JANELA = timedelta(minutes=30)
TRAVAS = frozenset({"agent:blocked", "needs-a-human"})
ETAPAS = ("agent:queued", fila.IMPLEMENTAR, fila.ATIVA, "agent:review", "agent:explore")
SEM_MERGEABLE = "o GitHub ainda não conseguiu verificar conflitos"
FALHAS = (ErroDoGitHub, subprocess.CalledProcessError, KeyError, ValueError)


class SoLeitura(Cliente):
    def pedir(self, metodo, caminho, corpo=None):
        if metodo != "GET" or corpo is not None:
            raise RuntimeError(f"a observação só lê: recusei {metodo}")
        return super().pedir(metodo, caminho)

    def prs_abertas(self):
        itens, pagina = [], 1
        while True:
            lote = self.pedir("GET", f"pulls?state=open&per_page=100&page={pagina}")
            itens.extend(lote)
            if len(lote) < 100:
                return itens
            pagina += 1


class Linha(NamedTuple):
    alvo: str
    head: str
    etapa: str
    caminho: str
    saida: Saida = None
    chave: str = ""


def espera(motivo):
    return encaminhar.esperar(motivo, "o próximo evento")


def recente(item, agora):
    return agora - datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00")) < JANELA


def etapa(etiquetas):
    return ",".join(nome for nome in (*ETAPAS, *sorted(TRAVAS)) if nome in etiquetas) or "sem etapa"


def linha(item, agora, base, resultado):
    chave = ""
    if isinstance(resultado, Caso):
        saida = encaminhar.classificar(resultado)
        chave = "" if saida.tipo == encaminhar.NADA else encaminhar.chave(resultado, saida)
    else:
        saida = resultado
    if saida.tipo in (encaminhar.RECUPERAR, encaminhar.CHIEF) and recente(item, agora):
        saida, chave = espera("houve evento há menos de 30 min"), ""
    return base._replace(saida=saida, chave=chave)


def revisor(execucoes, head):
    rodou = any(
        uma["path"].endswith("/agent-review.yml") and uma["head_sha"] == head and uma["conclusion"] != "skipped"
        for uma in execucoes
    )
    return Execucao.ENCERRADA if rodou else Execucao.NENHUMA


def caso_da_pr(numero, head, estado, execucoes):
    if not estado.checks:
        return espera("o head mudou durante a leitura")
    if estado.etiquetas & TRAVAS:
        return espera("há trava explícita")
    if any(uma["status"] != "completed" for uma in execucoes):
        return espera("há execução ativa")
    if estado.preso == passo.CONFLITO:
        return espera("o conflito é do atualizador de branch")
    if estado.preso == SEM_MERGEABLE:
        return espera("o GitHub ainda calcula os conflitos")
    proximo = laco.decidir(estado)
    caso = Caso(
        f"#{numero}",
        Motivo.AMBIGUO,
        versao=head,
        evidencia=(f"laco:{proximo.acao}",),
        execucao=revisor(execucoes, head),
        parecer=estado.veredito,
        autorizado=True,
        reservado=bool(estado.preso),
        voltas=max(estado.revisoes - 1, estado.consertos),
    )
    if caso.reservado or "agent:review" in estado.etiquetas:
        return caso._replace(motivo=Motivo.REVISAO)
    if estado.etiquetas & laco.OCUPADA:
        return caso
    return caso_do_passo(caso, estado, proximo)


def caso_do_passo(caso, estado, proximo):
    if proximo.acao in (laco.REVISAR, laco.JUNTAR):
        return caso._replace(motivo=Motivo.REVISAO)
    if proximo.acao == laco.REEXECUTAR:
        return caso._replace(motivo=Motivo.REGISTRO_VELHO)
    if proximo.acao == laco.CORRIGIR:
        vermelho = any(estado.checks[nome] == laco.VERMELHO for nome in laco.DO_CODIGO)
        motivo = Motivo.CHECK_VERMELHO if vermelho else Motivo.REVISAO
        return caso._replace(motivo=motivo, execucao=Execucao.ENCERRADA)
    if proximo.acao == laco.PESSOA and estado.falta_no_registro:
        return caso._replace(motivo=Motivo.CARTAO_INCOMPLETO)
    return caso


def da_pr(cliente, pr, agora):
    head, estado = passo.ler_estado(cliente, pr["number"])
    ramo = quote(pr["head"]["ref"])
    execucoes = cliente.pedir("GET", f"actions/runs?branch={ramo}&per_page=100")["workflow_runs"]
    resultado = caso_da_pr(pr["number"], head, estado, execucoes)
    base = Linha(f"PR #{pr['number']}", head[:12], etapa(fila.etiquetas(pr)), laco.decidir(estado).acao)
    return linha(pr, agora, base, resultado)


def implementando(cliente, issue):
    titulos = {
        "agent-implement.yml": f"Implementar issue #{issue['number']}",
        "agent-explore.yml": issue["title"],
    }
    for fluxo, titulo in titulos.items():
        caminho = f"actions/workflows/{fluxo}/runs?per_page=100"
        execucoes = cliente.pedir("GET", caminho)["workflow_runs"]
        if any(uma["status"] != "completed" and uma["display_title"] == titulo for uma in execucoes):
            return True
    return False


def da_issue(cliente, issue, agora):
    numero, marcas = issue["number"], fila.etiquetas(issue)
    bloqueios = cliente.todas(f"issues/{numero}/dependencies/blocked_by")
    caso = Caso(
        f"#{numero}",
        Motivo.DEPENDENCIA,
        versao=issue["updated_at"],
        evidencia=(etapa(marcas),),
        dependencias=tuple(encaminhar.Dependencia(f"#{um['number']}", um["state"] == "open") for um in bloqueios),
    )
    caminho = "fila" if "agent:queued" in marcas else "implementação"
    if marcas & TRAVAS:
        resultado = espera("há trava explícita")
    elif encaminhar.abertas(caso) or caminho == "fila":
        resultado = caso
    elif implementando(cliente, issue):
        resultado = espera("há execução ativa")
    else:
        resultado = caso._replace(motivo=Motivo.AMBIGUO)
    return linha(issue, agora, Linha(f"issue #{numero}", "-", etapa(marcas), caminho), resultado)


def alvos(cliente):
    repo = cliente.repositorio
    abertas = cliente.prs_abertas()
    prs = [pr for pr in abertas if porteiro.no_laco(pr, repo)]
    com_pr = {int(ramo[1]) for pr in abertas if (ramo := porteiro.RAMO.fullmatch(pr["head"]["ref"]))}
    issues = {}
    for marca in ETAPAS:
        issues |= fila.issues_com(cliente, marca)
    autorizada = fila.pode_pedir(cliente)
    for pr in sorted(prs, key=lambda um: um["number"]):
        yield f"PR #{pr['number']}", pr, lambda um: passo.autorizada(cliente, um), da_pr
    for numero, issue in sorted(issues.items()):
        if numero not in com_pr:
            yield f"issue #{numero}", issue, lambda um: autorizada(um["user"]), da_issue


def observar(cliente, agora):
    linhas = []
    for alvo, item, pode, ler in alvos(cliente):
        try:
            if pode(item):
                linhas.append(ler(cliente, item, agora))
        except FALHAS:
            linhas.append(Linha(alvo, "-", "-", "-", Saida(encaminhar.NADA, "a leitura falhou")))
    return linhas


def relatorio(linhas):
    texto = [
        "## Recuperação em observação",
        "",
        "Nada foi alterado, chamado ou avisado.",
        "",
        "| Alvo | Head | Etapa | Caminho de hoje | Sombra | Motivo | Chave |",
        "|---|---|---|---|---|---|---|",
    ]
    for um in linhas:
        sombra = f"{um.saida.tipo} {um.saida.acao or ''}".strip()
        celulas = (um.alvo, um.head, um.etapa, um.caminho, sombra, um.saida.motivo, um.chave or "-")
        texto.append("| " + " | ".join(celulas) + " |")
    if not linhas:
        texto.append("| nenhum | - | - | - | - | - | - |")
    return "\n".join(texto) + "\n"


def main(ambiente):
    texto = relatorio(observar(SoLeitura(ambiente), datetime.now(timezone.utc)))
    print(texto)
    if ambiente.get("GITHUB_STEP_SUMMARY"):
        with open(ambiente["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as resumo:
            resumo.write(texto)


if __name__ == "__main__":
    main(dict(os.environ))
