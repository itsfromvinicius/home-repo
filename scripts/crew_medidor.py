import glob
import json
import os
import sys

Fail = None
crew = None

FUSO_HORAS = -3
INTERVALO_MINUTOS = 30
PRECOS = (("opus", 5, 25), ("fable", 5, 25), ("sonnet", 3, 15), ("haiku", 1, 5))


def filtro():
    return crew.module("crew_filtro")


def pasta_das_sessoes():
    nome = "--%s--" % crew.ROOT.strip("/").replace("/", "-")
    return os.path.join(os.path.expanduser("~"), ".local", "share", "crew", "pi-agent", "sessions", nome)


def hora_do_dono(quando):
    fuso = crew.datetime.timezone(crew.datetime.timedelta(hours=FUSO_HORAS))
    return crew.datetime.datetime.fromtimestamp(quando, fuso)


def peso(mensagem):
    uso, modelo = mensagem.get("usage") or {}, mensagem.get("model") or ""
    preco = next(((entra, sai) for nome, entra, sai in PRECOS if nome in modelo), None)
    if not preco:
        return 0
    entra, sai = preco
    return (
        (uso.get("input", 0) + uso.get("cacheRead", 0) * 0.1 + uso.get("cacheWrite", 0) * 1.25) * entra
        + uso.get("output", 0) * sai
    ) / 1e6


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
            elif por_aviso and mensagem.get("role") == "assistant" and peso(mensagem):
                yield d["timestamp"], peso(mensagem)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue


def somar(caminho, dias):
    with open(caminho, encoding="utf-8", errors="replace") as f:
        for marca, gasto in turnos_de_aviso(f):
            quando = crew.datetime.datetime.fromisoformat(marca.replace("Z", "+00:00")).timestamp()
            dia = hora_do_dono(quando).strftime("%Y-%m-%d")
            dias[dia] = dias.get(dia, 0) + gasto


def calcular(config, agora):
    dias = {}
    for caminho in glob.glob(os.path.join(config.get("sessoes") or pasta_das_sessoes(), "*_chief.jsonl")):
        if os.path.getmtime(caminho) > agora - 8 * 86400:
            somar(caminho, dias)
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
    except (Fail, OSError, ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError) as e:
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
    if (
        ligado
        and medida["ritmo_pct"] > medida["meta_pct"]
        and medida["alertado"] != medida["em"][:10]
        and alertar(config, medida)
    ):
        medida["alertado"] = medida["em"][:10]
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
    try:
        filtro().cobrar(agora_mesmo=True)
    except (Fail, OSError, ValueError, KeyError) as e:
        sys.stderr.write(json.dumps(dict(ok=False, step="avisos", error=str(getattr(e, "error", e)))) + "\n")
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
