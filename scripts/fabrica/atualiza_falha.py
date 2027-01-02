import os

from scripts.fabrica import atualiza_aviso, espera_sim, estado, investigacao, paradas, porteiro, tentativas
from scripts.fabrica import diagnostico as d

PERGUNTA = "**Pergunta de produto da atualização**"
CHAVE = "atualizacao-sem-juncao"
DE_PRODUTO = paradas.Aviso(
    "as duas mudanças trazem regras opostas e a escolha é de produto",
    "dono",
    "Responda à pergunta do comentário da atualização. O chief escreve a resposta na descrição da PR, "
    "onde o agente a lê, e retira needs-a-human.",
    etiqueta=paradas.PESSOA,
    libera="a resposta na descrição da PR e a retirada de needs-a-human; a atualização tenta de novo.",
    espera=espera_sim.RESPOSTA,
)


def pergunta_escrita():
    resto = atualiza_aviso.comeco_do_arquivo("comment.md").removeprefix(PERGUNTA)
    return next((linha.strip() for linha in resto.splitlines() if linha.strip()), "")


def marcar(alvo, pr, marca):
    nomes = {item["name"] for item in pr["labels"]}
    if estado.PESSOA in nomes:
        return estado.soltar(alvo.exigir, pr)
    if atualiza_aviso.comeco_do_arquivo("comment.md").startswith(PERGUNTA):
        estado.na_pr(alvo.exigir, pr, estado.PESSOA, motivo=DE_PRODUTO.motivo)
        return paradas.comentar(alvo, DE_PRODUTO._replace(decisao=pergunta_escrita()))
    if os.environ.get("FABRICA_DESTRAVA") == porteiro.LIGADA and not e_conserto(alvo, pr, nomes):
        return pedir_diagnostico(alvo, marca)
    return atualiza_aviso.marcar_falha(alvo, pr, marca)


def e_conserto(alvo, pr, nomes):
    parada = type("Parada", (), {"etiquetas": nomes, "ramo": pr["head"]["ref"]})
    return investigacao.e_conserto(alvo.cliente, parada)


def pedir_diagnostico(alvo, marca):
    causa = atualiza_aviso.causa_registrada()
    achado = d.Diagnostico(d.DESCONHECIDA, f"{CHAVE}: {causa}", "", True)
    execucao = f"{os.environ['GITHUB_RUN_ID']}:{os.environ['GITHUB_RUN_ATTEMPT']}"
    recibo = tentativas.recibo(tentativas.Tentativa(alvo.numero, alvo.head, achado, execucao))
    texto = (
        f"{recibo}\n{marca}\nA atualização do ramo não juntou a principal. {causa}. O diagnóstico vai ler a execução."
    )
    alvo.cliente.pedir("POST", f"issues/{alvo.numero}/comments", {"body": texto})
