import re
from typing import NamedTuple

from scripts.fabrica import entrada, espera_sim, paradas, porteiro, rigor
from scripts.freios.registro_da_pr import sim_registrado
from scripts.freios.registro_texto import linhas_que_valem, valores_de

FLUXOS_DA_PROPOSTA = rigor.FLUXOS_DA_PROPOSTA
MARCA = re.compile(r"<!-- fabrica:sim-do-conserto instrucao=(sim|nao) -->\nO que muda: (.+)")
PEDIR_SIM = "Pergunte ao dono e registre Exige pessoa: sim e o Sim do dono na revisão deste head."

REGISTRAR_PROVA = "Registre a prova da ponta atual no corpo da PR."
FALTA_O_SIM = "Exige pessoa: sim; falta"
SEGURANCA_ABERTA = "<!-- fabrica:seguranca-sem-conserto {} -->"


class Bloqueio(NamedTuple):
    motivo: str


def muda_trava(nomes):
    return any(rigor.trava_da_fabrica(nome) for nome in nomes)


def do_conserto(registros):
    return [achado for texto in registros if (achado := MARCA.match(texto))]


def pede_sim(dados):
    nomes = dados["arquivos"]
    pelo_robo = any(achado[1] == "sim" for achado in do_conserto(dados["registros"]))
    return muda_trava(nomes) or (pelo_robo and any(rigor.instrucao(nome) for nome in nomes))


def o_que_muda(dados):
    ditas = [achado[2] for achado in do_conserto(dados["registros"])]
    corpo = [linha.texto for linha in linhas_que_valem(dados.get("corpo") or "")]
    return (ditas or valores_de(corpo, "Muda") or ["a PR não diz; leia o diff antes de perguntar"])[-1]


def dos_arquivos(cliente, pr, nomes, **como):
    def origem():
        return porteiro.da_implementacao(pr, cliente.repositorio, lambda rota: cliente.pedir("GET", rota))

    return porteiro.dos_arquivos([{"filename": nome} for nome in nomes], origem, ramo_do_repo=True, **como)


def sem_robo(cliente, pr, dados):
    if rigor.grave_na_segunda(dados["registros"], dados["head"]):
        acao = "Leia o achado e conserte à mão no ramo; não há terceira revisão."
        return paradas.Aviso("a segunda revisão ainda traz achado de Perigo 5", "chief", acao, gravado=True)
    da_fabrica = rigor.da_fabrica(dados["arquivos"])
    if da_fabrica:
        motivo = rigor.achado_do_chief(dados["registros"], dados["head"])
    else:
        motivo = dos_arquivos(cliente, pr, dados["arquivos"], conserto=True)
    if motivo:
        acao = "Corrija no mesmo ramo e peça agent:review."
        if entrada.teto_da_pr(cliente, pr, "agent:review", ""):
            acao = "Corrija no mesmo ramo e leve ao dono: o teto de rodadas não aceita outra revisão."
        texto = f"revisão com achados que o robô não conserta ({motivo})"
        return paradas.Aviso(texto, "chief", acao, gravado=da_fabrica)
    return None


def protegida(cliente, pr, dados):
    return rigor.da_fabrica(dados["arquivos"]) or bool(dos_arquivos(cliente, pr, dados["arquivos"]))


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
    pedido = f"O que muda: {o_que_muda(dados)}. {PEDIR_SIM}" if sem_sim else ""
    if any(nome.lower().startswith(FLUXOS_DA_PROPOSTA) for nome in nomes):
        acao = "Confira o fluxo alterado e mescle pelas regras habituais."
        return paradas.Aviso(
            "os checks deste commit rodam com o fluxo da própria proposta",
            "chief",
            f"Falta o sim do dono. {pedido} {acao}" if sem_sim else acao,
        )
    if rigor.falta_independente(dados["registros"], nomes, head, dados["autor"]):
        return "agent:review"
    if sem_sim:
        aviso = paradas.Aviso("muda uma trava da Fábrica: falta o sim do dono", "chief", pedido)
        return a_espera(aviso, espera_sim.SIM_OU_COMMIT)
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


def travar(cliente, pr, dados, pedido):
    julgado = pedido in ("mesclar", "agent:implement") or isinstance(pedido, paradas.Aviso)
    prova = isinstance(pedido, paradas.Aviso) and pedido.acao == REGISTRAR_PROVA
    pessoa, antes = rigor.trava(dados, pedido, julgado)
    motivo = pessoa or (prova and pedido.motivo)
    if motivo and (antes or exige_caminho_rigoroso(cliente, pr, dados)):
        if so_falta_o_sim(pedido, pessoa):
            aviso = paradas.Aviso(pessoa, "chief", paradas.acao_de(pessoa))
            return a_espera(aviso, espera_sim.SO_O_SIM), False
        return Bloqueio(motivo), False
    if so_falta_o_sim(pedido, pessoa) and pedido != "mesclar":
        return a_espera(pedido._replace(acao=PEDIR_SIM), espera_sim.SIM_OU_COMMIT), False
    return sem_pessoa(cliente, pr, dados, pedido)


def sem_pessoa(cliente, pr, dados, pedido):
    if pedido == "mesclar":
        final = na_mescla(cliente, pr, dados)
        return final, final == "agent:review"
    if pedido == "agent:implement":
        return sem_robo(cliente, pr, dados) or pedido, False
    return (pedido == "agent:review" and seguranca_aberta(dados)) or pedido, False
