import json
import os
import time
from pathlib import Path

from scripts.fabrica import disparo, laco, passo, porteiro
from scripts.freios import sim_no_pedido
from scripts.freios.github_api import Cliente, ErroDoGitHub, ler_pr

MODO = "FABRICA_VPS"
LIGADA = "ligada"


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
    if dados["head"] != head or dados["etiquetas"] or laco.pergunta(dados):
        return None
    dados["adia_prova"] = sim_no_pedido.adia_prova(cliente, numero, dados)
    pedido, _ = passo.proposta(cliente, pr, dados, "agenda")
    if pedido != "mesclar":
        return None
    atual = cliente.pedir("GET", f"pulls/{numero}")
    if candidata(cliente, atual) and passo.confirma_mescla(cliente, atual, dados):
        return dados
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
    nomes = (MODO, "FABRICA_AGENTES", "FABRICA_REVISAO", "FABRICA_DESTRAVA")
    valores = {}
    for nome in nomes:
        try:
            valores[nome] = cliente.pedir("GET", f"actions/variables/{nome}")["value"]
        except ErroDoGitHub as erro:
            if "respondeu 404 " not in str(erro):
                raise
            valores[nome] = ""
    return valores


def rodada(cliente, vistos):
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
            if avaliar(cliente, numero, head):
                print(f"pronta #{numero} {head}")
            vistos[str(numero)] = [chave, agora]
        except (ErroDoGitHub, OSError) as erro:
            print(f"#{numero}: adiada ({erro})")


def main():
    arquivo = Path(os.environ["STATE_DIRECTORY"]) / "vistos.json"
    vistos = json.loads(arquivo.read_text()) if arquivo.exists() else {}
    rodada(Leitura(os.environ), vistos)
    temporario = arquivo.with_suffix(".tmp")
    temporario.write_text(json.dumps(vistos))
    temporario.replace(arquivo)


if __name__ == "__main__":
    main()
