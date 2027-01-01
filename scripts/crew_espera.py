import json
import os
import re

Fail = None
crew = None

PRAZO_MINUTOS = 30
FOLGA_DO_NASCIMENTO = 5
NA_TELA = re.compile(r"\bcrew\.py[\"']?\s+(pesado|leve)\b")
AGRADECE = r"(?:(?:muito )?obrigad[oa]|valeu|thanks|thank you(?: very much)?|(?:relatorio )?recebido)"
ELOGIO = r"(?:otimo|excelente|bom)"
CORTESIA = (
    rf"(?:ok|certo|beleza|perfeito|show|{ELOGIO} trabalho"
    rf"|pel[oa] (?:{ELOGIO} )?(?:relatorio|trabalho|aviso|ajuda)|por avisar)"
)
SEM_PEDIDO = re.compile(rf"(?:{CORTESIA} )*{AGRADECE}(?: (?:{CORTESIA}|{AGRADECE}))*")


def arquivo():
    return os.path.join(crew.STATE, "_espera_pesada.json")


def processo(pid):
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            campos = f.read().rpartition(")")[2].split()
        with open("/proc/stat", encoding="utf-8") as f:
            ligada_em = next(int(linha.split()[1]) for linha in f if linha.startswith("btime "))
    except (OSError, StopIteration):
        return None
    if campos[0] in "ZX":
        return None
    return ligada_em + int(campos[19]) / os.sysconf("SC_CLK_TCK"), int(campos[1])


def dono_vivo(ficha):
    visto = processo(ficha["pid"])
    return bool(visto) and visto[0] <= ficha["em"] + FOLGA_DO_NASCIMENTO


def situacao():
    pasta = crew.module("crew_pesado").pasta()
    vistas = []
    for nome in sorted(os.listdir(pasta)) if os.path.isdir(pasta) else []:
        if not nome.endswith(".json") or nome.endswith("-vez.json") or nome == "vez.json":
            continue
        ficha = crew.file_state(os.path.join(pasta, nome))
        if "pid" not in ficha:
            continue
        if not dono_vivo(ficha):
            onde = "orfa"
        else:
            onde = "roda" if ficha["estado"] == "roda" else "espera"
        vistas.append(dict(ficha, situacao=onde))
    return vistas


def descende(pid, ancestral):
    vistos = set()
    while pid not in vistos:
        if pid == ancestral:
            return True
        vistos.add(pid)
        visto = processo(pid)
        if not visto:
            return False
        pid = visto[1]
    return False


def avise_vale(ficha, meta):
    if ficha.get("worker") != meta["name"] or ficha.get("started") != meta["started"] or ficha.get("desfecho"):
        return False
    if crew.minutes_since(ficha["em"]) > ficha["limite"]:
        return False
    vivo = crew.module("crew_avise").vivo
    return all(ficha.get(quem) and vivo(ficha[quem]) for quem in ("vigilante", "filho"))


def retomadas(meta):
    return [ficha for ficha in crew.module("crew_avise").fichas() if avise_vale(ficha, meta)]


def retomadas_que_calam(meta):
    teto = crew.module("crew_avise").LIMITE_MINUTOS
    return [ficha for ficha in retomadas(meta) if crew.minutes_since(ficha["em"]) <= teto]


def aguardando(meta, tela=None):
    if meta.get("host") or meta.get("error"):
        return None
    na_tela = tela is not None and bool(NA_TELA.search(crew.module("crew_alarmes").comando_rodando(tela)))
    avisos = retomadas(meta) if tela is None else []
    for ficha in situacao():
        if ficha["worker"] != meta["name"] or ficha["situacao"] == "orfa":
            continue
        if na_tela or any(descende(ficha["pid"], aviso["filho"]["pid"]) for aviso in avisos):
            return ficha
    return None


def com_o_avise(meta, snap, veredito):
    if meta.get("host") or meta.get("error") or snap["cause"] or snap["not_pi"]:
        return veredito
    if any(ficha["worker"] == meta["name"] for ficha in situacao()) or not retomadas_que_calam(meta):
        return veredito
    if any(d.get("worker") == meta["name"] and d.get("status") == "open" for d in crew.decisions().values()):
        return veredito
    return dict(veredito, stalled=False, no_avise=True)


def segura_o_codigo(meta, agora):
    ficha = aguardando(meta)
    if not ficha:
        return False
    return ficha["situacao"] == "espera" or agora - ficha["comeco"] <= PRAZO_MINUTOS * 60


def com_a_fila(snap, ficha, veredito, prazo):
    if not ficha or snap["cause"] or snap["not_pi"]:
        return veredito
    if ficha["situacao"] == "espera":
        return dict(veredito, stalled=False, na_fila=True)
    rodando = int((crew.time.time() - ficha["comeco"]) // 60)
    recente = rodando <= prazo
    return dict(
        veredito,
        stalled=veredito["stalled"] and not recente,
        na_fila=recente,
        rodando_ha=rodando,
        sem_avanco=min(veredito["sem_avanco"], rodando),
    )


def pede_trabalho(recado):
    texto = str(recado.get("message") or "")
    if recado.get("revisa") or recado.get("liberada") or "?" in texto:
        return True
    return not SEM_PEDIDO.fullmatch(crew.module("crew_intencoes").norma(texto))


def relatorio_antigo(meta):
    ditas = [
        e["at"]
        for e in crew.read_events()
        if e and e["kind"] == "told" and e["worker"] == meta["name"] and pede_trabalho(e)
    ]
    if not ditas or not os.path.exists(meta["report"]) or retomadas_que_calam(meta):
        return False
    ordem = crew.datetime.datetime.fromisoformat(ditas[-1]).timestamp()
    return ordem > os.path.getmtime(meta["report"]) and crew.minutes_since(ditas[-1]) > PRAZO_MINUTOS


def detalhe(nome, snap):
    partes = []
    if "sem_avanco" in snap:
        partes.append("último avanço há %d min" % snap["sem_avanco"])
    if "rodando_ha" in snap:
        partes.append("rodada pesada rodando há %d min" % snap["rodando_ha"])
    if snap.get("relatorio_antigo"):
        partes.append("o relatório que existe é anterior à última ordem")
    if any(ficha["worker"] == nome and ficha["situacao"] == "orfa" for ficha in situacao()):
        partes.append("a reserva dele na fila pesada ficou órfã")
    return "".join("; " + parte for parte in partes)


def segura_vaga(ficha):
    if ficha["estado"] != "roda":
        return False
    return ficha["situacao"] == "roda" or bool(ficha.get("filho") and crew.module("crew_pesado").vivo(ficha["filho"]))


def exigencias(esperando):
    pesado, leve = crew.module("crew_pesado"), crew.module("crew_leve")
    pesadas = [ficha for ficha in esperando if not ficha.get("leve")]
    if not pesadas:
        return (leve.FOLGA_MIB + leve.TETO_MIB) / 1024, 1
    padrao = int(os.environ.get("CREW_PESADO_MAX") or pesado.MAXIMO)
    piso = float(os.environ.get("CREW_PESADO_MEM_GIB") or pesado.MEMORIA_GIB)
    return piso, min(pesadas, key=pesado.ordem).get("limite", padrao)


def causa(esperando, seguram):
    pesado = crew.module("crew_pesado")
    piso, limite = exigencias(esperando)
    if pesado.memoria_livre_gib() < piso:
        return "memória abaixo do piso"
    if crew.module("crew_coletas").em_andamento():
        return "coleta ou post em andamento"
    if not pesado.cabe([ficha for ficha in seguram if ficha["situacao"] == "roda"], limite):
        return "sem vaga"
    if not pesado.cabe(seguram, limite):
        return "reserva órfã segura a vaga"
    return "há vaga e memória, e a fila não anda"


def avisar_espera(estado, esperando, seguram):
    desde = max(min(ficha["em"] for ficha in esperando), estado["avanco"])
    minutos = int((crew.time.time() - desde) // 60)
    if minutos < PRAZO_MINUTOS:
        return
    motivo = causa(esperando, seguram)
    if motivo in estado["avisadas"]:
        return
    donos = [ficha["worker"] for ficha in sorted(esperando, key=lambda ficha: ficha["em"])]
    texto = "fila pesada sem avanço há %d min (%s): %d %s, de %s" % (
        minutos,
        motivo,
        len(donos),
        "espera" if len(donos) == 1 else "esperas",
        ", ".join(dict.fromkeys(donos)),
    )
    crew.emit("espera_pesada", donos[0], causa=motivo, texto=texto)
    estado["avisadas"].append(motivo)


def ultimo_avanco(rodando):
    comecos = [ficha["comeco"] for ficha in rodando]
    fins = [
        crew.datetime.datetime.fromisoformat(e["at"]).timestamp()
        for e in crew.read_events()
        if e and e["kind"] == "pesado" and not e.get("maquina")
    ]
    return max(comecos + fins, default=0)


def rodada():
    fichas = situacao()
    esperando = [ficha for ficha in fichas if ficha["situacao"] == "espera"]
    if not esperando:
        if os.path.exists(arquivo()):
            os.remove(arquivo())
        return
    rodando = [ficha for ficha in fichas if ficha["situacao"] == "roda"]
    estado = crew.file_state(arquivo()) or dict(avanco=0, avisadas=[])
    antes = json.dumps(estado, sort_keys=True)
    avanco = ultimo_avanco(rodando)
    if avanco > estado["avanco"]:
        estado = dict(avanco=avanco, avisadas=[])
    avisar_espera(estado, esperando, [ficha for ficha in fichas if segura_vaga(ficha)])
    if json.dumps(estado, sort_keys=True) != antes:
        crew.write_text(arquivo(), json.dumps(estado))
