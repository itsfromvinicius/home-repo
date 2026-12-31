import json
import os

Fail = None
crew = None

GERENTE = "chief-atencao"
FILA_PARADA_MINUTOS = 30
CHEIA_MINUTOS = 60
SUBIR_MINUTOS = 15
URGENTES = ("dono", "hora")
EXCECOES = {"fila_parada", "fila_falha", "maquina_cheia", "espera_pesada"}


def arquivo(nome):
    return os.path.join(crew.STATE, nome)


def chefes():
    return crew.module("crew_chefes")


def frente_do_pedido(a):
    pedida = getattr(a, "chefe", None)
    if pedida in chefes().FRENTES or not (pedida or chefes().ligado()):
        return pedida
    if pedida:
        raise Fail("frente", "frente %r não existe; use --chefe %s" % (pedida, "|".join(chefes().FRENTES)))
    eu = chefes().quem_sou()
    if eu in chefes().FRENTES:
        return eu
    raise Fail(
        "frente", "tarefa sem frente não entra na Fila: repita o spawn com --chefe %s" % "|".join(chefes().FRENTES)
    )


def frente_de(tarefa):
    return tarefa["pedido"].get("chefe") or chefes().pelo_repo(tarefa["pedido"].get("repo"))


def rotacao():
    frentes = list(chefes().FRENTES)
    ultima = crew.file_state(arquivo("_fila.vez.json")).get("ultima")
    inicio = frentes.index(ultima) + 1 if ultima in frentes else 0
    return frentes[inicio:] + frentes[:inicio]


def em_ordem(tarefas, classe):
    vez, vistos, chave = rotacao(), {}, {}
    for tarefa in sorted(tarefas, key=lambda t: (classe(t), t["t"])):
        grupo = (classe(tarefa), frente_de(tarefa))
        vistos[grupo] = vistos.get(grupo, 0) + 1
        chave[tarefa["name"]] = (classe(tarefa), vistos[grupo], vez.index(grupo[1]), tarefa["t"])
    return sorted(tarefas, key=lambda t: chave[t["name"]])


def abriu(tarefa):
    crew.write_text(arquivo("_fila.vez.json"), json.dumps(dict(ultima=frente_de(tarefa))))


def so_as_minhas(tarefas):
    eu = chefes().quem_sou()
    return [t for t in tarefas if eu not in chefes().FRENTES or frente_de(t) == eu]


def arrumar(tarefas, primeiro, frente_nova):
    for nome in filter(None, [primeiro, frente_nova and frente_nova[0]]):
        if not any(t["name"] == nome for t in so_as_minhas(tarefas)):
            raise Fail("fila", "nenhuma Tarefa %r na sua Fila (veja `fila`)" % nome)
    if frente_nova:
        nome, chefe = frente_nova
        if chefe not in chefes().FRENTES:
            raise Fail("fila", "frente %r não existe; use uma de: %s" % (chefe, ", ".join(chefes().FRENTES)))
        next(t for t in tarefas if t["name"] == nome)["pedido"]["chefe"] = chefe
        chefes().anotar("chefes.jsonl", dict(at=crew.now(), worker=nome, chefe=chefe))
    if primeiro:
        achada = next(t for t in tarefas if t["name"] == primeiro)
        achada["t"] = min(t["t"] for t in tarefas if frente_de(t) == frente_de(achada)) - 1


def avisar_excecao(estado, chave, tarefa, texto):
    agora = crew.time.time()
    feito = estado.get(chave)
    if not feito:
        crew.emit(chave, tarefa, texto=texto)
        estado[chave] = dict(t=agora)
    elif not feito.get("subiu") and agora - feito["t"] >= SUBIR_MINUTOS * 60:
        hora = crew.datetime.datetime.fromtimestamp(feito["t"]).strftime("%H:%M")
        chefes().escrever(
            chefes().caixa_viva(chefes().SUPERIOR),
            "[time] %s. Avisei o %s às %s e continua há %d min." % (texto, GERENTE, hora, (agora - feito["t"]) // 60),
        )
        feito["subiu"] = True


def excecoes(esperando, saiu, leitura):
    estado, agora = crew.file_state(arquivo("_gerente.json")), crew.time.time()
    antes = json.dumps(estado, sort_keys=True)
    folga = leitura.get("folga")
    if saiu or not esperando or folga is False:
        estado.pop("parada_desde", None), estado.pop("fila_parada", None)
    elif folga:
        desde = estado.setdefault("parada_desde", agora)
        if agora - desde >= FILA_PARADA_MINUTOS * 60:
            avisar_excecao(
                estado,
                "fila_parada",
                esperando[0]["name"],
                "Fila parada há %d min com folga na máquina: %d esperando, a primeira é %s (%s)"
                % ((agora - desde) // 60, len(esperando), esperando[0]["name"], esperando[0].get("espera")),
            )
    if not esperando or folga:
        estado.pop("cheia_desde", None), estado.pop("maquina_cheia", None)
    elif folga is False:
        desde = estado.setdefault("cheia_desde", agora)
        if agora - desde >= CHEIA_MINUTOS * 60:
            avisar_excecao(
                estado,
                "maquina_cheia",
                esperando[0]["name"],
                "máquina cheia há %d min com %d na Fila (%s)"
                % ((agora - desde) // 60, len(esperando), leitura.get("motivo")),
            )
    if json.dumps(estado, sort_keys=True) != antes:
        crew.write_text(arquivo("_gerente.json"), json.dumps(estado))


def conflito_por_frente(item):
    grupos = {}
    for pr in item.get("prs") or []:
        grupos.setdefault(chefes().caixa_de(pr.get("worker"), pr["repo"]), []).append(pr)
    textos = crew.module("crew_vigia").TEXTOS_COM_DADOS["pr_conflito"]
    base = {k: v for k, v in item.items() if k != "motivo"}
    return {
        caixa: dict(base, prs=prs, texto="PR em conflito: " + textos(dict(prs=prs))) for caixa, prs in grupos.items()
    }
