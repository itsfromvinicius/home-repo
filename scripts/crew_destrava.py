import json
import os
import sys
import threading

Fail = None
crew = None

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESPOSTAS_S = 30
VARRER_A_CADA = 10
MARCA = "<!-- fabrica:decisao-respondida {} -->"


def fabrica():
    if RAIZ not in sys.path:
        sys.path.append(RAIZ)
    from scripts.fabrica import paradas_do_dono
    from scripts.freios.github_api import ErroDoGitHub

    return paradas_do_dono, paradas_do_dono.estado, ErroDoGitHub


def decisoes():
    return crew.module("crew_decisoes")


def feitas():
    return [d for d in crew.decisions().values() if d.get("destrava")]


def avisar(texto):
    decisoes().ao_chief("[destrava] " + texto, dict(worker="chief"))


def onde(cliente, numero):
    return f"{cliente.repositorio.split('/')[1]}#{numero}"


def arquivo_dos_avisos():
    return os.path.join(crew.STATE, "destrava.json")


def avisados():
    try:
        with open(arquivo_dos_avisos(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guardar_avisados(dados):
    os.makedirs(crew.STATE, exist_ok=True)
    novo = arquivo_dos_avisos() + ".novo"
    with open(novo, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
    os.replace(novo, arquivo_dos_avisos())


def ja_na_tela(chave, titulo):
    vivas = [d for d in feitas() if d["destrava"]["chave"] == chave and d.get("status") != "closed"]
    velhas = [d for d in vivas if d.get("status") == "open" and d["question"] != titulo]
    for d in velhas:
        decisoes().gravar_se(d["id"], "status", "open", status="closed", reason="o texto da pergunta mudou")
    return len(vivas) > len(velhas)


def perguntar(repositorio, caso, numero):
    ficha = dict(caso["ficha"])
    if ja_na_tela(caso["chave"], ficha["titulo"]):
        return
    ficha.update(question=ficha["titulo"], recommend=ficha["recomendada"])
    rotulo = {} if "link" in ficha else dict(rotulo=f"#{numero}")
    ficha.setdefault("link", f"https://github.com/{repositorio}/issues/{numero}")
    ficha["destrava"] = dict(chave=caso["chave"], caso=caso["caso"], numero=numero, sha=caso["sha"], **rotulo)
    crew.module("crew_conversa").register("chief", "home-repo", ficha, "dono")


def ja_respondida(numero):
    return any(d["destrava"]["numero"] == numero and d.get("status") == "answered" for d in feitas())


def examinar(cliente, item, conferida):
    paradas_do_dono = fabrica()[0]
    if not conferida:
        return "a tela não confere quem responde (falta --conversa)"
    caso = paradas_do_dono.classificar(cliente, item)
    if isinstance(caso, str):
        return caso
    perguntar(cliente.repositorio, caso, item["number"])
    return caso


def retirar(acabou):
    for d in feitas():
        if d.get("status") == "open" and acabou(d["destrava"]):
            decisoes().gravar_se(d["id"], "status", "open", status="closed", reason="a parada acabou ou mudou")


def varrer(cliente, conferida=True):
    paradas_do_dono, _, erro_do_github = fabrica()
    vivas, sem_leitura, antes, agora = set(), set(), avisados(), {}
    abertas = paradas_do_dono.paradas(cliente)
    numeros = {item["number"] for item in abertas}
    retirar(lambda info: info["numero"] not in numeros)
    for item in abertas:
        numero = item["number"]
        try:
            caso = examinar(cliente, item, conferida)
        except (erro_do_github, OSError) as e:
            sys.stderr.write("destrava: #%s: %s\n" % (numero, e))
            sem_leitura.add(numero)
            continue
        except Exception as e:
            sem_leitura.add(numero)
            caso = f"a leitura da parada quebrou ({type(e).__name__})"
        if not isinstance(caso, str):
            vivas.add(caso["chave"])
        elif caso != paradas_do_dono.SIM_REGISTRADO or not ja_respondida(numero):
            agora[str(numero)] = caso
            if antes.get(str(numero)) != caso:
                avisar(f"{onde(cliente, numero)} está com needs-a-human e não virou pergunta ao dono: {caso}")
    retirar(lambda info: info["chave"] not in vivas and info["numero"] not in sem_leitura)
    guardar_avisados(agora)


def comentar_uma_vez(cliente, numero, marca, texto):
    confiaveis = fabrica()[0].confiaveis(cliente.todas(f"issues/{numero}/comments"))
    if not any(marca in (um["body"] or "") for um in confiaveis):
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": f"{marca}\n{texto}"})


def retirar_etiqueta(cliente, numero):
    estado = fabrica()[1]
    if estado.PESSOA in fabrica()[0].etiquetas(cliente.pedir("GET", f"issues/{numero}")):
        cliente.pedir("DELETE", f"issues/{numero}/labels/{estado.PESSOA}")


def pedida_desde(cliente, numero, etiqueta, desde):
    quando = decisoes().hora(desde)
    return any(
        um["event"] == "labeled" and um["label"]["name"] == etiqueta and decisoes().hora(um["created_at"]) >= quando
        for um in cliente.todas(f"issues/{numero}/events")
    )


def pedir_atualizacao(cliente, d, escolha, data):
    estado, numero = fabrica()[1], d["destrava"]["numero"]
    marca = MARCA.format(d["destrava"]["chave"])
    corpo = cliente.pedir("GET", f"pulls/{numero}")["body"] or ""
    if marca not in corpo:
        novo = f"{corpo}\n\n## Resposta do dono\n\n{marca}\n«{escolha}», {data}.\n"
        cliente.pedir("PATCH", f"pulls/{numero}", {"body": novo})
    retirar_etiqueta(cliente, numero)
    if not pedida_desde(cliente, numero, estado.ATUALIZAR, d["comecou_at"]):
        cliente.pedir("POST", f"issues/{numero}/labels", {"labels": [estado.ATUALIZAR]})


def dar_o_sim(cliente, d, escolha, data):
    sim, info = crew.module("crew_sim"), d["destrava"]
    fala = f"{escolha} ({data}, pela tela de Decisões)"
    if info["caso"] == "merge":
        sim.registrar_sim(cliente, info["numero"], fala, info["sha"])
        return
    if sim.publicar_entrega(cliente, info["numero"], fala, info["sha"]):
        return
    if not fabrica()[0].foi_publicado(cliente, info["numero"], info["sha"]):
        raise sim.Recusa("a entrega já não espera o sim de publicar")
    retirar_etiqueta(cliente, info["numero"])


def seguir(cliente, d, escolha):
    paradas_do_dono, info = fabrica()[0], d["destrava"]
    numero, data = info["numero"], decisoes().hora(d["answered_at"]).strftime("%d/%m/%Y")
    marca = MARCA.format(info["chave"])
    if escolha == paradas_do_dono.NAO and info["caso"] in ("merge", "fluxo"):
        comentar_uma_vez(cliente, numero, marca, f"O dono respondeu «{escolha}» em {data}. Fica parada.")
        avisar(f"o dono respondeu «{escolha}» em {onde(cliente, numero)}; ficou parada")
        return False
    if info["caso"] == "produto":
        pedir_atualizacao(cliente, d, escolha, data)
    elif info["caso"] == "prototipo":
        retirar_etiqueta(cliente, numero)
        comentar_uma_vez(cliente, numero, marca, f"Escolha do dono: «{escolha}», {data}.")
        avisar(f"o dono escolheu o protótipo de {onde(cliente, numero)}; está registrado na issue")
    else:
        dar_o_sim(cliente, d, escolha, data)
    return True


def ponta_mudou(cliente, d):
    info = d["destrava"]
    if info["caso"] not in ("merge", "produto"):
        return False
    pr = cliente.pedir("GET", f"pulls/{info['numero']}")
    ja_escrita = MARCA.format(info["chave"]) in (pr.get("body") or "")
    return pr["head"]["sha"] != info["sha"] and not ja_escrita


def anotar(d, **campos):
    return decisoes().gravar_se(d["id"], "answered_at", d["answered_at"], **campos)


def recusada(cliente, d, erro, definitiva):
    if not d.get("recusada_at"):
        avisar(f"{d['id']}: não deu para destravar {onde(cliente, d['destrava']['numero'])}: {erro}")
    anotar(d, recusada_at=d.get("recusada_at") or crew.now(), **(dict(aplicada=d["answered_at"]) if definitiva else {}))


def concluir(cliente, d, escolha):
    numero = d["destrava"]["numero"]
    if cliente.pedir("GET", f"issues/{numero}")["state"] != "open":
        anotar(d, aplicada=d["answered_at"])
        return
    if ponta_mudou(cliente, d):
        anotar(d, status="closed", reason="commit novo depois da pergunta")
        avisar(f"{d['id']}: commit novo em {onde(cliente, numero)}; a resposta não foi aplicada e a pergunta volta")
        return
    comecou = d.get("comecou_at") or crew.now()
    if not anotar(d, comecou_at=comecou, entrega="feita"):
        return
    destravou = seguir(cliente, dict(d, comecou_at=comecou), escolha)
    anotar(d, aplicada=d["answered_at"], recusada_at=None, destravada_at=crew.now() if destravou else None)


def aplicar_uma(cliente, d):
    sim = crew.module("crew_sim")
    if d.get("observacao") and d.get("texto_no_chief") != d["answered_at"]:
        avisar(f"o dono escreveu em {d['id']} ({onde(cliente, d['destrava']['numero'])}): {d['observacao']}")
        anotar(d, texto_no_chief=d["answered_at"])
    if d.get("via") != "pagina" or not d.get("opcao"):
        avisar(f"{d['id']} foi respondida sem escolha conferida na tela; nada foi aplicado: {d.get('answer')}")
        anotar(d, aplicada=d["answered_at"], entrega="feita")
        return
    try:
        concluir(cliente, d, d["opcao"])
    except sim.Recusa as e:
        recusada(cliente, d, e, True)
    except Exception as e:
        recusada(cliente, d, f"{type(e).__name__}: {e}", False)


def esperou(d):
    return decisoes().segundos_desde(d["answered_at"]) >= decisoes().GRACA_S


def aplicar(cliente):
    for d in feitas():
        if d.get("status") == "answered" and d.get("aplicada") != d["answered_at"] and esperou(d):
            aplicar_uma(cliente, d)


def uma_volta(volta, conferida):
    cliente = crew.module("crew_volta").conectar()
    if not cliente:
        raise OSError("o origin deste clone não é um repositório do GitHub")
    if volta % VARRER_A_CADA == 0:
        varrer(cliente, conferida)
    if conferida:
        aplicar(cliente)


def girar(parar, conferida):
    volta = 0
    while not parar.is_set():
        try:
            uma_volta(volta, conferida)
        except Exception as e:
            sys.stderr.write("destrava: %s: %s\n" % (type(e).__name__, getattr(e, "error", e)))
        volta += 1
        parar.wait(RESPOSTAS_S)


def ligar(parar, conferida):
    fio = threading.Thread(target=girar, args=(parar, conferida), daemon=True)
    fio.start()
    return fio
