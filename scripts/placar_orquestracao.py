import argparse
import datetime as dt
import hashlib
import json
import os
import tempfile
from collections import defaultdict
from pathlib import Path

FORTALEZA = dt.timezone(dt.timedelta(hours=-3))
TETO = 3
TARIFAS = {"opus": 1, "sonnet": 0.6, "haiku": 0.2}
CAMPOS = ("input", "cacheRead", "cacheWrite", "output")
PROVEDORES = ("claude-bridge", "anthropic", "openai", "openai-codex", "agy")


def dia(marca):
    momento = dt.datetime.fromisoformat(marca.replace("Z", "+00:00"))
    if not momento.tzinfo:
        raise ValueError("hora sem fuso")
    return momento.astimezone(FORTALEZA).date()


def decodificar(linhas, falhas):
    for linha in linhas:
        try:
            evento = json.loads(linha)
            if isinstance(evento, dict):
                yield evento
            else:
                falhas.add("registro inválido")
        except ValueError:
            falhas.add("linha inválida")


def registros(arquivo, falhas):
    try:
        with arquivo.open("rb") as linhas:
            yield from decodificar(linhas, falhas)
    except OSError:
        falhas.add("arquivo indisponível")


def conta(m):
    provedor = m.get("provider")
    if provedor not in PROVEDORES:
        provedor = "desconhecido"
    identificador = m.get("accountId")
    apelido = "não identificada"
    if isinstance(identificador, str) and identificador.strip():
        apelido = hashlib.sha256(identificador.encode()).hexdigest()[:16]
    return f"{provedor}: {apelido}"


def custo(m):
    uso = m.get("usage") or {}
    if not all(type(uso.get(c)) is int and uso[c] >= 0 for c in CAMPOS):
        return None, None
    entrada, leitura, escrita, saida = (uso[c] for c in CAMPOS)
    tokens = entrada + leitura + escrita + saida
    modelo = m.get("model") or ""
    fator = next((v for k, v in TARIFAS.items() if k in modelo and "claude" in modelo), None)
    peso = entrada + 0.1 * leitura + 2 * escrita + 5 * saida
    return tokens, peso * fator * 0.1014 / 1e6 if fator else None


def chamadas(arquivo, falhas):
    acordou = False
    for e in registros(arquivo, falhas):
        m = e.get("message") or {}
        if e.get("type") == "custom_message" or m.get("role") == "user":
            acordou = True
        elif m.get("role") == "assistant":
            try:
                yield dia(e["timestamp"]), (e.get("id"), e["timestamp"]), conta(m), acordou, custo(m)
            except (KeyError, ValueError, AttributeError, TypeError):
                falhas.add("chamada inválida")
            acordou = False


def resumo(itens):
    acordadas = sum(a for a, _ in itens)
    tokens = [t for _, (t, _) in itens]
    pontos = [p for _, (_, p) in itens if p is not None]
    media = round(sum(tokens) / acordadas, 1) if acordadas and None not in tokens else None
    return dict(
        acordadas=acordadas,
        tokens_por_acordada=media,
        pontos_estimados=round(sum(pontos), 6) if pontos else None,
        chamadas_sem_preco=len(itens) - len(pontos),
    )


def medir(sessoes, nomes, data, raiz):
    grupos, vistos, falhas = defaultdict(list), set(), set()
    encontrados = set()
    for arquivo in sessoes.glob("*/*.jsonl"):
        nome = arquivo.stem.partition("_")[2]
        base, _, sufixo = nome.rpartition("-")
        if nome not in nomes and sufixo.isdigit():
            nome = base
        if (
            nome == "chief"
            and arquivo.parent.name != "--" + raiz.resolve().as_posix().strip("/").replace("/", "-") + "--"
        ):
            continue
        if nome not in nomes:
            continue
        for quando, chave, origem, acordou, uso in chamadas(arquivo, falhas):
            if not data - dt.timedelta(days=6) <= quando <= data:
                continue
            identidade = nome, origem, chave
            if chave[0] and identidade in vistos:
                continue
            vistos.add(identidade)
            encontrados.add(nome)
            grupos[quando, origem, nome].append((acordou, uso))
    hoje = [dict(conta=c, orquestrador=n, **resumo(v)) for (d, c, n), v in sorted(grupos.items()) if d == data]
    semana = [item for itens in grupos.values() for item in itens]
    total = resumo(semana) if semana else None
    diario = [item for (d, _, _), itens in grupos.items() if d == data for item in itens]
    return dict(
        por_conta=hoje,
        dia=resumo(diario) if diario else None,
        ultimos_sete_dias=total,
        dias_com_registro=len({d for d, _, _ in grupos}),
        sem_registro_na_semana=sorted(nomes - encontrados),
        erros=sorted(falhas),
    )


def no_dia(evento, campo, data):
    try:
        return dia(evento[campo]) == data
    except (ValueError, KeyError, AttributeError):
        return False


def operacao(estado, data):
    falhas = set()

    def ler(nome):
        return registros(estado / nome, falhas)

    entregas = {
        e["pr"] for e in ler("_log/ciclo_pr.jsonl") if e.get("pr") and no_dia(e.get("marcos") or {}, "merge", data)
    }
    rotinas = {
        (e["repo"], e["number"], e["head"], e["kind"])
        for e in ler("events.jsonl")
        if e.get("kind") in {"pr_ready_review", "pr_ready_merge"}
        and no_dia(e, "at", data)
        and all(e.get(k) for k in ("repo", "number", "head"))
    }
    tipos = {e["id"]: e.get("tipo") for e in ler("decisions.jsonl") if e.get("para") == "dono" and e.get("id")}
    respostas = {
        e["evento"]: tipos.get(e.get("decisao"))
        for e in ler("_mesa/respostas-do-dono.jsonl")
        if e.get("tipo") == "resposta" and e.get("evento") and no_dia(e, "hora", data)
    }
    notas = {
        (e["evento"], e.get("vez")): e.get("evitavel")
        for e in ler("_mesa/barra-do-dono.jsonl")
        if e.get("tipo") == "nota" and e.get("evento") and no_dia(e, "hora", data)
    }
    necessarias = sum(t in {"merge", "gasto", "publicar", "sem-volta"} for t in respostas.values())
    evitaveis = sum(v is True for v in notas.values())
    manuais = len(respostas) + len(notas)
    return dict(
        prs_entregues=len(entregas) or None,
        triagens_de_pr_sem_modelo=len(rotinas) or None,
        intervencoes_observadas=manuais or None,
        por_entrega=round(manuais / len(entregas), 3) if manuais and entregas else None,
        aprovacoes_necessarias=necessarias or None,
        recados_evitaveis=evitaveis or None,
        sem_classificacao=manuais - necessarias - evitaveis if manuais else None,
        erros=sorted(falhas),
    )


def gravar(pasta, data, dados):
    pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=pasta, delete=False) as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(f.name, pasta / f"{data}.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raiz", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--sessoes", type=Path, default=Path.home() / ".local/share/crew/pi-agent/sessions")
    parser.add_argument("--saida", type=Path)
    parser.add_argument(
        "--dia", type=dt.date.fromisoformat, default=dt.datetime.now(FORTALEZA).date() - dt.timedelta(days=1)
    )
    a = parser.parse_args()
    estado = a.raiz / "state/crew"
    nomes = {"chief", *json.loads((a.raiz / "avisos.json").read_text(encoding="utf-8"))["frentes"]}
    nomes.update(p.name.removesuffix(".frente.md") for p in (estado / "_chief").glob("*.frente.md"))
    nomes.update(p.stem for p in (estado / "_chief").glob("chief-*.json") if "." not in p.stem)
    dados = dict(
        data=str(a.dia),
        teto_semanal_conjunto=TETO,
        referencia_diaria=TETO / 7,
        cobertura="Somente registros observados; pontos excluem chamadas sem preço. null = desconhecido.",
        operacao=operacao(estado, a.dia),
        **medir(a.sessoes, nomes, a.dia, a.raiz),
    )
    gravar(a.saida or estado / "_placar", a.dia, dados)


if __name__ == "__main__":
    main()
