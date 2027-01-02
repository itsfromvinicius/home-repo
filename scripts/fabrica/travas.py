import re
from typing import NamedTuple

from scripts.fabrica import (
    depois_das_revisoes,
    entrada,
    espera_sim,
    fluxos,
    laco,
    paradas,
    porteiro,
    prova_pedida,
    rigor,
    segunda,
)
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios import sim_no_pedido
from scripts.freios.registro_da_pr import SoFaltaOSim, com_veredito, decidir, do_head_de, pr_lida, sim_registrado
from scripts.freios.registro_texto import linhas_que_valem, valores_de

MARCA = re.compile(r"<!-- fabrica:sim-do-conserto(?: instrucao=\w+)? -->\nO que muda: (.+)")
PEDIR_SIM = "Pergunte ao dono e registre Exige pessoa: sim e o Sim do dono na revisão deste head."
ESCREVA_A_VOLTA = "Escreva a linha Desfazer no corpo da PR; não há decisão nova para o dono."
A_VOLTA_ESCRITA = "a linha Desfazer no corpo; a Fábrica confere de novo sozinha quando o corpo muda."
FALTA_A_VOLTA = paradas.Aviso(sim_no_pedido.SEM_VOLTA, "chief", ESCREVA_A_VOLTA, libera=A_VOLTA_ESCRITA)

REGISTRAR_PROVA = "Registre a prova da ponta atual no corpo da PR."
CHECKS_DA_PROPOSTA = "Os checks deste commit rodaram com o fluxo da própria proposta."
FALTA_O_SIM = "Exige pessoa: sim; falta"
SEGURANCA_ABERTA = "<!-- fabrica:seguranca-sem-conserto {} -->"


class Bloqueio(NamedTuple):
    motivo: str


def muda_trava(nomes):
    return any(rigor.trava_da_fabrica(nome) for nome in nomes)


def do_conserto(registros):
    return [achado for texto in registros if (achado := MARCA.match(texto))]


def pede_sim(dados):
    return muda_trava(dados["arquivos"]) or any(map(sim_no_pedido.decide_a_mescla, dados["arquivos"]))


def o_que_muda(dados):
    if entrou := depois_das_revisoes.entrou_neste_commit(dados):
        return entrou
    ditas = [achado[1] for achado in do_conserto(dados["registros"])]
    corpo = [linha.texto for linha in linhas_que_valem(dados.get("corpo") or "")]
    return (
        ditas
        or valores_de(corpo, "Trava")
        or valores_de(corpo, "Muda")
        or ["a PR não diz; leia o diff antes de perguntar"]
    )[-1]


def mudanca_da_trava(dados):
    ressalva = f" {CHECKS_DA_PROPOSTA}" if any(map(fluxos.e_fluxo, dados["arquivos"])) else ""
    return f"O que muda: {o_que_muda(dados)}.{ressalva}"


def decisao_do_parecer(dados):
    return paradas.pergunta_do_revisor(dados) or f"autorizar a entrada desta mudança ({o_que_muda(dados)})?"


def dos_arquivos(cliente, pr, nomes):
    def origem():
        return porteiro.da_implementacao(
            pr, cliente.repositorio, lambda rota: rt.cliente_da_fabrica(cliente).pedir("GET", rota)
        )

    return porteiro.dos_arquivos([{"filename": nome} for nome in nomes], origem, ramo_do_repo=True)


def sem_robo(cliente, pr, dados):
    if not rigor.da_fabrica(dados["arquivos"]) or rigor.limpo_da_juncao(dados) or prova_pedida.pedida(dados):
        return None
    if motivo := rigor.achado_do_chief(dados["registros"], dados["head"]):
        acao = "Corrija no mesmo ramo e peça agent:review."
        if entrada.teto_da_pr(cliente, pr, "agent:review", "") not in (None, segunda.SEM_MOTIVO):
            acao = "Corrija no mesmo ramo e leve ao dono: o teto de rodadas não aceita outra revisão."
        texto = f"revisão com achados que o robô não conserta ({motivo})"
        return paradas.Aviso(texto, "chief", acao, gravado=True)
    return None


def protegida(cliente, pr, dados):
    nomes = dados["arquivos"]
    return rigor.da_fabrica(nomes) or pede_sim(dados) or bool(dos_arquivos(cliente, pr, nomes))


def exige_caminho_rigoroso(cliente, pr, dados):
    return protegida(cliente, pr, dados) or tem_link(cliente, dados)


def conserta_antes_do_sim(cliente, pr, dados):
    if not rigor.sim_so_na_mescla(dados):
        return False
    pessoa, _ = rigor.trava(dados, "agent:implement", True)
    return not pessoa or not exige_caminho_rigoroso(cliente, pr, dados)


def tem_link(cliente, dados):
    arvore = cliente.pedir("GET", f"git/trees/{dados['head']}?recursive=1")
    nomes = set(dados["arquivos"])
    return arvore["truncated"] or any(item["mode"] == "120000" and item["path"] in nomes for item in arvore["tree"])


def na_mescla(cliente, pr, dados):
    pedido = conferir(cliente, pr, dados) if protegida(cliente, pr, dados) else "mesclar"
    if pedido == "mesclar" and tem_link(cliente, dados):
        return paradas.Aviso(
            "a PR traz link simbólico, que o nome do arquivo não denuncia",
            "chief",
            "Confira o destino do link e mescle pelas regras habituais.",
        )
    return pedido


def conferir(cliente, pr, dados):
    head, nomes = dados["head"], dados["arquivos"]
    sem_sim = pede_sim(dados) and not any(sim_registrado(r, head) for r in dados["registros"])
    if rigor.falta_independente(dados["registros"], nomes, head, dados["autor"]):
        return "agent:review"
    motivo = sem_sim and sim_no_pedido.motivo_da_chamada(cliente, pr["number"], dados)
    if motivo == sim_no_pedido.SEM_VOLTA:
        return FALTA_A_VOLTA
    if motivo:
        pedido = f"{mudanca_da_trava(dados)} {PEDIR_SIM}"
        aviso = paradas.Aviso("muda uma trava da Fábrica: falta o sim do dono", "chief", pedido)
        decisao = f"autorizar esta mudança numa trava ({o_que_muda(dados)})? Por que chama: {motivo}."
        return a_espera(aviso._replace(decisao=decisao), espera_sim.SIM_OU_COMMIT)
    return "mesclar"


def a_espera(aviso, espera):
    return aviso._replace(etiqueta=paradas.PESSOA, gravado=True, espera=espera, libera=espera_sim.LIBERA)


def so_falta_o_sim(pedido, pessoa):
    vetada = isinstance(pedido, paradas.Aviso) and pedido.motivo.startswith(FALTA_O_SIM)
    return bool(pessoa) and pessoa.endswith(": sim") and (pedido == "mesclar" or vetada)


def seguranca_aberta(dados):
    marca = SEGURANCA_ABERTA.format(dados["head"])
    if not any(texto.startswith(marca) for texto in dados["registros"]):
        return None
    motivo = "o conserto não fechou um achado de segurança, cujo detalhe não é publicado"
    return paradas.Aviso(motivo, "chief", paradas.FALHA_RESERVADA.acao, gravado=True)


def so_falta_adiar_a_prova(cliente, pr, dados, pedido):
    if not isinstance(pedido, paradas.Aviso) or not isinstance(pedido.motivo, SoFaltaOSim):
        return False
    estados = laco.situacoes(laco.checks(cliente, dados["head"]))
    if any(estados[nome] not in (laco.VERDE, laco.RODANDO) for nome in laco.DO_CODIGO):
        return False
    lida = pr_lida(dados, cliente.repositorio, ".", exigir_historico=True)
    if not isinstance(decidir(lida)[1], SoFaltaOSim):
        return False
    resto = na_mescla(cliente, pr, dados)
    return resto == "mesclar" or (isinstance(resto, paradas.Aviso) and bool(resto.espera))


def falta_provar(dados):
    registros = com_veredito(dados["registros"])
    textos = [texto for um in do_head_de(registros, dados["head"]) for texto in um]
    textos += [linha.texto for linha in linhas_que_valem(dados["corpo"])]
    ditos = valores_de(textos, "Só depois do merge") + valores_de(textos, "Primeiro caso real")
    return "; ".join(dict.fromkeys(ditos)) or "veja a seção Prova real no corpo da PR"


def pergunta_do_adiamento(dados, pessoa):
    pergunta = f"Autoriza entrar na main com a prova só depois do merge? Falta provar: {falta_provar(dados)}."
    if pede_sim(dados):
        pergunta += f" O mesmo sim autoriza mudar uma trava da Fábrica. {mudanca_da_trava(dados)}"
    if pessoa:
        pergunta += f" O mesmo sim responde ao parecer anterior: {pessoa}."
    aviso = paradas.Aviso("só falta o sim do dono para adiar a prova", "dono", pergunta)
    return a_espera(aviso, espera_sim.SO_O_SIM if pessoa else espera_sim.SIM_OU_COMMIT)


def travar(cliente, pr, dados, pedido):
    julgado = pedido in ("mesclar", "agent:implement") or isinstance(pedido, paradas.Aviso)
    prova = isinstance(pedido, paradas.Aviso) and pedido.acao == REGISTRAR_PROVA
    pessoa, antes = rigor.trava(dados, pedido, julgado)
    if (not pessoa or pessoa.endswith(": sim")) and so_falta_adiar_a_prova(cliente, pr, dados, pedido):
        return pergunta_do_adiamento(dados, pessoa), False
    motivo = pessoa or (prova and pedido.motivo)
    if so_falta_o_sim(pedido, pessoa) and depois_das_revisoes.registrado_depois(dados):
        aviso = paradas.Aviso(pessoa, "chief", f"{mudanca_da_trava(dados)} {PEDIR_SIM}")
        return a_espera(aviso, espera_sim.SO_O_SIM), False
    if motivo and (antes or exige_caminho_rigoroso(cliente, pr, dados)):
        if so_falta_o_sim(pedido, pessoa):
            aviso = paradas.Aviso(pessoa, "chief", paradas.acao_de(pessoa), decisao=decisao_do_parecer(dados))
            return a_espera(aviso, espera_sim.SO_O_SIM), False
        return Bloqueio(motivo), False
    if so_falta_o_sim(pedido, pessoa) and pedido != "mesclar":
        aviso = pedido._replace(acao=PEDIR_SIM, decisao=decisao_do_parecer(dados))
        return a_espera(aviso, espera_sim.SIM_OU_COMMIT), False
    return sem_pessoa(cliente, pr, dados, pedido)


def sem_pessoa(cliente, pr, dados, pedido):
    if pedido == "mesclar":
        final = na_mescla(cliente, pr, dados)
        return final, final == "agent:review"
    if pedido == "agent:implement":
        return sem_robo(cliente, pr, dados) or pedido, False
    return (pedido == "agent:review" and seguranca_aberta(dados)) or pedido, False
