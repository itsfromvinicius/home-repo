import json
import os
import time
from pathlib import Path

from scripts.fabrica import disparo, laco, passo, porteiro
from scripts.fabrica.reserva_passo import LIGADA, MODO, reservar
from scripts.freios import sim_no_pedido
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr

REVISAO = "FABRICA_VPS_REVISAO"


class Leitura(Cliente):
    def pedir(self, metodo, caminho, corpo=None):
        if metodo != "GET":
            raise ErroDoGitHub("escrita fora da mescla")
        return super().pedir(metodo, caminho, corpo)


def candidata(cliente, pr):
    return (
        porteiro.no_laco(pr, cliente.repositorio)
        and pr["base"]["ref"] == "main"
        and not pr["labels"]
        and not pr.get("auto_merge")
    )


def avaliar(cliente, numero, head):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if not candidata(cliente, pr) or pr["head"]["sha"] != head or not passo.autorizada(cliente, pr):
        return None
    dados = ler_pr(cliente, numero, somente_api=True)
    dados["sim_do_pedido"] = sim_no_pedido.julgar(cliente, numero, dados, pr)
    if dados["head"] != head or dados["etiquetas"] or laco.pergunta(dados):
        return None
    dados["adia_prova"] = sim_no_pedido.adia_prova(cliente, numero, dados)
    pedido, segunda = passo.proposta(cliente, pr, dados, "agenda")
    if pedido == "agent:review":
        return passo.Decisao(pedido, dados, "agenda", segunda)
    if pedido != "mesclar":
        return None
    atual = cliente.pedir("GET", f"pulls/{numero}")
    if candidata(cliente, atual) and passo.confirma_mescla(cliente, atual, dados):
        return passo.Decisao(pedido, dados, "agenda", segunda)
    return None


def prontas(cliente, abertas, vistos, agora):
    for pr in abertas:
        numero = pr["number"]
        head = pr["head"]["sha"]
        if marca := disparo.pedido(pr, cliente.repositorio):
            print(f"#{numero} {head} pedido pendente {marca}")
        if not candidata(cliente, pr):
            vistos.pop(str(numero), None)
            continue
        if not passo.verdes(cliente, head):
            vistos.pop(str(numero), None)
            continue
        chave = [head, pr["updated_at"], pr["base"]["sha"]]
        ultimo, quando = vistos.get(str(numero), (None, 0))
        if chave != ultimo or agora - quando >= 300:
            yield numero, head, chave


def configuracao(cliente):
    nomes = (MODO, "FABRICA_AGENTES", "FABRICA_REVISAO", "FABRICA_DESTRAVA", REVISAO)
    valores = {}
    for nome in nomes:
        try:
            valores[nome] = cliente.pedir("GET", f"actions/variables/{nome}")["value"]
        except ErroDoGitHub as erro:
            if "respondeu 404 " not in str(erro):
                raise
            valores[nome] = ""
    return valores


def ligada(config):
    return all(config[nome] == LIGADA for nome in (MODO, "FABRICA_AGENTES", "FABRICA_REVISAO"))


def revisar(cliente, pr, decisao):
    dados = decisao.dados
    if any(getattr(r, "revisao_do_dono", None) not in (None, dados["head"]) for r in dados["registros"]):
        return
    escolha = passo.escolher(cliente, pr, decisao, passo.reposta)
    if escolha.tipo == "publicar" and escolha.valor == "agent:review":
        passo.publicar(cliente, pr, escolha.valor, dados)


def agir(cliente, escrita, numero, head):
    with reservar(escrita, numero, head) as livre:
        if not livre:
            return False
        config = configuracao(cliente)
        if not ligada(config):
            return False
        decisao = avaliar(cliente, numero, head)
        if not decisao:
            return True
        if decisao.pedido == "mesclar":
            resposta = escrita.pedir("PUT", f"pulls/{numero}/merge", {"sha": head, "merge_method": "merge"})
            if not resposta["merged"]:
                raise ErroDoGitHub("GitHub não confirmou a mescla")
            print(f"mesclada #{numero} {head} {resposta['sha']}")
        elif config[REVISAO] == LIGADA:
            pr = cliente.pedir("GET", f"pulls/{numero}")
            if candidata(cliente, pr) and pr["head"]["sha"] == head:
                revisar(cliente, pr, decisao)
        return True


def observar(cliente, numero, head):
    decisao = avaliar(cliente, numero, head)
    if decisao and decisao.pedido == "mesclar":
        print(f"pronta #{numero} {head}")
    return True


def rodada(cliente, vistos, escrita=None, guardar=lambda vistos: None):
    agora = time.time()
    config = configuracao(cliente)
    if config[MODO] not in ("observar", LIGADA):
        return
    if config["FABRICA_AGENTES"] != LIGADA or config["FABRICA_REVISAO"] != LIGADA:
        return
    os.environ["FABRICA_DESTRAVA"] = config["FABRICA_DESTRAVA"]
    abertas = cliente.todas("pulls")
    for numero, head, chave in prontas(cliente, abertas, vistos, agora):
        try:
            ativa = ligada(config) and escrita
            feita = agir(cliente, escrita, numero, head) if ativa else observar(cliente, numero, head)
            if feita:
                vistos[str(numero)] = [chave, agora]
        except (ErroDoGitHub, OSError, SystemExit) as erro:
            print(f"#{numero}: adiada ({erro})")
            repetida = vistos.get(str(numero), [None])[0] == chave
            vistos[str(numero)] = [chave, agora if repetida else 0]
        guardar(vistos)


def main():
    arquivo = Path(os.environ["STATE_DIRECTORY"]) / "vistos.json"
    vistos = json.loads(arquivo.read_text()) if arquivo.exists() else {}
    escrita = Cliente(os.environ) if os.environ.get("VPS_PERMITE_AGIR") == "sim" else None

    def guardar(vistos):
        temporario = arquivo.with_suffix(".tmp")
        temporario.write_text(json.dumps(vistos))
        temporario.replace(arquivo)

    rodada(Leitura(os.environ), vistos, escrita, guardar)
    guardar(vistos)


if __name__ == "__main__":
    main()
