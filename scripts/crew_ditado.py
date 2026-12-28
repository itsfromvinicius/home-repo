import re

Fail = None
crew = None


def argumentos(s):
    s.add_argument(
        "--ditado",
        metavar="N|sim|inverte|novo-sim",
        help="número como veio (D para decisão), sim sem número, ordem inversa ou novo sim depois de repetir o efeito",
    )


def parar(motivo):
    raise Fail(
        "ditado",
        "%s. Pare, repita o efeito em uma linha e espere novo sim. Só então repita o comando com --ditado novo-sim"
        % motivo,
    )


def parecido(a, b):
    if len(a) != len(b):
        return False
    trocas = [(x, y) for x, y in zip(a, b) if x != y]
    return len(trocas) == 1 or (len(trocas) == 2 and trocas[0] == trocas[1][::-1])


def conferir(dito, alvo, pendentes):
    if dito not in ("sim", alvo):
        parar("Veio %s, mas o alvo é %s" % (dito, alvo))
    for outro in pendentes:
        if parecido(alvo, outro):
            parar("%s parece com %s, também pendente" % (alvo, outro))


def abertas(slug):
    paginas = crew.module("crew_prs").gh_json(
        None, "api", "--paginate", "--slurp", "repos/%s/pulls?state=open&per_page=100" % slug
    )
    for pagina in paginas:
        for pr in pagina:
            yield str(pr["number"])


def ditado(a):
    dito = getattr(a, "ditado", None)
    if dito == "inverte":
        parar("A ordem inverte a anterior")
    return dito


def mesclar(a, alvo):
    dito = ditado(a)
    if dito not in (None, "novo-sim"):
        conferir(dito, str(alvo.numero), abertas(alvo.slug))


def referencias(d):
    return set(re.findall(r"#(\d+)\b", d.get("efeito", "")))


def inferido(texto):
    fala = re.fullmatch(r"(?:sim[, ]+)?([d#]?\d+|sim)[.!]?", texto.strip().lower())
    return fala[1].replace("d", "D").removeprefix("#") if fala else None


def responder(a, d, decisoes):
    dito = ditado(a)
    if d.get("tipo") not in ("merge", "publicar") or dito == "novo-sim":
        return
    if dito is None:
        dito = inferido(a.answer)
        if dito is None:
            return
    pendentes = [p for p in decisoes.values() if p.get("status") == "open" and p.get("tipo") in ("merge", "publicar")]
    alvos = referencias(d)
    if alvos and not dito.startswith("D"):
        if len(alvos) != 1:
            parar("Mais de um alvo")
        conferir(dito, alvos.pop(), (n for p in pendentes for n in referencias(p)))
    else:
        conferir(dito.removeprefix("D"), d["id"][1:], (p["id"][1:] for p in pendentes))
