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


def recibo():
    return crew.module("crew_recibo")


def marca(pendente):
    return recibo().marca(pendente["id"])


def marcar(meta, texto):
    registro = registro_de(meta)
    if not registro.get("pendente"):
        return texto
    registro["pendente"]["enviada"] = True
    auto().gravar(meta, registro)
    return "%s (%s)" % (texto, marca(registro["pendente"]))


def causa_da_volta(meta, vista):
    registro = registro_de(meta)
    if registro.get("pendente") and vista in (None, PI_MORREU):
        return registro["causa"]
    return vista


def conversa(meta):
    retomada = crew.module("crew_retomada")
    caminho = retomada.arquivo_da_conversa(meta, retomada.conversa_de(meta))
    linhas = crew.module("crew_sessao").linhas_de(caminho) if caminho else []
    return [recibo().entrada_de(linha) for linha in linhas]


def chegou(entradas, pendente):
    return any(marca(pendente) in json.dumps(recibo().chegou(entrada)) for entrada in entradas)


def tem_resposta(entradas):
    return any((entrada.get("message") or {}).get("role") == "assistant" for entrada in entradas)


def depois_da_tentativa(visto, pendente):
    quando = auto().epoca(visto.get("at"))
    return quando is not None and quando >= pendente["em"]


def voltou_a_trabalhar(visto, pendente):
    return auto().saudavel(visto) and depois_da_tentativa(visto, pendente)


def parou_de_novo(visto, pendente):
    return crew.module("crew_causa").da_parada(visto) in auto().CAUSAS and depois_da_tentativa(visto, pendente)


def interrompido(visto):
    return (visto.get("outcome") or {}).get("type") == "aborted"


def sem_recibo(visto, pendente, entradas):
    if interrompido(visto):
        return "esperar"
    vista = crew.module("crew_causa").da_parada(visto)
    if vista is None and visto.get("state") == "working":
        return "esperar"
    if vista not in (None, PI_MORREU) + auto().CAUSAS:
        return "esperar"
    return "ambigua" if pendente["enviada"] and not tem_resposta(entradas) else "repetir"


def conferir(meta, visto, registro):
    pendente = registro.get("pendente")
    if not pendente:
        return "livre"
    entradas = conversa(meta)
    if chegou(entradas, pendente) or parou_de_novo(visto, pendente):
        del registro["pendente"]
        auto().gravar(meta, registro)
        return "livre"
    if voltou_a_trabalhar(visto, pendente):
        auto().esquecer(meta)
        return "esperar"
    return sem_recibo(visto, pendente, entradas)
