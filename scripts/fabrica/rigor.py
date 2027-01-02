import posixpath
import re

from scripts.fabrica import fluxos, laco, nivel, porteiro
from scripts.freios.github_api import ler_prova
from scripts.freios.registro_da_pr import (
    PERIGO_QUE_SEMPRE_CONSERTA,
    Pr,
    com_veredito,
    do_head_de,
    falta_da_prova_no_head,
    falta_da_revisao,
    grave,
    ler_registro,
    sim_registrado,
    textos_do_registro,
    veredito_que_reprova,
)
from scripts.freios.registro_texto import igual, valores_de

CONFIG_DOS_AGENTES = (".pi/", ".mcp.json", ".sandcastle/")
REVISOR_DA_JUNCAO = "junção da Fábrica"
TRAVAS = (
    *nivel.SEMPRE,
    "scripts/fabrica/travas.py",
    "scripts/fabrica/rigor.py",
    "scripts/fabrica/passo.py",
    "scripts/fabrica/mescla_vps.py",
    "scripts/fabrica/reserva_passo.py",
    "scripts/fabrica/relogio/mescla",
    ".github/workflows/agent-promote-queued.yml",
    "scripts/fabrica/escolha_do_passo.py",
    "scripts/fabrica/entrada.py",
    "scripts/fabrica/laco.py",
    "scripts/fabrica/puro.py",
    "scripts/fabrica/recibo.py",
    "scripts/fabrica/tentativas.py",
    "scripts/fabrica/destravar.py",
    "scripts/fabrica/laudo.py",
    "scripts/fabrica/investigacao.py",
    "scripts/fabrica/espera_conserto.py",
    "scripts/fabrica/liberacao.py",
    "scripts/fabrica/principal_quebrada.py",
    "scripts/fabrica/conserto.py",
    "scripts/fabrica/vermelho.py",
    "scripts/fabrica/entrega.py",
    "scripts/fabrica/rodadas.py",
    "scripts/fabrica/pedido_da_pr.py",
    "scripts/fabrica/disparo.py",
    "scripts/fabrica/sino.py",
    "scripts/fabrica/cercar.py",
    "scripts/fabrica/leitor_de_fluxo.sh",
    "scripts/crew_sim.py",
    "scripts/fabrica/ultima_revisao.py",
    "scripts/fabrica/juncao.py",
    "scripts/fabrica/juntar_listas.py",
    "scripts/fabrica/prova_do_revisor.py",
    "scripts/fabrica/medir.sh",
    "scripts/fabrica/prova_de_tela.py",
    "scripts/fabrica/prova_pedida.py",
    "scripts/fabrica/registro_do_revisor.py",
    "scripts/fabrica/conferencia.py",
    "scripts/fabrica/assinatura.py",
    "scripts/fabrica/passkey_do_dono.json",
    ".claude/",
    *CONFIG_DOS_AGENTES,
)
REGRAS_DOS_AGENTES = {"agents.md", "claude.md", "coding_standards.md"}
NAO_AFROUXA = re.compile(r"scripts/mutar/equivalentes(/[^/]+)?\.json")


def da_fabrica(nomes):
    return any(porteiro.parte_da_fabrica(nome) for nome in nomes)


def clean(registros, head, autor):
    oficiais = [r for r in registros if getattr(r, "revisao_do_dono", None) == head]
    return not falta_da_revisao(oficiais, head, autor) and not falta_da_revisao(registros, head, autor)


def falta_a_prova(cliente, pr, registros, nomes):
    if not grave(nomes) or fluxos.fora_do_alcance(nomes):
        return False
    head = pr["head"]["sha"]
    prova = ler_prova(cliente, pr["number"], {"arquivos": nomes, "registros": registros, "head": head})
    return bool(falta_da_prova_no_head(Pr(pr["body"] or "", head, prova=prova)))


def limpo_da_juncao(dados):
    head, registros = dados["head"], dados["registros"]
    if veredito_que_reprova(com_veredito(registros), head):
        return False
    oficiais = (r for r in registros if getattr(r, "revisao_do_dono", None) == head)
    return any(
        quem.startswith(REVISOR_DA_JUNCAO) for r in oficiais for quem in valores_de(textos_do_registro(r), "Revisor")
    )


def independente(registro, autor=""):
    textos = textos_do_registro(registro)
    quem = [re.sub(r"^(?:worker|o)\s+", "", nome.strip().lower()) for nome in valores_de(textos, "Revisor")]
    autores = {nome.strip().lower() for nome in (autor or "", *valores_de(textos, "Autor")) if nome}
    if valores_de(textos, "Sim do dono"):
        return False
    return not any(nome == "chief" or nome.startswith("agent-implement") or nome in autores for nome in quem)


def revisoes_independentes(registros, autor):
    for registro in registros:
        dele = getattr(registro, "revisao_do_dono", None)
        if not dele or not independente(registro, autor):
            continue
        for textos in do_head_de(com_veredito([registro]), dele):
            vereditos = set(valores_de(textos, "Veredito")) & {"CLEAN", "FINDINGS"}
            for revisor in valores_de(textos, "Revisor")[:1] if vereditos else ():
                yield revisor.lower(), dele, vereditos


def falta_independente(registros, nomes, head, autor):
    if not da_fabrica(nomes):
        return False
    revisoes = list(revisoes_independentes(registros, autor))
    acharam = {revisor for revisor, _, vereditos in revisoes if "FINDINGS" in vereditos}
    return not revisoes or revisoes[-1][1:] != (head, {"CLEAN"}) or revisoes[-1][0] in acharam


def pediu_antes(registros, head, nomes):
    todos = com_veredito(registros)
    do_head = do_head_de(todos, head)
    ditos = ditos_de_pessoa(t for t in todos if t not in do_head and "FINDINGS" in valores_de(t, "Veredito"))
    return ditos if da_fabrica(nomes) else [dito for dito in ditos if igual(dito, "sim")]


def ditos_de_pessoa(pareceres):
    return [
        valor
        for textos in pareceres
        for valor in valores_de(textos, "Exige pessoa")
        if igual(valor, "sim") or igual(valor, "dúvida")
    ]


def pede_pessoa(registros, head, nomes=()):
    do_head = do_head_de(com_veredito(registros), head)
    ditos = pediu_antes(registros, head, nomes) + ditos_de_pessoa(do_head)
    if not ditos or any(sim_registrado(r, head) for r in registros):
        return None
    return f"o registro de revisão diz Exige pessoa: {ditos[-1]}"


def sim_so_na_mescla(dados):
    todos, head = com_veredito(dados["registros"]), dados["head"]
    if veredito_que_reprova(todos, head) != "FINDINGS" or laco.pergunta(dados):
        return False
    if do_pedido(dados):
        return True
    return not any(igual(dito, "dúvida") for dito in ditos_de_pessoa(do_head_de(todos, head)))


def do_pedido(dados):
    return dados.get("sim_do_pedido") is not None


def coberta(dados):
    return dados.get("sim_do_pedido") == ""


def trava(dados, pedido, julgado):
    registros, head, nomes = dados["registros"], dados["head"], dados["arquivos"]
    conserta = pedido == "agent:implement" and (do_pedido(dados) or da_fabrica(nomes))
    if coberta(dados) or not julgado or conserta:
        return None, False
    pessoa = pede_pessoa(registros, head, nomes)
    return pessoa, bool(pessoa and pedido == "mesclar" and pediu_antes(registros, head, nomes))


def instrucao(nome):
    limpo = posixpath.normpath(nome).lower()
    return limpo.startswith(".agents/skills/") or posixpath.basename(limpo) in REGRAS_DOS_AGENTES


def trava_da_fabrica(nome):
    limpo = posixpath.normpath(nome).lower()
    return instrucao(nome) or (limpo.startswith(TRAVAS) and not NAO_AFROUXA.fullmatch(limpo))


def produto_em_duvida(textos):
    campos = (("Muda o produto", "sim"), ("Exige pessoa", "dúvida"))
    return all(any(igual(v, dito) for v in valores_de(textos, campo)) for campo, dito in campos)


def achado_do_chief(registros, head):
    reprovados = [r for r in registros if veredito_que_reprova(com_veredito([r]), head)]
    if not reprovados:
        return "não há registro de achados deste commit"
    for registro in reprovados:
        if produto_em_duvida(textos_do_registro(registro)):
            return "há dúvida sobre uma decisão de produto"
        if motivo := motivo_nos_achados(registro):
            return motivo
    return None


def grave_na_segunda(registros, head):
    todos = com_veredito(registros)
    do_head = [r for r in registros if veredito_que_reprova(com_veredito([r]), head)]
    antes = any(t not in do_head_de(todos, head) for t in todos)
    return antes and any(um.perigo == PERIGO_QUE_SEMPRE_CONSERTA for r in do_head for um in ler_registro(r)[1])


def motivo_nos_achados(registro):
    ditas, achados, erros = ler_registro(registro)
    if erros or not achados or ditas != [len(achados)]:
        return "não consegui ler todos os achados do registro"
    for um in achados:
        if fluxos.e_fluxo(um.arquivo) and not fluxos.alcancam():
            return f"achado em arquivo que o robô não altera: {porteiro.caminho_seguro(um.arquivo)}"
    return None


def espera_o_dono(dados, julgar):
    return bool(laco.pergunta(dados) and laco.pergunta(dict(dados, sim_do_pedido=julgar(dados))))


def para_antes_do_conserto(arquivos, ler_registros, pr, julgar=lambda dados: None):
    nomes = [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]
    if not da_fabrica(nomes):
        return None
    registros, head = ler_registros(), pr["head"]["sha"]
    if espera_o_dono({"corpo": pr.get("body") or "", "registros": registros, "head": head}, julgar):
        return "a PR espera uma resposta do dono"
    return achado_do_chief(registros, head) if veredito_que_reprova(com_veredito(registros), head) else None
