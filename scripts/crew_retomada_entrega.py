import json
import secrets

crew = None

PI_MORREU = "Pi saiu"


def auto():
    return crew.module("crew_retomada_auto")


def registro_de(meta):
    return crew.file_state(auto().arquivo(meta))


def abrir(registro):
    registro.setdefault("pendente", dict(id=secrets.token_hex(4), enviada=False, em=crew.time.time()))


def marca(pendente):
    return "[entrega %s]" % pendente["id"]


def marcar(meta, texto):
    registro = registro_de(meta)
    if not registro.get("pendente"):
        return texto
    registro["pendente"]["enviada"] = True
    auto().gravar(meta, registro)
    return "%s %s" % (texto, marca(registro["pendente"]))


def causa_da_volta(meta, vista):
    registro = registro_de(meta)
    if registro.get("pendente") and vista in (None, PI_MORREU):
        return registro["causa"]
    return vista


def conversa(meta):
    retomada = crew.module("crew_retomada")
    caminho = retomada.arquivo_da_conversa(meta, retomada.conversa_de(meta))
    linhas = crew.module("crew_sessao").linhas_de(caminho) if caminho else []
    eventos = (crew.module("crew_sessao").decodificar(linha) for linha in linhas)
    return [evento.get("message") or {} for evento in eventos]


def chegou(mensagens, pendente):
    return any(m.get("role") == "user" and marca(pendente) in json.dumps(m.get("content")) for m in mensagens)


def depois_da_tentativa(visto, pendente):
    quando = auto().epoca(visto.get("at"))
    return quando is not None and quando >= pendente["em"]


def voltou_a_trabalhar(visto, pendente):
    return auto().saudavel(visto) and depois_da_tentativa(visto, pendente)


def parou_de_novo(visto, pendente):
    return crew.module("crew_causa").da_parada(visto) in auto().CAUSAS and depois_da_tentativa(visto, pendente)


def interrompido(visto):
    return (visto.get("outcome") or {}).get("type") == "aborted"


def sem_recibo(visto, pendente, mensagens):
    if interrompido(visto):
        return "esperar"
    vista = crew.module("crew_causa").da_parada(visto)
    if vista is None and visto.get("state") == "working":
        return "esperar"
    if vista not in (None, PI_MORREU) + auto().CAUSAS:
        return "esperar"
    ha_historico = any(m.get("role") == "assistant" for m in mensagens)
    return "ambigua" if pendente["enviada"] and not ha_historico else "repetir"


def conferir(meta, visto, registro):
    pendente = registro.get("pendente")
    if not pendente:
        return "livre"
    mensagens = conversa(meta)
    if chegou(mensagens, pendente) or parou_de_novo(visto, pendente):
        del registro["pendente"]
        auto().gravar(meta, registro)
        return "livre"
    if voltou_a_trabalhar(visto, pendente):
        auto().esquecer(meta)
        return "esperar"
    return sem_recibo(visto, pendente, mensagens)
