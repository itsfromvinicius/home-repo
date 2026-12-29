import os
import subprocess
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import quote

from scripts.fabrica import laco, passo, porteiro, recuperacao
from scripts.freios import registro_da_pr as registro
from scripts.freios.github_api import Cliente, ErroDoGitHub, corpos_em_ordem


class Parada(Exception):
    pass


def instante(data):
    return int(datetime.fromisoformat(data.replace("Z", "+00:00")).timestamp())


def primeiro_clean(cliente, numero, head):
    dados = cliente.todas(f"issues/{numero}/comments") + cliente.todas(f"pulls/{numero}/reviews")
    for parecer in corpos_em_ordem(dados):
        if passo.veredito_do_head([parecer], head) == laco.LIMPO:
            return instante(parecer.quando)
    raise Parada("sem CLEAN do head")


def registro_vermelho(cliente, numero, head):
    caminho = f"actions/workflows/registro-da-pr.yml/runs?head_sha={head}&per_page=1"
    runs = cliente.pedir("GET", caminho)["workflow_runs"]
    if not runs:
        raise Parada(recuperacao.Causa.SEM_EVENTO.value)
    run = runs[0]
    if run["status"] != "completed" or run["conclusion"] != "failure":
        raise Parada("Registro em curso ou sem falha")
    if run["head_sha"] != head or [p["number"] for p in run["pull_requests"]] != [numero]:
        raise Parada("Registro de outra PR ou versão")
    if run["path"] != ".github/workflows/registro-da-pr.yml" or run["event"] != "pull_request":
        raise Parada("origem do Registro divergente")
    return run


def anotacao(cliente, run, estado):
    caminho = f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs"
    lote = cliente.pedir("GET", caminho)
    if lote["total_count"] != 1:
        raise Parada("tentativa ambígua")
    job = lote["jobs"][0]
    if job["name"] != laco.REGISTRO or job["conclusion"] != "failure" or job["head_sha"] != run["head_sha"]:
        raise Parada("job divergente")
    if not any(c["id"] == job["id"] and c["app"]["slug"] == "github-actions" for c in estado.registros_velhos):
        raise Parada("check divergente")
    avisos = cliente.pedir("GET", f"check-runs/{job['id']}/annotations")
    for aviso in avisos:
        if aviso["title"] == registro.EsperaRevisao.titulo and aviso["annotation_level"] == "failure":
            prefixo = f"{registro.EsperaRevisao.motivo} Corpo: "
            if aviso["message"].startswith(prefixo):
                return aviso["message"][len(prefixo) :], instante(job["completed_at"])
    raise Parada("não há evidência de espera exclusiva por revisão")


def execucoes_ativas(cliente, ramo):
    caminho = f"actions/runs?branch={quote(ramo, safe='')}&per_page=100"
    lote = cliente.pedir("GET", caminho)
    return tuple(r for r in lote["workflow_runs"] if r["status"] != "completed")


def elegivel(cliente, numero):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["state"] != "open" or not passo.autorizada(cliente, pr):
        raise Parada("fora do laço autorizado")
    if laco.OCUPADA.intersection(item["name"] for item in pr["labels"]):
        raise Parada("ocupada")
    return pr


def ler(cliente, numero):
    pr = elegivel(cliente, numero)
    head = pr["head"]["sha"]
    run = registro_vermelho(cliente, numero, head)
    atual, estado = passo.ler_estado(cliente, numero)
    if head != atual or estado.corpo != pr["body"]:
        raise Parada("versão mudou")
    if estado.preso or estado.risco_ou_porta or estado.falta_no_registro is not None:
        raise Parada("somente leitura: porta, cartão, prova ou revisão")
    if any(estado.checks.get(nome) == laco.VERMELHO for nome in laco.DO_CODIGO):
        raise Parada(recuperacao.Causa.CODIGO.value)
    registro.exigir_refs(cliente, estado.corpo)
    corpo, fim = anotacao(cliente, run, estado)
    return recuperacao.Leitura(
        (cliente.repositorio, numero),
        estado,
        execucoes_ativas(cliente, pr["head"]["ref"]),
        head,
        registro.versao_do_corpo(estado.corpo),
        run["head_sha"],
        corpo,
        run["id"],
        run["run_attempt"],
        fim,
        head,
        primeiro_clean(cliente, numero, head),
        recuperacao.Causa.AGUARDAVA_PARECER,
        True,
        not estado.risco_ou_porta,
        estado.checks.get("Freios") == laco.VERDE,
    )


class NoGrupoDoRegistro:
    def __init__(self, cliente):
        self.cliente = cliente
        self.ultima = None

    def ler(self, alvo):
        self.ultima = ler(self.cliente, alvo[1])
        return self.ultima

    @contextmanager
    def reservar(self, alvo):
        self.recibo = f"<!-- recuperar-registro:{self.ultima.run}:{self.ultima.tentativa} -->"
        comentarios = self.cliente.todas(f"issues/{alvo[1]}/comments")
        yield not any(self.recibo in (c["body"] or "") for c in comentarios)

    def marcar(self, alvo, run, tentativa):
        corpo = f"{self.recibo}\nReserva da tentativa {tentativa} do Registro {run} antes da reexecução."
        codigo, _ = passo.gh("pr", "comment", str(alvo[1]), "--body", corpo)
        if codigo:
            raise Parada("reserva não confirmada, sem reexecução")
        return ler(self.cliente, alvo[1]) == self.ultima

    def reexecutar(self, run):
        try:
            self.cliente.pedir("POST", f"actions/runs/{run}/rerun")
        except (ErroDoGitHub, ValueError):
            return False
        return True


def numeros(cliente, ambiente):
    if ambiente["GITHUB_EVENT_NAME"] == "issue_comment":
        return [int(ambiente["NUMERO"])]
    return [pr["number"] for pr in cliente.todas("pulls") if porteiro.no_laco(pr, cliente.repositorio)]


def main(ambiente):
    if ambiente.get("RECUPERAR_REGISTRO") != porteiro.LIGADA:
        return
    if ambiente.get("GITHUB_EVENT_NAME") not in ("issue_comment", "schedule"):
        return
    cliente = Cliente(ambiente)
    for numero in numeros(cliente, ambiente):
        try:
            resultado = recuperacao.retomar((cliente.repositorio, numero), NoGrupoDoRegistro(cliente))
        except Parada as erro:
            resultado = str(erro)
        except (ErroDoGitHub, OSError, subprocess.CalledProcessError):
            resultado = recuperacao.Causa.TRANSITORIA.value
        print(f"PR {numero}: {resultado}")
        if resultado == recuperacao.Causa.INCERTA.value:
            break


if __name__ == "__main__":
    main(os.environ)
