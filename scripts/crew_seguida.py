import json
import re
import time

Fail = None
crew = None

PASSO = "seguida"
RELER_S = 300
LINK = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?")
LIDAS = {}


def argumentos(s):
    s.add_argument(
        "--seguida",
        action="store_true",
        help="record that the owner's decision was followed without waiting for the answer",
    )
    s.add_argument(
        "--pr", help="with --seguida: the PR that carries the followed option (URL, <repo>#N or <owner/repo>#N)"
    )
    s.add_argument("--opcao", help="with --seguida: the option followed; default: the recommended one")


def alvo_de(texto):
    achou = LINK.fullmatch(texto.strip())
    alvo = "%s#%s" % achou.groups() if achou else texto
    return crew.module("crew_etapas").alvo_de(alvo)


def ler_pr(link):
    alvo = alvo_de(link)
    try:
        saida = crew.module("crew_mesclar").gh(
            dict(slug=alvo.slug, numero=alvo.numero), "view", "--json", "state,mergeCommit"
        )
        return json.loads(saida.stdout) if saida.returncode == 0 else None
    except (Fail, ValueError):
        return None


def conferir_merge(d):
    seguida = d["seguida"]
    if seguida.get("merge"):
        return seguida, "MERGED"
    pr = ler_pr(seguida["pr"]) or {}
    merge = (pr.get("mergeCommit") or {}).get("oid") if pr.get("state") == "MERGED" else None
    if not merge:
        return seguida, pr.get("state")
    nova = dict(seguida, merge=merge)
    crew.module("crew_decisoes").gravar_se(d["id"], "seguida", seguida, seguida=nova)
    return nova, "MERGED"


def opcao_seguida(d, pedida):
    decisoes = crew.module("crew_decisoes")
    nomes = [o["nome"] for o in decisoes.opcoes_de(d)]
    if d.get("pagina") and not nomes:
        return pedida or d.get("recomendada") or d["recommend"]
    opcao = pedida or d.get("recomendada") or (None if d.get("opcoes") else decisoes.RECOMENDADO)
    if opcao not in nomes:
        raise Fail(
            PASSO, "a opção %r não existe em %s; as opções são: %s" % (opcao, d["id"], ", ".join(nomes) or "nenhuma")
        )
    return opcao


def registrar_entrega(a):
    if not a.id or "#" not in (a.pr or "") and not LINK.fullmatch(a.pr or ""):
        raise Fail(PASSO, "diga qual e a PR: crew.py decisoes D12 --seguida --pr <repo>#N")
    if crew.module("crew_empurrar").destino():
        raise Fail(PASSO, "registre na máquina do chief, com o número da Decisão lá; aqui ele não veria o registro")
    decisoes = crew.module("crew_decisoes")
    link = "https://github.com/%s/pull/%d" % alvo_de(a.pr)[:2]
    with decisoes.trancado():
        d = decisoes.achar(a.id.upper())
        if d.get("status") != "open":
            raise Fail(PASSO, "%s já foi respondida; siga a resposta do dono" % d["id"])
        if d.get("tipo"):
            raise Fail(PASSO, "%s pede aprovação (%s): espere o dono" % (d["id"], d["tipo"]))
        seguida = dict(opcao=opcao_seguida(d, a.opcao), pr=link, merge=None)
        decisoes.gravar(dict(id=d["id"], seguida=seguida))
    seguida, _ = conferir_merge(dict(d, seguida=seguida))
    return dict(ok=True, id=d["id"], seguida=seguida)


def onde_esta(seguida, estado):
    if seguida.get("merge"):
        return (
            "entrega: PR %s, merge %s. Escolha: reverter (`git revert -m 1 %s`) ou trocar (entrega nova com a resposta dele)"
            % (seguida["pr"], seguida["merge"], seguida["merge"])
        )
    if estado == "OPEN":
        return "PR %s ainda sem merge: pare o merge e refaça no ramo, sem reverter a main" % seguida["pr"]
    if estado == "CLOSED":
        return "PR %s foi fechada sem merge: não há o que reverter na main" % seguida["pr"]
    return "não consegui ler a PR %s: confira se já teve merge antes de reverter ou trocar" % seguida["pr"]


def aviso(d):
    if not d.get("seguida"):
        return ""
    seguida, estado = conferir_merge(d)
    opcao = seguida["opcao"]
    if d.get("opcao") == opcao and not d.get("marcadas"):
        if not d.get("observacao") and not d.get("imagens"):
            return " Já seguida sem esperar: ele confirmou «%s», nada a trocar (PR %s)." % (opcao, seguida["pr"])
        veredito = "ele confirmou «%s», mas acrescentou texto ou imagem: confira antes de dar por encerrada" % opcao
    elif d.get("opcao") or d.get("marcadas"):
        veredito = "resposta DIFERENTE da seguida «%s»" % opcao
    else:
        veredito = "resposta em texto, a seguida foi «%s»: confira se diverge" % opcao
    return " Já seguida sem esperar: %s; %s." % (veredito, onde_esta(seguida, estado))


def rastro(d):
    seguida = d.get("seguida")
    return " Já seguida: «%s» (PR %s)." % (seguida["opcao"], seguida["pr"]) if seguida else ""


def campo(d):
    texto = aviso(d).strip()
    return dict(seguida=texto) if texto else {}


def rodada():
    for d in crew.module("crew_decisoes").do_dono():
        seguida = d.get("seguida")
        if not seguida or seguida.get("merge"):
            continue
        chave = (d["id"], seguida["pr"])
        if time.monotonic() >= LIDAS.get(chave, 0):
            LIDAS[chave] = time.monotonic() + RELER_S
            _, estado = conferir_merge(d)
            if estado == "CLOSED" and d.get("status") != "open":
                LIDAS[chave] = float("inf")
            return
