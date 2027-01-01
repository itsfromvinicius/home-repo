import contextlib
import functools
import json
import os
import shlex

Fail = None
crew = None

PARAS = ("chief", "dono")
LABEL = {"chief": "Pergunta", "dono": "Decisão"}
LETTER = {"chief": "P", "dono": "D"}
NEXT = "keep working on everything that does not depend on this; the answer arrives as a [chief] message"
UNKNOWN_CHIEF = "the chief's pane is unknown because the watcher is not running; the chief learns it from `mesa`"


def para_of(entry):
    return entry.get("para") or "dono"


def label(entry):
    return LABEL[para_of(entry)]


def next_id(para):
    letter = LETTER[para]
    numeros = [int(key[1:]) for key in crew.decisions() if key.startswith(letter) and key[1:].isdigit()]
    return "%s%d" % (letter, 1 + max(numeros, default=0))


def chief_pane():
    try:
        return json.loads(crew.file_text(crew.HEARTBEAT))["chief"]
    except (ValueError, KeyError, TypeError):
        return None


def wake(text, chefe="chief"):
    pane = chief_pane()
    if not pane:
        return False
    try:
        crew.tell_chief(pane, text, chefe)
    except OSError:
        return False
    return True


def register(name, repo, ask, para):
    if para not in PARAS:
        raise ValueError("para must be one of %s" % ", ".join(PARAS))
    question, recommend = ask["question"], ask.get("recommend")
    with crew.module("crew_fila").trancar(crew.DECISIONS, "ask", "a lista de perguntas está trancada"):
        repetida = crew.module("crew_visto").ja_pedida(ask)
        entry = repetida or dict(
            id=next_id(para),
            at=crew.now(),
            worker=name,
            repo=repo,
            question=question,
            recommend=recommend,
            status="open",
            para=para,
        )
        entry.update({k: v for k, v in ask.items() if v and k not in entry and k != "so_aberta"})
        if not repetida:
            crew.log_decision(entry)
    crew.module("crew_visto").avisar_do_pedido(
        entry, "decision_needed" if para == "dono" else "question_for_chief", bool(repetida)
    )
    return entry


def freio(para, pergunta, login_mudou):
    if para == "dono":
        crew.module("logins").barrar(pergunta, login_mudou)


def destino(a):
    return a.para or ("chief" if a.worker or os.environ.get("CREW_AGENT_NAME") else "dono")


def ask(a):
    name = a.worker or os.environ.get("CREW_AGENT_NAME")
    if name:
        repo = crew.read_meta(name)["repo"]
    elif a.repo:
        name, repo = "chief", a.repo
    else:
        raise Fail(
            "ask", "run this from a worker's pane, or pass --worker, or --repo for a decision of the chief's own"
        )
    para = destino(a)
    if name == "chief" and para == "chief":
        raise Fail("ask", "the chief has no one above it but the owner: use --para dono")
    freio(para, a.question, getattr(a, "login_mudou", None))
    pedido = dict(
        crew.module("crew_slide").detalhes(a, para),
        question=a.question,
        recommend=a.recommend,
        login_mudou=getattr(a, "login_mudou", None),
    )
    entry = register(name, repo, pedido, para)
    return dict(ok=True, id=entry["id"], para=para, next=NEXT)


def notice(who, message, tipo=None, **opcoes):
    if crew.module("crew_empurrar").destino() or chief_pane() == "maquina":
        crew.emit("told_chief", who, message=message, **{k: v for k, v in dict(opcoes, tipo=tipo).items() if v})
        return None
    chefes = crew.module("crew_chefes")
    sobe_ao_chief = chefes.caixa_do_recado(who, message) == chefes.SUPERIOR
    barrada = crew.module("crew_filtro").filtrar(who, message, tipo, sinais=True, **opcoes) if sobe_ao_chief else None
    if barrada:
        crew.emit("chief_anotado", who, message=message, motivo=barrada["motivo"])
        return barrada
    if not chief_pane():
        raise Fail("tell", UNKNOWN_CHIEF)
    if not wake(
        "[time] %s avisa o chief: %s" % (who, message), crew.module("crew_chefes").caixa_do_recado(who, message)
    ):
        raise Fail("tell", "could not write to the chief's inbox")
    crew.emit("told_chief", who, message=message)


FILA = "Worker ocupado: recado na fila."
CAIU = "not delivered: the worker is closed or its Pi is gone"


def estado(meta):
    if not meta.get("host"):
        return crew.file_state(meta["state_file"])
    texto = crew.remote().ssh(meta["host"], shlex.join(["cat", meta["remote_state_file"]]))
    try:
        visto = json.loads(texto)
    except ValueError:
        visto = None
    if not isinstance(visto, dict) or not visto.get("state"):
        raise Fail("ssh", "estado remoto indisponível")
    return visto


def caiu(meta, visto):
    return visto.get("state") == "gone" or (not meta.get("host") and crew.module("crew_causa").morto(visto))


def comecou(visto, voltas):
    return visto.get("state") == "working" or visto.get("turns", voltas) > voltas


def confirmar(meta, antes):
    if antes.get("state") == "working":
        return FILA, "working"
    voltas = antes.get("turns", 0)
    for tentativa in range(2):
        if tentativa:
            crew.herdr("prompt", "pane", "send-keys", meta["pane"], "enter")
        for _ in range(3):
            crew.time.sleep(0.5)
            visto = estado(meta)
            if caiu(meta, visto):
                raise Fail("prompt", CAIU)
            if comecou(visto, voltas):
                return None, visto.get("state", "starting")
    anotar_parada(meta, voltas)
    return None


def marca_do_painel(painel):
    return os.path.join(crew.STATE, "_painel-" + painel.encode().hex() + ".pendente")


def painel_novo(painel):
    with contextlib.suppress(FileNotFoundError):
        os.unlink(marca_do_painel(painel))


def conferir_caixa(marca):
    return "confira e resolva a caixa do painel antes de remover o marcador %s" % marca


def segurar_ate_assentar():
    crew.time.sleep(1)
    return None, None


def anotar_parada(meta, voltas):
    with open(marca_do_painel(meta["pane"]), "w", encoding="utf-8") as f:
        json.dump(dict(worker=meta["name"], voltas=voltas), f)


def soltar_se_comecou(marca, visto=None):
    try:
        parada = json.loads(crew.file_text(marca))
        visto = visto or estado(crew.read_meta(parada["worker"]))
    except (Fail, ValueError):
        return
    if comecou(visto, parada["voltas"]):
        os.unlink(marca)


def colar(passo, painel, texto, conferir):
    marca = marca_do_painel(painel)
    with open(marca, "x"):
        pass
    try:
        if texto is not None:
            crew.herdr(passo, "pane", "send-text", painel, " ".join(texto.split()))
    except (Fail, OSError, KeyboardInterrupt) as erro:
        if painel.startswith("@") or isinstance(erro, KeyboardInterrupt):
            raise Fail("confirmar", "%s; %s" % (erro, conferir_caixa(marca))) from erro
        os.unlink(marca)
        raise
    try:
        if texto is not None:
            crew.time.sleep(0.5)
        crew.herdr(passo, "pane", "send-keys", painel, "enter")
        resultado = conferir()
        if resultado:
            os.unlink(marca)
            return resultado
    except (Fail, OSError, ValueError, TypeError, KeyError, KeyboardInterrupt) as erro:
        raise Fail("confirmar", "entrega incerta: %s; %s" % (erro, conferir_caixa(marca))) from erro
    raise Fail("prompt", "Worker continua parado após dois Enter; " + conferir_caixa(marca))


def despachar(passo, painel, texto, meta=None):
    marca = marca_do_painel(painel)
    with crew.module("crew_fila").trancar(marca, passo, "painel ocupado"):
        conferir, antes = segurar_ate_assentar, None
        if meta:
            if meta.get("closed"):
                return CAIU, "gone"
            antes = estado(meta)
            encerrada = crew.module("crew_encerrada")
            if caiu(meta, antes) or not encerrada.pi_no_painel(painel):
                return "%s; %s" % (CAIU, encerrada.como_retomar(meta)), "gone"
            conferir = functools.partial(confirmar, meta, antes)
        soltar_se_comecou(marca, antes)
        if os.path.exists(marca):
            raise Fail("pendente", "envio anterior pendente; " + conferir_caixa(marca))
        if not meta:
            crew.module("crew_encerrada").exigir_pi(passo, painel, CAIU)
        return colar(passo, painel, texto, conferir)


def enviar(meta, texto, resposta=False):
    nota, situacao = despachar("prompt", meta["pane"], texto, meta)
    if (nota or "").startswith(CAIU) and not resposta:
        raise Fail("tell", nota)
    return nota, situacao


def entregar(entry, answer):
    if entry["worker"] == "chief":
        return "a decision of the chief's own: act on it"
    if not os.path.exists(crew.meta_path(entry["worker"])):
        return "not delivered: the worker no longer exists (no meta.json)"
    meta = crew.read_meta(entry["worker"])
    texto = "[chief] %s %s (%s): %s" % (label(entry), entry["id"], entry["question"], answer)
    return enviar(meta, texto, resposta=True)[0]


def cmd_tell(a):
    if a.name == "chief":
        return tell(a)
    meta = crew.read_meta(a.name)
    revisao = crew.module("crew_uma_revisao")
    aviso = revisao.conferir_recado(a, meta)
    try:
        nota, situacao = enviar(meta, "[chief] " + a.message)
    except BaseException as erro:
        if getattr(erro, "step", None) != "confirmar":
            revisao.liberar(a, a.name)
        raise
    campos = dict(liberada=getattr(a, "outra_revisao_do_dono", None), revisa=getattr(a, "revisa", None))
    crew.emit("told", meta["name"], message=a.message, **{campo: valor for campo, valor in campos.items() if valor})
    return dict(ok=True, worker=a.name, state=situacao, note=nota, **aviso)


def tell(a):
    barrada = notice(
        os.environ.get("CREW_AGENT_NAME") or crew.module("crew_chefes").quem_sou(),
        a.message,
        getattr(a, "tipo", None),
        assunto=getattr(a, "assunto", None),
        urgente=getattr(a, "urgente", False),
    )
    if barrada:
        return dict(
            ok=True,
            para=barrada["para"] or "registro",
            delivered=False,
            subiu=False,
            motivo=barrada["motivo"],
            note="não subiu ao chief (%s): ficou gravado%s. Só sobe com --tipo %s, sem repetir e até %d por hora; segredo ou dado exposto: --tipo risco --urgente, que passa sempre"
            % (
                barrada["motivo"],
                " e foi a %s" % barrada["para"] if barrada["para"] else "",
                "|".join(crew.module("crew_filtro").TIPOS),
                crew.module("crew_filtro").TETO_HORA,
            ),
        )
    return dict(ok=True, para="chief", delivered=True, note="a notice only; to get an answer use `ask --para chief`")


def open_questions(open_entries):
    return [d for d in open_entries if para_of(d) == "chief"]


def open_for_owner(open_entries):
    return [d for d in open_entries if para_of(d) == "dono"]


def fechar_perguntas(nome):
    for d in open_questions(crew.decisions().values()):
        if d["worker"] == nome and d.get("status") == "open":
            crew.log_decision(
                dict(id=d["id"], status="closed", closed_at=crew.now(), reason="Worker fechado com PR mesclada.")
            )


def a_caminho(entry):
    return entry.get("entrega") in ("indo", "voltou") and entry.get("via") != "pagina"


def mesma_do_chief(entry, texto):
    return entry.get("answer") == texto and entry.get("via") != "pagina"


def fechar_com(a, vista):
    ident, texto = vista["id"], a.answer
    with crew.module("crew_decisoes").trancado():
        decisoes = crew.decisions()
        entry = decisoes[ident]
        if entry.get("status") == "closed":
            raise Fail("answer", "%s: %s" % (ident, entry["reason"]))
        if entry.get("reaberta_at") != vista.get("reaberta_at"):
            raise Fail("answer", "%s: o dono desfez a resposta enquanto esta esperava; confira com ele" % ident)
        if entry.get("entrega") == "incerta":
            raise Fail("confirmar", "%s: entrega incerta; confira no painel; se não chegou, mande por tell" % ident)
        if entry.get("status") != "open" and not mesma_do_chief(entry, texto):
            raise Fail(
                "answer",
                "%s was already answered: %s%s"
                % (
                    ident,
                    entry.get("answer"),
                    " (delivery did not finish: repeat the same answer)" if a_caminho(entry) else "",
                ),
            )
        if entry.get("status") != "open" and not a_caminho(entry):
            return entry, None
        if entry.get("status") == "open":
            crew.module("crew_ditado").responder(a, entry, decisoes)
        feito = dict(
            crew.module("crew_decisoes").LIMPA,
            id=ident,
            entrega="indo",
            status="answered",
            answered_at=crew.module("crew_decisoes").agora().isoformat(),
            answer=texto,
        )
        crew.module("crew_decisoes").gravar(feito)
    return entry, feito


def reabrir(feito):
    with crew.module("crew_decisoes").trancado():
        if crew.decisions()[feito["id"]].get("answered_at") == feito["answered_at"]:
            crew.module("crew_decisoes").gravar(
                dict(id=feito["id"], status="open", answered_at=None, answer=None, entrega=None)
            )


def nao_chegou(volta):
    nota = volta.get("note") if isinstance(volta, dict) else volta
    return (nota or "").startswith("not delivered")


def trava_da_resposta(ident):
    caminho = "%s.%s" % (crew.DECISIONS, ident)
    return crew.module("crew_fila").trancar(caminho, "answer", ident + " está sendo entregue")


def responder_e_levar(a, levar):
    ident = a.id.upper()
    vista = crew.decisions().get(ident)
    if not vista:
        raise Fail("answer", "no decision %r (see `mesa`)" % ident)
    with trava_da_resposta(ident):
        return responder_com_trava(a, vista, levar)


def responder_com_trava(a, vista, levar):
    ident, texto = vista["id"], a.answer
    entry, feito = fechar_com(a, vista)
    if feito is None:
        return entry, None, True
    try:
        volta = levar(entry)
    except (Fail, OSError, KeyError, ValueError) as erro:
        passo = getattr(erro, "step", None)
        if passo == "confirmar" or (passo == "pendente" and entry.get("entrega") == "indo"):
            crew.module("crew_decisoes").gravar_se(ident, "answered_at", feito["answered_at"], entrega="incerta")
        else:
            reabrir(feito)
        raise
    gravou = crew.module("crew_decisoes").gravar_se(
        ident, "answered_at", feito["answered_at"], entrega="voltou" if nao_chegou(volta) else "feita"
    )
    if gravou or crew.decisions()[ident].get("answer") != texto:
        crew.emit("decision_answered", entry["worker"], id=ident, answer=texto)
    return entry, volta, False


def answer(a):
    entry, note, repetida = responder_e_levar(a, lambda entry: entregar(entry, a.answer))
    return dict(
        ok=True,
        id=entry["id"],
        worker=entry["worker"],
        delivered=note in (None, FILA),
        note=note,
        repetida=repetida,
        **crew.module("crew_seguida").campo(entry),
    )


def questions_lines(open_entries, tudo):
    mine = sorted(open_questions(open_entries), key=lambda d: d["at"])
    out = ["## Perguntas ao chief (%d)" % len(mine)]
    for d in mine:
        if not tudo:
            out.append("- **%s** [%s · %s] %s" % (d["id"], d["repo"], d["worker"], crew.first_line(d["question"])))
            continue
        out.append("- **%s** [%s · %s] %s" % (d["id"], d["repo"], d["worker"], d["question"]))
        out.append("  - recomendação do worker: %s" % (d.get("recommend") or "nenhuma"))
        out.append('  - pedida %s. Responder: `python scripts/crew.py answer %s "..."`' % (crew.ago(d["at"]), d["id"]))
    return out + [""]
