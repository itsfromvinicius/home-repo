import glob
import json
import os

Fail = None
crew = None

FUSO_HORAS = -3
INTERVALO_MINUTOS = 30
PRECOS = (("opus", 5, 25), ("fable", 5, 25), ("sonnet", 3, 15), ("haiku", 1, 5))
JA_ALERTADOS = set()


def filtro():
    return crew.module("crew_filtro")


def pasta_das_sessoes():
    nome = "--%s--" % crew.ROOT.strip("/").replace("/", "-")
    return os.path.join(os.path.expanduser("~"), ".local", "share", "crew", "pi-agent", "sessions", nome)


def hora_do_dono(quando):
    fuso = crew.datetime.timezone(crew.datetime.timedelta(hours=FUSO_HORAS))
    return crew.datetime.datetime.fromtimestamp(quando, fuso)


def tokens_observados(uso):
    chaves = ("input", "cacheRead", "cacheWrite", "output")
    if not isinstance(uso, dict) or not any(chave in uso for chave in chaves):
        return None
    valores = [uso.get(chave, 0) for chave in chaves]
    return valores if all(isinstance(valor, (int, float)) for valor in valores) else None


def preco_conhecido(modelo):
    return next(((entra, sai) for nome, entra, sai in PRECOS if nome in str(modelo)), None)


def peso(valores, preco):
    if valores is None or preco is None:
        return None
    (novos, lidos, gravados, gerados), (entra, sai) = valores, preco
    return ((novos + lidos * 0.1 + gravados * 1.25) * entra + gerados * sai) / 1e6


def turnos_de_aviso(linhas):
    por_aviso = False
    for linha in linhas:
        try:
            d = json.loads(linha)
            mensagem = d.get("message") or {}
            if d.get("type") == "custom_message":
                por_aviso = True
            elif mensagem.get("role") == "user":
                por_aviso = False
            elif por_aviso and mensagem.get("role") == "assistant":
                valores = tokens_observados(mensagem.get("usage"))
                preco = preco_conhecido(mensagem.get("model"))
                tokens = None if valores is None else sum(valores)
                yield d["timestamp"], tokens, preco is not None, peso(valores, preco)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue


def dia_do_turno(marca, gasto):
    try:
        quando = crew.datetime.datetime.fromisoformat(marca.replace("Z", "+00:00")).timestamp()
        return hora_do_dono(quando).strftime("%Y-%m-%d")
    except (ValueError, TypeError, AttributeError, OverflowError):
        if gasto:
            raise
        return None


def somar(caminho, dias, turnos):
    with open(caminho, encoding="utf-8", errors="replace") as f:
        for marca, tokens, tem_preco, gasto in turnos_de_aviso(f):
            dia = dia_do_turno(marca, gasto)
            if dia is None:
                continue
            turnos.append((dia, tokens, tem_preco))
            if gasto:
                dias[dia] = dias.get(dia, 0) + gasto


def observar(turnos, desde):
    semana = [(tokens, tem_preco) for dia, tokens, tem_preco in turnos if dia >= desde]
    conhecidos = [tokens for tokens, _ in semana if tokens is not None]
    return dict(
        turnos=len(semana),
        tokens=sum(conhecidos) if conhecidos or not semana else None,
        sem_tokens=len(semana) - len(conhecidos),
        sem_preco=sum(not tem_preco for _, tem_preco in semana),
    )


def calcular(config, agora):
    dias, turnos = {}, []
    for caminho in glob.glob(os.path.join(config.get("sessoes") or pasta_das_sessoes(), "*_chief.jsonl")):
        if os.path.getmtime(caminho) > agora - 8 * 86400:
            somar(caminho, dias, turnos)
    hoje = hora_do_dono(agora)
    desde = (hoje - crew.datetime.timedelta(days=6)).strftime("%Y-%m-%d")
    semana = {dia: usd for dia, usd in sorted(dias.items()) if dia >= desde}
    semanal = config["quota_semanal_usd"]
    ritmo = 0
    if semana:
        primeiro = crew.datetime.date.fromisoformat(min(semana))
        cobertos = max(1, (hoje.date() - primeiro).days + (hoje.hour * 60 + hoje.minute) / 1440)
        ritmo = sum(semana.values()) / cobertos * 7 / semanal * 100
    return dict(
        em=hoje.isoformat(timespec="minutes"),
        meta_pct=config.get("meta_pct", 3),
        ritmo_pct=round(ritmo, 2),
        dias=[dict(dia=dia, usd=round(usd, 2), pct=round(usd / semanal * 100, 2)) for dia, usd in semana.items()],
        observado=observar(turnos, desde),
    )


def alertar(config, medida):
    texto = "[time] avisos ao chief no ritmo de %.1f%% da cota semanal (meta %s%%). Ver crew.py avisos medir." % (
        medida["ritmo_pct"],
        medida["meta_pct"],
    )
    try:
        crew.module("crew_chefes").entregar_ao_colega("medidor", config["padrao"], texto)
    except (Fail, OSError, ValueError, KeyError) as e:
        filtro().falhou(dict(ok=False, step="medidor", error=str(getattr(e, "error", e))))
        return False
    return True


def rodada(forcar=False):
    try:
        return medir(forcar)
    except (Fail, OSError, ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError, OverflowError) as e:
        filtro().falhou(dict(ok=False, step="medidor", error=str(getattr(e, "error", e))))
        return None


def medir(forcar):
    ligado = filtro().config()
    config = ligado or crew.load("avisos.json")
    caminho, agora = filtro().arquivo("medidor.json"), crew.time.time()
    antes = crew.file_state(caminho)
    if not forcar and agora - antes.get("t", 0) < INTERVALO_MINUTOS * 60:
        return None
    medida = dict(calcular(config, agora), t=agora, alertado=antes.get("alertado"))
    hoje = medida["em"][:10]
    if (caminho, hoje) in JA_ALERTADOS:
        medida["alertado"] = hoje
    if ligado and medida["ritmo_pct"] > medida["meta_pct"] and medida["alertado"] != hoje and alertar(config, medida):
        JA_ALERTADOS.add((caminho, hoje))
        medida["alertado"] = hoje
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    crew.write_text(caminho, json.dumps(medida))
    return medida


def ligar():
    caminho = filtro().arquivo("filtro.json")
    if not os.path.exists(caminho):
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        crew.write_text(caminho, json.dumps(crew.load("avisos.json"), ensure_ascii=False))
    return dict(ok=True, ligado=True, voltar="crew.py avisos voltar")


def voltar():
    caminho = filtro().arquivo("filtro.json")
    if not os.path.exists(caminho):
        return dict(ok=True, ligado=False, ja_estava=True)
    erro = filtro().cobrar(agora_mesmo=True)
    if erro:
        filtro().falhou(dict(ok=False, step="avisos", error=erro))
    os.replace(caminho, caminho + ".desligado")
    return dict(ok=True, ligado=False, ligar="crew.py avisos ligar")


def comando(a):
    if a.acao == "medir":
        return dict(ok=True, medida=rodada(forcar=True))
    return ligar() if a.acao == "ligar" else voltar()


def registrar(sub):
    s = sub.add_parser(
        "avisos",
        help="o filtro do que sobe ao chief geral: ligar, voltar (um comando, tudo sobe como antes) e medir a parte da cota",
    )
    s.add_argument("acao", choices=("ligar", "voltar", "medir"))
    s.set_defaults(fn=comando)
