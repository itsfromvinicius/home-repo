import json
import os
import re
import sys

Fail = None
crew = None

TIPOS = ("decisao", "merge", "risco", "resultado", "travado")
DOS_MOTIVOS = {"DECISÃO DO DONO": "decisao", "SEM VOLTA": "merge", "PROBLEMA": "travado", "RESUMO": "resultado"}
DOS_AVISOS = {
    "decision_needed": "decisao",
    "main_vermelha": "risco",
    "retomada_esgotada": "travado",
    "maquina_muda": "travado",
}
COBRAR = {"decisao", "merge", "travado", "sinal", "resultado"}
TETO_HORA = 2
REPETIDA_HORAS = 12
RISCO_REPETIDO_MINUTOS = 15
COISA = r"(segredo|senha|token|chave|credencia\w*|dados? pessoa\w*|conversa particular|cpf)"
FORA = r"(vazad|vazou|vazar|vazamento|expost|exposiç|público|publicad|no histórico)"
NEGADO = re.compile(r"\b(sem|nenhum|nenhuma|trava de|busca de|freio de)\s+(o |a )?(%s|%s)\w*" % (COISA, FORA), re.I)
EXPOSTO = re.compile(r"\b%s\b.{0,120}?%s|%s.{0,120}?\b%s\b" % (COISA, FORA, FORA, COISA), re.I)
SINAL = re.compile(
    r"\b(dono|dinheiro|cobran[çc]\w*|fatura\w*|pagamento|pagar|compra\w*|segurança|segredo|senha|token|chaves?|credencia\w*|bloquead\w*|suspens\w*|banid\w*|dados?)\b"
    r"|R\$|US\$|\b(às|as|até|antes das|depois das|para as|hoje)\s+\d{1,2}(:\d{2}|h\b)",
    re.I,
)
PEDIDO_AO_CHIEF = re.compile(
    r"\b(decis[ãa]o (é )?sua|s[óo] voc[êe]|seus? (ok|sim|aviso)|suas? respostas?|respostas? suas?|(é|são) seus?|para você (ler|conferir)"
    r"|me aceita|sim dele|toques? dele|2º toque|ele aprovou|pedido por ele|faltava a ele|pode gravar|n[ãa]o marque"
    r"|confirme o hor[áa]rio|chamadas? pagas?|falta (só )?voc[êe]|reposit[óo]rios? p[úu]blicos?|abrem? sem login"
    r"|pedido (pronto|escrito),? n[ãa]o enviado|celular dele|toque exato|ele aponta|pedi que ele decida|me diga)\b|\b(aceita|autorizas?)\?|\bdas \d{1,2}:\d{2}|\bposso\b[^.?!]{0,200}\?",
    re.I,
)
NAO_ESPERA = re.compile(
    r"\bURGENTE\b|\bNA TELA AGORA\b|\bPRECISA (DELE|MUDAR)\b|\b(?i:n[ãa]o (mescl\w*|junt\w*|ligue\b|publi(que|car)\b))"
    r"|(?i:\bresponda (já|até)\b|\bn[ãa]o volta sozinh\w*)"
)
PRAZO = re.compile(r"\b(?:até|às|antes das|roda|sai)\s+(?:às\s+)?(\d{1,2}):(\d{2})", re.I)
ASSINATURA = re.compile(r"^\s*(?:(?:\[[^\]]{1,40}\]|(?:De )?[\w.-]{1,40}:)\s*){0,2}")
SO_NO_TERMINAL = "só no terminal"
DO_ROBO = re.compile(r"saiu da lista do dono: «[^»]*», ele respondeu: Saiu pelo robô[^|]*")
SO_MOLDURA = re.compile(r"\[mesa\] novo na página do dono:|Ver tudo e pôr em dia: emdia|[|\s]")
POSTAGEM = r"(post\w*|publica\w*|rob[oô]|renovação do acesso|toque de velocidade)"
QUEBRA = r"(falh(ou|a|ando)\b|quebr(ou|ado)|não saiu|n[ãa]o vai sair|barra\b|não abriu|não publicou|nada publicado|nada sai\b|erro\b|travou|caiu)"
SEM_QUEBRA = re.compile(r"\b(sem|nenhum|nenhuma|não)\s+(falh|erro\b|quebr|caiu|travou)\w*", re.I)
FALHA_DE_POST = re.compile(
    r"\bparar tudo\b|\b%s\b.{0,120}?\b%s|\b%s.{0,120}?\b%s\b" % (POSTAGEM, QUEBRA, QUEBRA, POSTAGEM), re.I
)
DA_PAGINA = ("[mesa]", "[página do dono]")
NOVO_NA_PAGINA = "[mesa] novo na página do dono:"
ROTINA_DA_PAGINA = (
    NOVO_NA_PAGINA,
    "[mesa] os dados da página",
    "[mesa] ALARME",
    "[mesa] na lista do dono sem jeito",
    "[mesa] «Seu dia»",
    "[página do dono]",
)
FALA_COLADA_MINUTOS = 15
COBRAR_MINUTOS = 15
JA_COBRADAS = set()


def arquivo(nome):
    return os.path.join(crew.STATE, "_chief", nome)


def falhou(dados):
    sys.stderr.write(json.dumps(dados, ensure_ascii=False) + "\n")


def config():
    return crew.file_state(arquivo("filtro.json"))


def ligado():
    return bool(config())


def tipo_de(texto, tipo):
    if tipo:
        return tipo if tipo in TIPOS else None
    motivo = crew.module("crew_chefes_portao").MOTIVOS.match(ASSINATURA.sub("", texto, count=1))
    return DOS_MOTIVOS[motivo.group().strip()] if motivo else None


def exposto(texto):
    return bool(EXPOSTO.search(NEGADO.sub(" ", " ".join(texto.split()))))


def falha_de_post(texto):
    return bool(FALHA_DE_POST.search(SEM_QUEBRA.sub(" ", " ".join(texto.split()))))


def com_sinal(texto):
    dito = NEGADO.sub(" ", " ".join(texto.split()))
    return bool(SINAL.search(dito) or PEDIDO_AO_CHIEF.search(dito))


def vence_na_espera(texto):
    relogio = crew.datetime.datetime.fromtimestamp(crew.time.time())
    minuto = relogio.hour * 60 + relogio.minute
    return any((int(h) * 60 + int(m) - minuto) % 1440 <= COBRAR_MINUTOS for h, m in PRAZO.findall(texto))


def nao_espera(texto):
    return bool(NAO_ESPERA.search(texto)) or exposto(texto) or falha_de_post(texto) or vence_na_espera(texto)


def classificar(texto, tipo, opcoes):
    lido = opcoes.get("inteiro") or texto
    if opcoes.get("urgente") or nao_espera(lido):
        return "risco"
    achado = tipo_de(texto, tipo)
    if achado in (None, "resultado") and opcoes.get("sinais") and com_sinal(lido):
        return "sinal"
    return achado


def frente_de(quem):
    frentes = config().get("frentes", {})
    if quem in frentes:
        return quem
    prefixos = [
        (len(prefixo), frente) for frente, lista in frentes.items() for prefixo in lista if quem.startswith(prefixo)
    ]
    return max(prefixos)[1] if prefixos else config().get("padrao")


def chave(tipo, texto, assunto):
    dito = " ".join(texto.casefold().split())
    if assunto and tipo != "risco":
        dito = "%s | %s" % (assunto.casefold(), dito)
    return "%s %s" % (tipo, dito)


def historia():
    caminho = arquivo("filtro.jsonl")
    return crew.jsonl_entries(caminho, crew.jsonl_lines(caminho))[0][-2000:]


def anotar(linha):
    os.makedirs(arquivo(""), exist_ok=True)
    with open(arquivo("filtro.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def recusa(pedido, antes):
    frente, tipo, assunto_chave, agora = (pedido[campo] for campo in ("frente", "tipo", "chave", "t"))
    if not tipo:
        return "sem tipo"
    janela = RISCO_REPETIDO_MINUTOS * 60 if tipo == "risco" else REPETIDA_HORAS * 3600
    if any(h["passou"] and h["chave"] == assunto_chave and agora - h["t"] < janela for h in antes):
        return "repetida"
    teto = config().get("teto_hora", TETO_HORA)
    if (
        tipo != "risco"
        and sum(
            h["passou"] and h["tipo"] not in (None, "risco", "dono") and h["frente"] == frente and agora - h["t"] < 3600
            for h in antes
        )
        >= teto
    ):
        return "teto da hora"
    return None


def registrar(quem, texto):
    os.makedirs(arquivo(""), exist_ok=True)
    hora = crew.datetime.datetime.fromtimestamp(crew.time.time()).strftime("%d/%m %H:%M")
    with open(arquivo("%s.frente.md" % re.sub(r"[^A-Za-z0-9_-]", "_", quem)), "a", encoding="utf-8") as f:
        f.write("- [%s, %s] %s\n" % (quem, hora, " ".join(texto.split())))


def levar_a_frente(quem, frente, texto):
    if not frente or frente == quem:
        return None
    try:
        crew.module("crew_chefes").entregar_ao_colega(quem, frente, texto)
    except (Fail, OSError, ValueError, KeyError) as e:
        falhou(dict(ok=False, step="filtro", error="%s não recebeu: %s" % (frente, getattr(e, "error", e))))
        return None
    return frente


def fala_do_dono(linha):
    try:
        with crew.module("crew_fila").trancar(arquivo("filtro.jsonl"), "filtro", "o filtro está trancado"):
            agora, assunto_chave = crew.time.time(), chave("dono", re.sub(r"\([a-z]-[0-9a-f]+\)", "", linha), None)
            ultima = next((h for h in reversed(historia()) if h["tipo"] == "dono" and h["passou"]), None)
            repetida = (
                bool(ultima) and ultima["chave"] == assunto_chave and agora - ultima["t"] < FALA_COLADA_MINUTOS * 60
            )
            anotar(
                dict(
                    t=agora,
                    quem="pagina",
                    frente=None,
                    tipo="dono",
                    chave=assunto_chave,
                    passou=not repetida,
                    motivo="repetida" if repetida else None,
                    texto=linha[:1500],
                )
            )
    except (Fail, OSError, ValueError, KeyError) as e:
        falhou(dict(ok=False, step="filtro", error=str(getattr(e, "error", e))))
        return True
    return not repetida


def da_pagina(linha):
    if not linha.startswith(DA_PAGINA) or not ligado():
        return True
    resto = DO_ROBO.sub("", linha)
    if resto != linha and not SO_MOLDURA.sub("", resto):
        anotar(
            dict(
                t=crew.time.time(),
                quem="pagina",
                frente=None,
                tipo=None,
                chave=None,
                passou=False,
                motivo="robô",
                texto=linha[:1500],
            )
        )
        return False
    if SO_NO_TERMINAL in resto:
        return fala_do_dono(linha)
    respondeu = resto.startswith(NOVO_NA_PAGINA) and "», ele respondeu:" in resto
    if resto.startswith(ROTINA_DA_PAGINA) and not respondeu:
        return not filtrar("pagina", linha)
    return fala_do_dono(linha)


def filtrar(quem, texto, tipo=None, **opcoes):
    assunto, repassar = opcoes.get("assunto"), opcoes.get("repassar", True)
    if not ligado():
        return None
    try:
        with crew.module("crew_fila").trancar(arquivo("filtro.jsonl"), "filtro", "o filtro está trancado"):
            frente, agora = frente_de(quem) or quem, crew.time.time()
            achado = classificar(texto, tipo, opcoes)
            assunto_chave = chave(achado, texto, assunto)
            antes = historia()
            motivo = recusa(dict(frente=frente, tipo=achado, chave=assunto_chave, t=agora), antes)
            if motivo:
                registrar(quem, texto)
            entregue = any(
                h.get("para") and h["chave"] == assunto_chave and agora - h["t"] < REPETIDA_HORAS * 3600 for h in antes
            )
            deve = motivo and repassar and motivo != "repetida" and not entregue and frente != quem
            para = levar_a_frente(quem, frente, texto) if deve else None
            if deve and frente and not para and not (motivo == "teto da hora" and achado in COBRAR):
                motivo = None
            anotar(
                dict(
                    t=agora,
                    quem=quem,
                    frente=frente,
                    tipo=achado,
                    chave=assunto_chave,
                    passou=not motivo,
                    motivo=motivo,
                    para=para,
                    texto=texto,
                )
            )
    except (Fail, OSError, ValueError, KeyError) as e:
        falhou(dict(ok=False, step="filtro", error=str(getattr(e, "error", e))))
        return None
    if not motivo:
        return None
    return dict(motivo=motivo, para=para)


def dos_avisos(caixa, itens):
    if caixa != crew.module("crew_chefes").SUPERIOR or not ligado() or os.environ.get(crew.module("crew_vigia").ENSAIO):
        return itens
    rotina = crew.module("crew_rotina")
    calados = rotina.CALADOS - rotina.DA_FRENTE
    sobem = []
    for item in itens:
        if not isinstance(item, dict):
            item_texto, tipo, quem, acao = item, None, "vigia", True
        else:
            item_texto, tipo, quem, acao = (
                item["texto"],
                DOS_AVISOS.get(item["kind"]),
                item.get("worker") or "vigia",
                item["kind"] not in calados,
            )
            if quem == crew.module("crew_chefes").SUPERIOR and item["kind"] == "decision_needed":
                tipo, acao = None, False
            if item["kind"] == "question_for_chief" and quem in config().get("frentes", {}):
                tipo = "decisao"
        pergunta = isinstance(item, dict) and item["kind"] == "question_for_chief"
        inteiro = pergunta and crew.decisions().get("".join(item.get("pedido") or []), {}).get("question")
        opcoes = dict(repassar=acao, sinais=pergunta, inteiro=inteiro and "%s %s" % (item_texto, inteiro))
        if not filtrar(quem, item_texto, tipo, **opcoes):
            sobem.append(item)
    return sobem


def cobrar(agora_mesmo=False):
    try:
        soltar_presas(agora_mesmo)
    except (Fail, OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return str(getattr(e, "error", e))
    return ""


def soltar_presas(agora_mesmo):
    if not ligado():
        return
    antes, agora, onde = historia(), crew.time.time(), arquivo("filtro.jsonl")
    cobradas = {t for h in antes for t in h.get("cobra") or []} | {t for caminho, t in JA_COBRADAS if caminho == onde}
    presas = [h for h in antes if h["motivo"] == "teto da hora" and h["tipo"] in COBRAR and h["t"] not in cobradas]
    if not presas or (not agora_mesmo and agora - min(h["t"] for h in presas) < COBRAR_MINUTOS * 60):
        return
    chefes = crew.module("crew_chefes")
    chefes.escrever(
        chefes.SUPERIOR,
        "[time] %d aviso(s) juntado(s) em um lote: %s"
        % (len(presas), " || ".join("%s: %s" % (h["quem"], " ".join(h["texto"].split())) for h in presas)),
    )
    JA_COBRADAS.update((onde, h["t"]) for h in presas)
    try:
        anotar(
            dict(
                t=agora,
                quem="filtro",
                frente=None,
                tipo="cobranca",
                chave="",
                passou=False,
                motivo="cobranca",
                cobra=[h["t"] for h in presas],
                texto="",
            )
        )
    except OSError as e:
        falhou(dict(ok=False, step="filtro", error=str(e)))
