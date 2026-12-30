import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

from scripts.fabrica import estado, perguntas_spec, porteiro
from scripts.fabrica.achado import DA_CASA
from scripts.fabrica.agente import PERMISSOES
from scripts.fabrica.entrega import Recusa, Segredo, exigir_sem_segredo
from scripts.fabrica.sintese_mapa import conferir, fontes, selo
from scripts.freios import saida_utf8
from scripts.freios.github_api import Cliente, ErroDoGitHub

ETIQUETA = "agent:spec"
EM_ABERTO = estado.ESTADOS
DECIDIDO, FORA = "decisions so far", "out of scope"
ITEM = re.compile(r"(?:[-*+]|\d+\.)\s+")
LINK = re.compile(r"(?<![\w/])#(\d+)\b")
COMENTARIO = re.compile(r"<!--.*?-->", re.S)


def marca(numero):
    return f"<!-- spec-do-mapa:{numero} -->"


def itens(corpo, secao):
    achados, dentro = [], False
    for linha in COMENTARIO.sub("", corpo or "").splitlines():
        texto = linha.strip()
        if re.match(r"##?\s", texto):
            dentro = texto.lstrip("# ").casefold() == secao
        elif dentro and texto and not texto.startswith("#" * 3):
            if linha[0].isspace() and achados and not ITEM.match(texto):
                achados[-1] += f" {texto}"
            else:
                achados.append(ITEM.sub("", texto, count=1))
    return achados


def decisoes_do_mapa(repo, dados, cobertas, confirmadas=()):
    issues = [dados["mapa"], *dados["filhas"]]
    urls = {i["numero"]: f"https://github.com/{repo}/issues/{i['numero']}" for i in issues}
    origens = {url: n for n, url in urls.items()}
    origens.update((c["origem"], i["numero"]) for i in issues for c in i["comentarios"])
    abertas = []
    corpo = dados["mapa"]["body"]
    for linha in itens(corpo, DECIDIDO):
        refs = {int(n) for n in LINK.findall(linha)}
        links = re.findall(r"https?://[^\s)]+", linha)
        fontes = {origens[link] for link in links if link in origens}
        if (refs or fontes) and refs <= urls.keys() and set(links) <= origens.keys():
            cobertas.update(refs | fontes)
        elif (dados["mapa"]["numero"], linha) not in confirmadas:
            abertas.append(f"«{linha}» está sem link. Onde isso foi decidido?")
    for filha in dados["filhas"]:
        url = urls[filha["numero"]]
        if filha["numero"] not in cobertas and not any(url in linha for linha in itens(corpo, FORA)):
            abertas.append(f"[{filha['titulo']}]({url}) fechou sem linha no mapa. O que ficou decidido?")
    return abertas


def lista(linhas):
    return "\n".join("- " + linha.replace("\n", "\n  ") for linha in linhas) or "Nenhuma."


def montar(repo, dados, texto, execucao):
    mapa = dados["mapa"]
    spec, confirmadas = conferir(repo, dados, texto)
    cobertas = {n for n, _ in confirmadas}
    abertas = decisoes_do_mapa(repo, dados, cobertas, confirmadas)
    if not spec["implementacao_citada"]:
        abertas.append("A síntese de implementação não tem nenhuma decisão com link. O que já foi decidido?")
    dono = dict.fromkeys(spec["perguntas_dono"])
    chief = dict.fromkeys(abertas + spec["perguntas_chief"])
    perguntas = ""
    if dono or chief:
        perguntas = f"### Do dono\n\n{lista(dono)}\n\n### Do Chief\n\n{lista(chief)}"
    titulo = mapa["titulo"].translate(str.maketrans("[]", "()"))
    partes = [
        f"Saiu do mapa [{titulo}](https://github.com/{repo}/issues/{mapa['numero']}).",
        "## Problema\n\n" + spec["problema"],
        "## Solução\n\n" + spec["solucao"],
        "## Histórias de usuário\n\n" + spec["historias"],
        "## Decisões de implementação\n\n" + lista(spec["decisoes"]),
        "## Decisões de teste\n\n" + lista(spec["testes"] + spec["costuras"]),
        "## Fora do escopo\n\n" + lista([*itens(mapa["body"], FORA), spec["fora_do_escopo"]]),
        "## Notas adicionais\n\n" + spec["notas"],
    ]
    if perguntas:
        partes.append("Há perguntas no comentário da spec.\n" + perguntas_spec.registro(execucao, perguntas, dados))
    partes.append(marca(mapa["numero"]))
    corpo = "\n\n".join(partes) + "\n"
    return corpo, perguntas


def validar(corpo, perguntas):
    exigir_sem_segredo("spec", corpo + "\n" + perguntas)
    if (
        max(len(corpo), len(perguntas)) > 65536
        or corpo.count("<!-- spec-do-mapa:") != 1
        or corpo.count("<!-- perguntas-da-spec:") != bool(perguntas)
    ):
        raise Recusa("tamanho ou identificação da spec inválidos")


def etapa(filha):
    return next((um["name"] for um in filha.get("labels", []) if um["name"].startswith("wayfinder:")), None)


def pendencias(mapa, em_curso=False):
    rotulos = {um["name"] for um in mapa["labels"]}
    if "wayfinder:map" not in rotulos:
        return ["esta issue não é um mapa (falta a etiqueta wayfinder:map)"]
    if em_curso:
        if estado.ATIVA not in rotulos:
            return ["a reserva da geração foi retirada"]
        rotulos.remove(estado.ATIVA)
    return [f"etapa em aberto no mapa: {nome}" for nome in sorted(EM_ABERTO & rotulos)]


def filhas_abertas(filhas):
    achadas = []
    for filha in filhas:
        if filha["state"] != "closed":
            passo = etapa(filha)
            achadas.append(f"filha aberta: {filha['html_url']}" + (f" (etapa {passo})" if passo else ""))
    return achadas


def escreve(cliente, pessoa):
    try:
        dado = cliente.pedir("GET", f"collaborators/{pessoa['login']}/permission")
    except ErroDoGitHub:
        return False
    return (dado.get("user") or {}).get("id") == pessoa["id"] and dado["permission"] in PERMISSOES


def recusa_do_pedido(cliente, evento, mapa, ambiente):
    if ambiente.get("FABRICA_AGENTES") != porteiro.LIGADA:
        return "a Fábrica está desligada"
    if not escreve(cliente, evento["sender"]):
        return "quem pôs a etiqueta não tem escrita no repositório"
    if not escreve(cliente, mapa["user"]):
        return "quem escreveu o mapa não tem escrita no repositório"
    return None


def spec_existente(cliente, numero):
    pagina = 1
    while True:
        lote = cliente.pedir("GET", f"issues?state=all&per_page=100&page={pagina}")
        for um in lote:
            if (
                (perguntas_spec.robo(um) or um.get("author_association") in DA_CASA)
                and not um.get("pull_request")
                and marca(numero) in (um.get("body") or "")
            ):
                return um
        if len(lote) < 100:
            return None
        pagina += 1


def redacao(ambiente):
    falha = ambiente.get("FALHA_SPEC")
    if falha:
        motivos = {
            "cota": "cota acabou; reponha `agent:spec` após o reset",
            "tempo": "tempo esgotado",
            "formato": "formato inválido",
        }
        raise Recusa(motivos.get(falha, "outra falha de redação"))
    arquivo = Path(ambiente.get("PASTA_SPEC", ambiente["RUNNER_TEMP"]), "spec.json")
    if not arquivo.is_file() or arquivo.is_symlink():
        raise Recusa("outra falha de redação")
    try:
        return json.loads(arquivo.read_bytes())
    except ValueError as erro:
        raise Recusa("formato inválido") from erro


def publicar(cliente, mapa, dados, ambiente):
    if selo(dados) != ambiente.get("SELO"):
        raise Recusa("o mapa ou a resolução de uma filha mudou")
    texto = redacao(ambiente)
    titulo = f"Spec: {mapa['title']}"
    exigir_sem_segredo("título", titulo)
    corpo, perguntas = montar(cliente.repositorio, dados, texto, ambiente["GITHUB_RUN_ID"])
    validar(corpo, perguntas)
    nova = cliente.pedir("POST", "issues", {"title": titulo, "body": corpo})
    perguntas_spec.comentar(cliente, nova["number"], perguntas)
    return f"Spec criada: https://github.com/{cliente.repositorio}/issues/{nova['number']}"


def preparar(cliente, mapa, dados, ambiente):
    pasta = Path(ambiente["RUNNER_TEMP"])
    (pasta / "mapa.json").write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    estado.via_api(cliente.pedir, mapa["number"], {r["name"] for r in mapa["labels"]}, estado.ATIVA)
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print(f"selo={selo(dados)}", file=saida)


def responder(cliente, evento, mapa, ambiente):
    fase = ambiente["FASE"]
    motivo = ambiente.get("RECUSA") or recusa_do_pedido(cliente, evento, mapa, ambiente)
    if motivo:
        raise Recusa(motivo)
    if mapa["state"] != "open" or mapa.get("pull_request"):
        raise Recusa("o mapa não está aberto")
    numero = mapa["number"]
    motivos = pendencias(mapa, fase == "publicar")
    if motivos:
        raise Recusa("\n\n" + lista(motivos))
    existente = spec_existente(cliente, numero)
    if existente:

        def reconstruir(execucao):
            filhas = cliente.todas(f"issues/{numero}/sub_issues")
            dados = fontes(cliente, mapa, [f for f in filhas if f["number"] != existente["number"]])
            texto = perguntas_spec.recuperar(cliente.repositorio, execucao, redacao)
            saida = montar(cliente.repositorio, dados, texto, execucao)
            validar(*saida)
            return saida

        link = f"https://github.com/{cliente.repositorio}/issues/{existente['number']}"
        return f"A spec deste mapa já existe: {link}" + perguntas_spec.retomar(cliente, existente, reconstruir)
    filhas = cliente.todas(f"issues/{numero}/sub_issues")
    if abertas := filhas_abertas(filhas):
        raise Recusa("\n\n" + lista(abertas))
    dados = fontes(cliente, mapa, filhas)
    if fase == "preparar":
        return preparar(cliente, mapa, dados, ambiente)
    return publicar(cliente, mapa, dados, ambiente)


def resposta_da_spec(cliente, evento, mapa, ambiente):
    try:
        return responder(cliente, evento, mapa, ambiente)
    except Segredo:
        return "Não gerei a spec: possível segredo no material."
    except Recusa as erro:
        if ambiente.get("FALHA_SPEC") == "cota":
            return f"Não gerei a spec: {erro}."
        return f"Não gerei a spec: {erro}. Resolva e ponha `{ETIQUETA}` de novo."


def rodar(ambiente, cliente, fase):
    evento = json.loads(Path(ambiente["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    if evento.get("action") != "labeled" or evento["label"]["name"] != ETIQUETA:
        return
    if ambiente.get("GITHUB_RUN_ATTEMPT", "1") != "1" or fase not in ("preparar", "publicar"):
        return
    numero = evento["issue"]["number"]
    mapa = cliente.pedir("GET", f"issues/{numero}")
    rotulos = {r["name"] for r in mapa["labels"]}
    try:
        if ETIQUETA not in rotulos:
            return
        resposta = resposta_da_spec(cliente, evento, mapa, dict(ambiente, FASE=fase))
    finally:
        if fase == "publicar" and estado.ATIVA in rotulos:
            cliente.pedir("DELETE", f"issues/{numero}/labels/{estado.ATIVA}")
    if resposta:
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": f"{resposta}\n\n<!-- factory:status -->"})
        cliente.pedir("DELETE", f"issues/{numero}/labels/{quote(ETIQUETA, safe='')}")


if __name__ == "__main__":
    saida_utf8.configurar()
    try:
        rodar(os.environ, Cliente(os.environ), sys.argv[1])
    except ErroDoGitHub as erro:
        sys.exit(f"✗ {erro}")
