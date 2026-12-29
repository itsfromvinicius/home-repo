from collections import Counter

AVISO = "Candidata não é defeito nem permissão para apagar: leia o teste antes de concluir."


def _candidata(c):
    custo = c["custo_do_modulo_s"]
    custo = f"{custo} s" if isinstance(custo, (int, float)) else custo
    teste = f" {c['teste']}" if c["teste"] else ""
    return f"- {c['arquivo']}:{c['linha']} [{c['sinal']}]{teste}: {c['motivo']} (módulo: {custo})"


def _defeitos(dados):
    linhas = [f"\nDefeitos conhecidos em cópia temporária ({dados['total_s']} s no total):"]
    for d in dados["medidos"]:
        linhas.append(f"- {d['nome']}: {d['veredito']} ({d['segundos']} s)")
        linhas.append(f"  controle: {d['controle']}; rodados: {', '.join(d['modulos'])}")
        linhas += [f"  também pega: {outro}" for outro in d["outros"]]
    return linhas


def texto(dados):
    contagem = Counter(c["sinal"] for c in dados["candidatas"])
    linhas = [
        f"Inventário em sombra de {', '.join(dados['alvos'])}",
        AVISO,
        f"{dados['arquivos_lidos']} arquivos lidos em {dados['leitura_s']} s",
        "Candidatas: " + (", ".join(f"{sinal} {n}" for sinal, n in sorted(contagem.items())) or "nenhuma"),
        "",
        *map(_candidata, dados["candidatas"]),
        "\nOmissões:",
        *[f"- {o}" for o in dados["omissoes"]],
    ]
    if "defeitos" in dados:
        linhas += _defeitos(dados["defeitos"])
    return "\n".join(linhas)
