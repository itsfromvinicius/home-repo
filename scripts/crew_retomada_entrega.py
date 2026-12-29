import re
import secrets

crew = None

PI_MORREU = "Pi saiu"


def auto():
    return crew.module("crew_retomada_auto")


def registro_de(meta):
    return crew.file_state(auto().arquivo(meta))


def abrir(registro):
    registro.setdefault("pendente", dict(id=secrets.token_hex(16), enviada=False, em=crew.time.time()))


def recibo():
    return crew.module("crew_recibo")


def marca(pendente):
    return recibo().marca(pendente["id"])


def marcar(meta, texto):
    registro = registro_de(meta)
    if not registro.get("pendente"):
        return texto
    registro["pendente"].update(enviada=True, inicio=len(conversa(meta)))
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
    return [recibo().entrada_de(linha) for linha in linhas if linha]


def chegou(entradas, pendente):
    if "inicio" not in pendente:
        return False
    padrao = re.compile(r"\b" + re.escape(marca(pendente)) + r"\b")
    for entrada in entradas[pendente["inicio"] :]:
        conteudo = recibo().chegou(entrada)
        if isinstance(conteudo, str) and padrao.search(conteudo):
            return True
        if isinstance(conteudo, list) and any(
            isinstance(item, dict) and item.get("type") == "text" and padrao.search(str(item.get("text", "")))
            for item in conteudo
        ):
            return True
    return False


def depois_da_tentativa(visto, pendente):
    quando = auto().epoca(visto.get("at"))
    return quando is not None and quando >= pendente["em"]


def voltou_a_trabalhar(visto, pendente):
    return auto().saudavel(visto) and depois_da_tentativa(visto, pendente)


def parou_de_novo(visto, pendente):
    return crew.module("crew_causa").da_parada(visto) in auto().CAUSAS and depois_da_tentativa(visto, pendente)


def cancelado(visto, pendente):
    if visto.get("state") == "gone" and not pendente["enviada"]:
        return True
    return (visto.get("outcome") or {}).get("type") == "aborted"


def sem_recibo(visto, pendente):
    vista = crew.module("crew_causa").da_parada(visto)
    if vista is None and visto.get("state") == "working":
        return "esperar"
    if vista not in (None, PI_MORREU) + auto().CAUSAS:
        return "esperar"
    return "ambigua" if pendente["enviada"] else "repetir"


def conferir(meta, visto, registro):
    pendente = registro.get("pendente")
    if not pendente:
        return "livre"
    if cancelado(visto, pendente) or chegou(conversa(meta), pendente) or parou_de_novo(visto, pendente):
        del registro["pendente"]
        auto().gravar(meta, registro)
        return "livre"
    if voltou_a_trabalhar(visto, pendente):
        auto().esquecer(meta)
        return "esperar"
    return sem_recibo(visto, pendente)
