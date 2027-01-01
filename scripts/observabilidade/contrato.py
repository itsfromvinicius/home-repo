import datetime as dt
import hmac
import json
import re

IDS = ("tarefa", "entrega", "tentativa", "versao", "maquina")
OBRIGATORIOS = {"schema", "id", "origem", "utc", "etapa", "papel", "estado", "metricas", *IDS}
OPCIONAIS = {"experimento", "braco", "modelo", "esforco"}
ORIGENS = "metricas events ciclo_pr pesado placar sessao recursos fabrica fixture".split()
PAPEIS = "worker chief frente revisor maquina fabrica".split()
ESTADOS = "ok falha ausente erro ocioso parcial inconclusivo desatualizado".split()
ETAPAS = (
    "fila ativo tentativa modelo ci revisao aprovacao recusa retrabalho testes merge uso reabertura aceita "
    "pesado placar recursos experimento job intervencao prova"
).split()
ESFORCOS = "off minimal low medium high xhigh max".split()
METRICAS = set(
    (
        "duracao_ms fila_ms ativo_ms ci_ms revisao_ms total_ms entrada saida cache_lido cache_escrito "
        "pago_microusd tabela_microusd cota_micropontos estimativa_micropontos acordadas tentativas falhas retrabalhos "
        "cancelamentos job_tipo par ordem orcamento_ms vermelho_verde_ms provas_alteradas intervencoes testes_total testes_ok regressoes "
        "reaproveitamentos arvore_igual nucleos ram_livre_bytes ram_total_bytes disco_livre_bytes disco_total_bytes "
        "cpu_milipct fila_cpu carga_5m_milesimos pressao_cpu_60s_milipct io_leitura_bytes io_escrita_bytes idade_ms "
        "contexto_inicio contexto_fim contexto_pico chamadas api_ms agente_ms preparo_ms saida_mili_por_s "
        "execucao numero_tentativa issue pr lote pedido_ms inicio_ms fim_ms achados "
        "amostras concorrencia_pico ram_pico_bytes cpu_tarefa_ms ram_tarefa_bytes espera_ms"
    ).split()
)


def opaco(chave, dominio, *partes):
    if len(chave) != 32:
        raise ValueError("chave inválida")
    dados = json.dumps([dominio, *partes], ensure_ascii=False, separators=(",", ":")).encode()
    return hmac.digest(chave, dados, "sha256").hex()[:24]


def utc(texto):
    instante = dt.datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if instante.tzinfo is None:
        raise ValueError("instante sem fuso")
    return instante.astimezone(dt.timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def exigir(condicao):
    if not condicao:
        raise ValueError("evento fora do contrato v1")


def identificador(valor):
    return isinstance(valor, str) and re.fullmatch("[a-f0-9]{24}", valor)


def validar(e):
    exigir(isinstance(e, dict) and OBRIGATORIOS <= e.keys() <= OBRIGATORIOS | OPCIONAIS)
    exigir(type(e["schema"]) is int and e["schema"] == 1 and identificador(e["id"]))
    exigir(isinstance(e["utc"], str) and utc(e["utc"]) == e["utc"])
    exigir(e["origem"] in ORIGENS and e["etapa"] in ETAPAS and e["estado"] in ESTADOS)
    exigir(e["papel"] in [None, *PAPEIS] and e.get("esforco") in [None, *ESFORCOS])
    exigir(all(e.get(k) is None or identificador(e[k]) for k in (*IDS, "modelo")))
    if "experimento" in e or "braco" in e:
        exigir(identificador(e.get("experimento")) and e.get("braco") in ("A", "B"))
    m = e["metricas"]
    exigir(isinstance(m, dict) and m.keys() <= METRICAS)
    exigir(all(v is None or (type(v) is int and v >= 0) for v in m.values()))
    return e


def evento(chave, origem, registro, etapa, **campos):
    instante = campos.pop("instante")
    metricas = campos.pop("metricas")
    estado = campos.pop("estado", "ok")
    dados = dict.fromkeys((*IDS, "papel"))
    dados.update(campos)
    ident = opaco(chave, "evento", origem, registro, etapa)
    return validar(
        dict(
            schema=1, id=ident, origem=origem, etapa=etapa, utc=utc(instante), metricas=metricas, estado=estado, **dados
        )
    )


def unicos(eventos):
    vistos = {}
    for e in eventos:
        validar(e)
        anterior = vistos.setdefault(e["id"], e)
        if anterior != e:
            raise ValueError("conflito no mesmo id")
    return sorted(vistos.values(), key=lambda e: (e["utc"], e["id"]))
