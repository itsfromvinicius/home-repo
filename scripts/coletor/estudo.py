import hashlib
import json
from datetime import datetime, timezone
from statistics import median

from scripts.coletor import ideias

PERGUNTAS = {
    "aberturas": "Quanto custa reabrir o mesmo navegador em cada teste?",
    "processos": "Quanto custa iniciar um processo para cada tarefa?",
}
CUSTOS = {
    "aberturas": "validar um contexto novo por teste e repetir isoladamente em caso de falha",
    "processos": "validar isolamento entre tarefas e repetir isoladamente em caso de falha",
}
UNIDADES = {"cpu_ms": "CPU (ms)", "duracao_ms": "duração (ms)", "pss_kib": "maior PSS amostrado (KiB)"}
FIXOS = {
    "estado": "concluido",
    "carga": "sintetica_local",
    "metodo": "pares_alternados_mediana",
    "limites": "sem_extrapolar_para_producao",
}
CAMPOS = set(FIXOS) | {"estudo", "comparacao", "revisao", "pergunta", "antes", "alternativa", "amostra", "custo"}


def _exigir(condicao):
    if not condicao:
        raise ValueError("estudo inválido")


def _inteiro(valor, teto):
    return type(valor) is int and 0 < valor <= teto


def _cabecalho(dados):
    _exigir(all(dados[k] == v for k, v in FIXOS.items()))
    _exigir(all(_inteiro(dados[k], 9999) for k in ("estudo", "comparacao", "revisao")))
    _exigir(dados["pergunta"] in PERGUNTAS and dados["custo"] == "isolar_e_repetir")
    _exigir(_inteiro(dados["antes"], 1000) and dados["antes"] > 1)
    _exigir(_inteiro(dados["alternativa"], 1))
    _exigir(_inteiro(dados["amostra"], 99) and dados["amostra"] >= 3 and dados["amostra"] % 2 == 1)


def _medir(pares, n):
    _exigir(type(pares) is list and len(pares) == n)
    for par in pares:
        _exigir(type(par) is list and len(par) == 2 and all(_inteiro(v, 99999999) for v in par))
    antes, depois = map(median, zip(*pares))
    resultado = "aumentou" if depois > antes else "caiu" if depois < antes else "inconclusivo"
    return [antes, depois, resultado]


def _resumir(dados):
    _cabecalho(dados)
    medidas = dados["medidas"]
    _exigir(type(medidas) is dict and medidas.keys() == UNIDADES.keys())
    return {k: _medir(medidas[k], dados["amostra"]) for k in UNIDADES}


def _conferir(ficha, evidencia):
    _exigir(type(ficha) is dict and ficha.keys() == CAMPOS | {"sha256", "resultados"})
    _exigir(type(evidencia) is bytes and 0 < len(evidencia) <= 16384)
    selo = hashlib.sha256(evidencia).hexdigest()
    _exigir(selo == ficha["sha256"])
    dados = json.loads(evidencia.decode("utf-8"))
    _exigir(type(dados) is dict and dados.keys() == CAMPOS | {"medidas"})
    resultados = _resumir(dados)
    esperado = {k: dados[k] for k in CAMPOS} | {"sha256": selo, "resultados": resultados}
    _exigir(json.dumps(dados, sort_keys=True).encode() == evidencia)
    _exigir(json.dumps(ficha, sort_keys=True) == json.dumps(esperado, sort_keys=True))
    return esperado


def _ideia(ficha):
    numero = f"estudo:{ficha['estudo']}:{ficha['comparacao']}"
    tipo = ficha["pergunta"]
    medidas = "; ".join(
        f"{UNIDADES[k]}: {antes} → {depois} ({resultado})"
        for k, (antes, depois, resultado) in ficha["resultados"].items()
    )
    resumo = (
        f"{tipo}: {ficha['antes']} → 1. Carga sintética local, {ficha['amostra']} pares alternados. "
        f"Medianas: {medidas}. Custo: {CUSTOS[tipo]}. Não extrapolar para produção."
    )
    return {
        "id": numero,
        "criada_em": datetime.now(timezone.utc).isoformat(),
        "assunto": PERGUNTAS[tipo],
        "resumo": resumo,
        "fonte": [f"{numero}:r{ficha['revisao']}:sha256:{ficha['sha256']}"],
        "formato_sugerido": "thread",
        "privacidade": "perguntar",
        "estado": "nova",
    }


def _situacao(antiga, nova):
    if antiga["estado"] == "descartada":
        return "descartada"
    if antiga["fonte"] == nova["fonte"]:
        return "repetida"
    anterior, atual = (int(i["fonte"][0].split(":")[3][1:]) for i in (antiga, nova))
    if atual == anterior:
        return "conflito"
    return "anterior" if atual < anterior else "reconciliar"


def receber(pasta, ficha, evidencia):
    try:
        nova = _ideia(_conferir(ficha, evidencia))
        if ideias.acrescentar(pasta, [nova]):
            return "nova"
        antiga = next(i for i in ideias.ler(pasta) if i["id"] == nova["id"])
        return _situacao(antiga, nova)
    except (ValueError, TypeError, RecursionError, KeyError, IndexError, OSError, StopIteration):
        return "retida"
