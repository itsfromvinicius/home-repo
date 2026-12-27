import datetime
import json

TOKENS = (("entrada", "input"), ("saida", "output"), ("cache_lido", "cacheRead"), ("cache_escrito", "cacheWrite"))
DO_TURNO = ("user", "assistant", "toolResult")


def instante(texto):
    try:
        return datetime.datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None


def entrada_json(linha):
    try:
        entrada = json.loads(linha.decode("utf-8"))
    except ValueError:
        return None
    return entrada if isinstance(entrada, dict) else None


def entradas_de(caminho):
    try:
        with open(caminho, "rb") as f:
            linhas = [entrada_json(linha) for linha in f]
    except OSError:
        return [], False
    return [e for e in linhas if e is not None], None not in linhas


def papel_de(entrada):
    mensagem = entrada.get("message") if entrada.get("type") == "message" else None
    return mensagem.get("role") if isinstance(mensagem, dict) else None


def somar_tokens(medida, mensagem):
    uso = mensagem.get("usage") if isinstance(mensagem.get("usage"), dict) else {}
    for nome, campo in TOKENS:
        medida[nome] += int(uso.get(campo) or 0)


class Relogio:
    def __init__(self):
        self.comeco = self.ultimo = None
        self.segundos = 0.0

    def fechar(self):
        if self.comeco and self.ultimo:
            self.segundos += max(0.0, (self.ultimo - self.comeco).total_seconds())
        self.comeco = self.ultimo = None

    def ver(self, papel, quando):
        if papel == "user":
            self.fechar()
            self.comeco = quando
        self.ultimo = quando if self.comeco else None


def anotar(medida, relogio, entrada):
    quando, papel = instante(entrada.get("timestamp")), papel_de(entrada)
    if entrada.get("type") == "compaction":
        medida["compactacoes"].append(dict(em=entrada.get("timestamp"), tokensBefore=entrada.get("tokensBefore")))
    elif papel == "user":
        medida["turnos"] += 1
    elif papel == "assistant":
        somar_tokens(medida, entrada["message"])
    if quando and (papel in DO_TURNO or entrada.get("type") == "compaction"):
        relogio.ver(papel, quando)
        medida["inicio"] = medida["inicio"] or entrada["timestamp"]
        medida["fim"] = entrada["timestamp"]


def conferir_marca(e, pendentes, fim):
    dados = e.get("data")
    if not isinstance(dados, dict) or dados.get("maquina") not in ("pc", "mac", "vps"):
        return None
    ident = dados.get("resposta")
    quando = instante(e.get("timestamp"))
    if not isinstance(ident, str) or ident not in pendentes or not quando or not quando.tzinfo:
        return None
    return dados["maquina"] if pendentes.pop(ident) <= quando < fim else None


def maquina_da_sessao(entradas, inicio, fim):
    if not (inicio and inicio.tzinfo and fim and fim.tzinfo):
        return None
    pendentes = {}
    vistos = set()
    maquinas = set()
    for e in entradas:
        if papel_de(e) == "assistant":
            ident = e.get("id")
            quando = instante(e.get("timestamp"))
            if not isinstance(ident, str) or not ident or not quando or not quando.tzinfo or quando < inicio:
                return None
            if ident in vistos:
                return None
            vistos.add(ident)
            pendentes[ident] = quando
        elif e.get("type") == "custom" and e.get("customType") == "crew-execucao":
            maquinas.add(conferir_marca(e, pendentes, fim))
    return maquinas.pop() if not pendentes and len(maquinas) == 1 else None


def medir(caminhos, aberto=None, fechado=None):
    medida = dict(inicio=None, fim=None, minutos=0, turnos=0, compactacoes=[], **{nome: 0 for nome, _ in TOKENS})
    relogio = Relogio()
    maquinas = set()
    for caminho in caminhos:
        entradas, integra = entradas_de(caminho)
        maquinas.add(maquina_da_sessao(entradas, instante(aberto), instante(fechado)) if integra else None)
        for entrada in entradas:
            anotar(medida, relogio, entrada)
        relogio.fechar()
    medida["maquina"] = maquinas.pop() if len(maquinas) == 1 else None
    medida["minutos"] = round(relogio.segundos / 60)
    return medida
