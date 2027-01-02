import os

from scripts.fabrica import depois_das_revisoes, entrada, paradas
from scripts.freios.github_api import ler_pr

SEM_APROVACAO = paradas.Aviso(
    "as duas revisões foram gastas e este commit não tem aprovação; não há terceira",
    "chief",
    "Conserte com teste no mesmo ramo; com commit seu, a Fábrica confere o teste e segue sem revisão.",
)
ACHADO_ABERTO = SEM_APROVACAO._replace(
    motivo="a última revisão deixou achado para consertar e o commit novo não mexe no arquivo dele"
)


def seguir(alvo, pr, decisao, passo):
    publicar, concluir = passo
    cliente, dados = alvo.cliente, decisao.dados
    ja = depois_das_revisoes.julgado(dados, alvo.head) or depois_das_revisoes.registrado_depois(dados)
    feito = None if ja else depois_das_revisoes.novo(cliente, alvo.numero, dados, alvo.head)
    if not feito or depois_das_revisoes.seguranca_aberta(feito):
        return paradas.comentar(alvo, SEM_APROVACAO)
    if depois_das_revisoes.achado_sem_conserto(feito):
        return paradas.comentar(alvo, ACHADO_ABERTO)
    if feito.codigo:
        if entrada.teto_da_pr(cliente, pr, "agent:implement", ""):
            return paradas.parar(alvo, "a prova deste commit não saiu", gravado=True)
        return publicar(cliente, pr, "agent:implement", dados)
    depois_das_revisoes.dizer_o_que_muda(cliente, alvo.numero, feito)
    ambiente = dict(os.environ, PR_NUMBER=str(alvo.numero), GITHUB_REPOSITORY=cliente.repositorio)
    if not depois_das_revisoes.publicar(ambiente, dados, feito, (depois_das_revisoes.REVISOR, "")):
        aviso = SEM_APROVACAO._replace(motivo="o registrador não confirmou o registro do commit novo")
        return paradas.comentar(alvo, aviso)
    concluir(cliente, pr, ler_pr(cliente, alvo.numero), decisao.acao)
