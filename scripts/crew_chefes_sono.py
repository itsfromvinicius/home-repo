import json
import os

Fail = None
crew = None

PARADA_MINUTOS = 20
ABRINDO_MINUTOS = 3
FECHANDO_SEGUNDOS = 5
MEMORIA_GIB = 1
MODELO = "claude-bridge/claude-sonnet-5-6:medium"
GUIAS = (".agents/skills/chief-of-staff/SKILL.md", "docs/chefes/guia.md")
ACORDAM = (".inbox.taken", ".inbox")


def chefes():
    return crew.module("crew_chefes")


def arquivo(chefe):
    return chefes().arquivo(chefe + ".sono.json")


def marca(chefe):
    return crew.file_state(arquivo(chefe))


def trancado(chefe):
    return crew.module("crew_fila").trancar(arquivo(chefe), "chefes", "%s está abrindo ou fechando" % chefe)


def dorme(chefe):
    sono = marca(chefe)
    return bool(sono) and (not sono.get("abrindo") or crew.minutes_since(sono["abrindo"]) < ABRINDO_MINUTOS)


def deitar(chefe):
    if not marca(chefe):
        crew.write_text(arquivo(chefe), json.dumps(dict(desde=crew.now())))


def tirar_a_marca(chefe):
    if os.path.exists(arquivo(chefe)):
        os.remove(arquivo(chefe))


def tem_recado(chefe):
    if crew.module("crew_falas").a_entregar(chefe):
        return True
    return any(
        crew.file_text(caminho).strip()
        for sufixo in ACORDAM
        if os.path.exists(caminho := chefes().arquivo(chefe + sufixo))
    )


def comando(chefe):
    lidos = (*GUIAS, "docs/chefes/%s.md" % chefe)
    faltam = [guia for guia in lidos if not os.path.exists(os.path.join(crew.ROOT, guia))]
    if faltam:
        raise Fail("chefes", "%s não abre sem %s" % (chefe, " e ".join(faltam)))
    guias = " ".join("--append-system-prompt %s" % guia for guia in lidos)
    return "pi --session-id %s --model %s --approve %s --append-system-prompt 'Você é o %s.'" % (
        chefe,
        MODELO,
        guias,
        chefe,
    )


def abrir_o_pi(chefe):
    ordem = comando(chefe)
    crew.write_text(
        chefes().arquivo(chefe + ".troca.json"), json.dumps(crew.file_state(chefes().arquivo("chief.troca.json")))
    )
    chefia = crew.module("crew_chief")
    aba = crew.herdr(
        "pane",
        "tab",
        "create",
        "--workspace",
        chefia.workspace_do(chefia.visto().get("pane")),
        "--cwd",
        os.path.normpath(crew.ROOT),
        "--label",
        chefe,
        "--no-focus",
        *crew.os_dois("CHEFE", chefe),
        *crew.passthrough(),
    )
    painel = crew.find(aba, ("pane_id",))
    crew.herdr("agent", "pane", "run", painel, ordem)
    return painel


def esperar_a_vez(chefe):
    outra = next((c for c in chefes().FRENTES if c != chefe and marca(c).get("abrindo") and dorme(c)), None)
    if outra:
        raise Fail(
            "chefes", "%s espera %s acabar de abrir; abre sozinho quando houver recado na caixa" % (chefe, outra)
        )
    livre = crew.module("crew_pesado").memoria_livre_gib()
    if livre < MEMORIA_GIB:
        raise Fail(
            "chefes",
            "%s espera memória: %.1f GiB livres, e abrir pede %d; abre sozinho quando houver recado na caixa"
            % (chefe, livre, MEMORIA_GIB),
        )


def acordar(chefe):
    with trancado(chefe):
        sono = marca(chefe)
        if not sono or sono.get("abrindo"):
            return None
        esperar_a_vez(chefe)
        crew.write_text(arquivo(chefe), json.dumps(dict(sono, abrindo=crew.now())))
        return abrir_o_pi(chefe)


def abrir(chefe):
    if chefes().de_pe(chefe):
        raise Fail("chefes", "%s já está de pé" % chefe)
    if not crew.file_state(chefes().arquivo("chief.troca.json")):
        raise Fail("chefes", "o passo 1 vem antes: ligue com `crew.py troca ligar`")
    if marca(chefe) and not dorme(chefe):
        tirar_a_marca(chefe)
    deitar(chefe)
    painel = acordar(chefe)
    if not painel:
        raise Fail("chefes", "%s já está abrindo" % chefe)
    return painel


def parada(chefe):
    estado = crew.file_state(chefes().arquivo(chefe + ".json"))
    return (
        estado.get("state") == "idle"
        and crew.minutes_since(estado.get("at")) >= PARADA_MINUTOS
        and not tem_recado(chefe)
    )


def adormecer(chefe):
    with trancado(chefe):
        if not parada(chefe):
            return
        deitar(chefe)
        crew.module("crew_chief").fechar(crew.file_state(chefes().arquivo(chefe + ".json")).get("pane"))
        prazo = crew.time.time() + FECHANDO_SEGUNDOS
        while chefes().de_pe(chefe) and crew.time.time() < prazo:
            crew.time.sleep(0.2)
        if chefes().de_pe(chefe):
            tirar_a_marca(chefe)
            raise Fail("chefes", "%s não fechou para dormir" % chefe)


def cuidar(chefe):
    sono = marca(chefe)
    if sono.get("abrindo"):
        if chefes().de_pe(chefe) or not dorme(chefe):
            tirar_a_marca(chefe)
    elif sono:
        if tem_recado(chefe):
            acordar(chefe)
    elif chefes().de_pe(chefe) and parada(chefe):
        adormecer(chefe)


def rodada():
    erros = []
    for chefe in chefes().FRENTES:
        try:
            cuidar(chefe)
        except (Fail, OSError, ValueError) as e:
            erros.append("%s: %s" % (chefe, getattr(e, "error", e)))
    return "; ".join(erros)
