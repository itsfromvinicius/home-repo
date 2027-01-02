import re

from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de, valores_distintos

GRAVES = (
    ".github/workflows/",
    ".github/actions/",
    ".githooks/",
    ".sandcastle/",
    "scripts/freios/",
    "scripts/fabrica/achado.py",
    "scripts/fabrica/apoio_atualiza_pr.py",
    "scripts/fabrica/atualiza_aviso.py",
    "scripts/fabrica/atualiza_escrita.py",
    "scripts/fabrica/atualiza_git.py",
    "scripts/fabrica/atualiza_pr.py",
    "scripts/fabrica/atualiza_prova.py",
    "scripts/fabrica/assinatura.py",
    "scripts/fabrica/passkey_do_dono.json",
    "scripts/fabrica/blindar.sh",
    "scripts/fabrica/cercar.py",
    "scripts/fabrica/claude-gerenciado.json",
    "scripts/fabrica/conferencia.py",
    "scripts/fabrica/conserto.py",
    "scripts/fabrica/contexto_mapa.py",
    "scripts/fabrica/divisao.py",
    "scripts/fabrica/liberacao.py",
    "scripts/fabrica/leitor_de_fluxo.sh",
    "scripts/fabrica/sino.py",
    "scripts/fabrica/rodadas.py",
    "scripts/fabrica/pedido_da_pr.py",
    "scripts/fabrica/disparo.py",
    "scripts/fabrica/entrada.py",
    "scripts/fabrica/depois_das_revisoes.py",
    "scripts/fabrica/sem_terceira.py",
    "scripts/fabrica/dependencia_de_pr.py",
    "scripts/fabrica/medidas_do_ticket.py",
    "scripts/fabrica/diagnostico.py",
    "scripts/fabrica/entrega.py",
    "scripts/fabrica/escolha_do_passo.py",
    "scripts/fabrica/escopo_spec.py",
    "scripts/fabrica/espera.py",
    "scripts/fabrica/motivo.py",
    "scripts/fabrica/tickets.py",
    "scripts/fabrica/cota_etapa.py",
    "scripts/fabrica/destravar.py",
    "scripts/fabrica/selecao.py",
    "scripts/fabrica/estado.py",
    "scripts/fabrica/fluxos.py",
    "scripts/fabrica/mudanca_de_fluxo.py",
    "scripts/fabrica/etapas.json",
    "scripts/fabrica/fluxo_das_etapas.py",
    "scripts/fabrica/fila.py",
    "scripts/fabrica/juncao.py",
    "scripts/fabrica/laco.py",
    "scripts/fabrica/laudo.py",
    "scripts/fabrica/investigacao.py",
    "scripts/fabrica/espera_conserto.py",
    "scripts/fabrica/principal_quebrada.py",
    "scripts/fabrica/ligar.py",
    "scripts/fabrica/ligar_agente.py",
    "scripts/fabrica/lista.json",
    "scripts/fabrica/passo.py",
    "scripts/fabrica/passo_do_mapa.py",
    "scripts/fabrica/paradas.py",
    "scripts/fabrica/porta.py",
    "scripts/fabrica/porta_crew.py",
    "scripts/fabrica/agente.py",
    "scripts/fabrica/porteiro.py",
    "scripts/fabrica/puro.py",
    "scripts/fabrica/recibo.py",
    "scripts/fabrica/registro_do_revisor.py",
    "scripts/fabrica/repo_de_trabalho.py",
    "scripts/fabrica/resolvido.py",
    "scripts/fabrica/rigor.py",
    "scripts/fabrica/segunda.py",
    "scripts/fabrica/selar.py",
    "scripts/fabrica/tentativas.py",
    "scripts/fabrica/travas.py",
    "scripts/fabrica/vermelho.py",
    "scripts/fabrica/ultima_revisao.py",
    "scripts/fabrica/prova_do_revisor.py",
    "scripts/fabrica/medir.sh",
    "scripts/fabrica/prova_de_tela.py",
    "scripts/fabrica/prova_pedida.py",
    "scripts/aprender/vazamento.py",
    "scripts/aprender/barrar.py",
    "scripts/aprender/corpo_pr.py",
    "scripts/aprender/head_publico.py",
    "scripts/aprender/apoio_vazamento.py",
    "scripts/aprender/fontes.py",
    "scripts/aprender/atualizada.py",
    "scripts/aprender/amostra.py",
    "scripts/coletor/dia.py",
    "scripts/coletor/guarda.py",
    "scripts/coletor/ia.py",
    "scripts/coletor/lavish.py",
    "scripts/coletor/temas.py",
    ".pi/extensions/lib/chief-trava",
    ".pi/extensions/crew-trava",
    ".pi/extensions/crew-aprovacao",
    "scripts/crew_mesclar",
    "scripts/crew_porta",
    "scripts/crew_sim.py",
    ".agents/skills/buy-domain/",
    ".agents/skills/aapanel/",
    "config/logins.json",
    "model_routing.json",
    "repos.json",
    "scripts/agy_",
    "scripts/apagar",
    "scripts/chave_pagina",
    "scripts/coletor/pessoa",
    "scripts/coletor/segredo",
    "scripts/coletor/filtro",
    "scripts/coletor/vps_trava",
    "scripts/coletor/x_conta",
    "scripts/coletor/x_entrada",
    "scripts/linkedin_direto",
    "scripts/logins",
    "scripts/pagina_skills/",
    "scripts/pessoal",
    "scripts/pods/",
    "scripts/posts_x/",
    "scripts/robo_facebook/",
    "scripts/vps-",
    "scripts/video/observa/precos",
    "scripts/video/observa/cota",
    "scripts/video/publicar/",
)


def caminho_grave(nome):
    pasta, _, arquivo = nome.rpartition("/")
    if not nome.startswith((".github/", ".githooks/")):
        if arquivo.startswith("test_") or arquivo.endswith((".test.ts", ".test.cjs", ".md")):
            return False
    if pasta == "scripts/fabrica":
        return nome in GRAVES or (arquivo.startswith("chamada") and arquivo.endswith(".yml"))
    return nome.startswith(GRAVES) or bool(re.fullmatch(r"\.env(\..+)?", arquivo))


def grave(arquivos):
    return not arquivos or any(caminho_grave(nome.lower()) for nome in arquivos)


def sim_registrado(registro, head):
    if getattr(registro, "revisao_do_dono", None) != head:
        return False
    cabecalho = (
        r"Registro de revisão independente\n\n"
        r"Veredito: CLEAN\n"
        rf"Head: {re.escape(head)}\n"
        r"Autor: .+\nRevisor: .+\nRisco: .+\n"
        r"(?:Muda o produto: .+\n)?"
        r"(?:Door: .+\n)?(?:Blast Radius: .+\n)?"
        r"Exige pessoa: sim\nSim do dono: [^\w\n]*\w.*\n"
        r"Achados: [0-9]+(?:\n|$)"
    )
    return re.match(cabecalho, registro) is not None


def correcao_do_registro(registros, head):
    for texto in registros:
        primeira = texto.strip().partition("\n")[0]
        if not re.match(r"Correção do registro\b", primeira, re.I):
            continue
        candidatos = re.findall(r"\b[0-9a-f]{7,40}\b", primeira.lower())
        if head.startswith(tuple(candidatos)):
            return "correção do registro neste head; confira o achado antes de prosseguir"
    return None


SEM_VOLTA = "a PR não escreve a volta (Desfazer)"


def veto_do_pedido(pr, pessoa):
    if pessoa and pr.sim_do_pedido and not any(sim_registrado(r, pr.head) for r in pr.registros):
        if pr.sim_do_pedido == SEM_VOLTA:
            return SEM_VOLTA
        return f"one-way: falta o Sim do dono neste head ({pr.sim_do_pedido})"
    return correcao_do_registro(pr.registros, pr.head)


def veto(pr, pareceres, pessoa=True):
    if paradas := pr.etiquetas & {"agent:blocked", "needs-a-human"}:
        return f"PR bloqueada por {sorted(paradas)[0]}"
    if pr.sim_do_pedido is not None:
        return veto_do_pedido(pr, pessoa)
    corpo = [linha.texto for linha in linhas_que_valem(pr.corpo)]
    porta = valores_distintos(corpo, "Door")
    if porta == ["one-way"]:
        if not any(sim_registrado(r, pr.head) for r in pr.registros):
            return "one-way: falta o Sim do dono neste head"
        return correcao_do_registro(pr.registros, pr.head)
    if porta != ["two-way"]:
        return "preencha a linha Door: two-way ou one-way; se repetir, use o mesmo valor"
    if pessoa and any(igual(v, "sim") for linhas in [corpo, *pareceres] for v in valores_de(linhas, "Exige pessoa")):
        if not any(sim_registrado(r, pr.head) for r in pr.registros):
            return "Exige pessoa: sim; falta Sim do dono no registro oficial deste head"
    return correcao_do_registro(pr.registros, pr.head)
