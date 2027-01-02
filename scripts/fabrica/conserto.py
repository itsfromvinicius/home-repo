import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import (
    depois_das_revisoes,
    prova_de_tela,
    prova_pedida,
    registro_do_revisor,
    reserva_pr,
    rigor,
    travas,
    ultima_revisao,
)
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.fabrica.entrega import git, mexidos_no_conserto
from scripts.fabrica.observador import Alvo, executar
from scripts.freios import sim_no_pedido
from scripts.freios.github_api import Cliente, ler_pr
from scripts.freios.registro_da_pr import (
    com_veredito,
    de_seguranca,
    do_head_de,
    ler_registro,
    textos_do_registro,
    veredito_que_reprova,
)
from scripts.freios.registro_texto import valores_de

ENTREGA = Path("/tmp/delivery/pr-reply.md")
LINHA = re.compile(r"^- Achado (\d+):")
FECHADO = re.compile(r"^- Achado \d+: fechado \| Commit: ([0-9a-f]{7,40}) \| (Teste|Prova): (\S.*)$")
TESTE = re.compile(f"{prova_pedida.DE_PYTHON}|{prova_pedida.DE_TELA}")
MUDANCA = re.compile(r"(?m)^- Trava: ((?:aperta|afrouxa|neutra): .*)$")
SO_DEPOIS = "- Só depois do merge:"
PEDE_REVISAO, PEDE_TESTE = 5, 4
MAXIMO = 10
RECUSADO = 3


class Fecho(NamedTuple):
    commit: str
    tipo: str
    prova: str


class Conserto(NamedTuple):
    fechos: dict
    commits: tuple
    medidos: tuple = ()
    segunda: bool = False

    def fecho(self, posicao):
        dito = self.fechos.get(posicao)
        return dito if dito and sum(c.startswith(dito.commit) for c in self.commits) == 1 else None


def ler_resposta(texto):
    achadas = {}
    for linha in texto.replace("`", "").splitlines():
        if dita := LINHA.match(linha):
            achadas.setdefault(int(dita[1]), []).append(FECHADO.match(linha.rstrip()))
    return {n: Fecho(*ditas[0].groups()) for n, ditas in achadas.items() if len(ditas) == 1 and ditas[0]}


def testes_citados(fechos):
    citados = [f.prova for f in fechos.values() if f.tipo == "Teste" and TESTE.fullmatch(f.prova)]
    return list(dict.fromkeys(citados))[:MAXIMO]


def falhava_e_passa(teste, inicial, ponta):
    try:
        if "/" in teste:
            return prova_de_tela.falhava_e_passa(teste, inicial, ponta)
        antes = executar(inicial, "", Alvo(teste, ponta))[1]
        return antes == "asserção" and executar(ponta, "", Alvo(teste, ponta))[1] == "passou"
    except subprocess.CalledProcessError:
        return False


def medir_prova(teste, base, ponta):
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as eco:
        try:
            if "/" in teste:
                antes, depois = prova_de_tela.medir(teste, base, ponta, eco)
            else:
                antes = executar(base, "", Alvo(teste, ponta, eco))[1]
                depois = executar(ponta, "", Alvo(teste, ponta, eco))[1]
        except subprocess.CalledProcessError:
            antes = depois = "erro"
        eco.seek(0)
        return {"antes": antes, "depois": depois, "saida": prova_pedida.saida_publica(eco.read())}


def medir_provas(resposta, ponta):
    citados = prova_pedida.citados(resposta)
    if not citados:
        return {}
    base = os.environ.get("BASE_DA_PROVA") or git("merge-base", "refs/remotes/origin/main", ponta).strip()
    return {teste: medir_prova(teste, base, ponta) for teste in citados}


def falta_no_fecho(posicao, achado, feito):
    fecho = feito.fecho(posicao)
    if not fecho:
        return f"o achado {posicao} foi recusado ou ficou sem resposta com commit deste conserto"
    if achado.perigo >= PEDE_TESTE and (fecho.tipo != "Teste" or fecho.prova not in feito.medidos):
        return f"o achado {posicao} tem Perigo {achado.perigo} e não traz teste que falhava antes e passa agora"
    return None


def sem_achado(registro):
    if valores_de(textos_do_registro(registro), "Veredito") != ["CLEAN"]:
        return None
    return "o parecer deste commit não tinha achado: o código novo do conserto pede revisão"


def seguranca_sem_fecho(registro, feito):
    for n, achado in enumerate(ler_registro(registro)[1], 1):
        if de_seguranca(achado) and (feito.segunda or achado.perigo < PEDE_REVISAO):
            if falta_no_fecho(n, achado, feito):
                return True
    return False


def falta(registro, feito):
    if valores_de(textos_do_registro(registro), "Veredito") == ["CLEAN"]:
        return None
    ditas, achados, erros = ler_registro(registro)
    if erros or not achados or ditas != [len(achados)]:
        return "não consegui ler todos os achados do parecer"
    motivos = (
        falta_no_fecho(n, achado, feito)
        for n, achado in enumerate(achados, 1)
        if achado.conserta or de_seguranca(achado)
    )
    return next(filter(None, motivos), None)


def parecer_de(registros, head):
    do_head = [r for r in registros if do_head_de(com_veredito([r]), head)]
    oficiais = [r for r in do_head if getattr(r, "revisao_do_dono", None) == head]
    reprovam = [r for r in registros if veredito_que_reprova(com_veredito([r]), head)]
    if not reprovam:
        return oficiais[-1] if oficiais else None
    return reprovam[0] if len(reprovam) == 1 and reprovam[0] in oficiais else None


def commits_do_conserto(inicial, ponta):
    return git("rev-list", "--no-merges", ponta, f"^{inicial}", "^refs/remotes/origin/main").split()


def dispensa(ambiente, regra):
    cliente, numero = Cliente(ambiente), ambiente["PR_NUMBER"]
    return regra(cliente, numero, ler_pr(cliente, numero))


def registrar(ambiente, registro, provas=""):
    textos = textos_do_registro(registro)
    campos = {nome: valores_de(textos, nome)[-1] for nome in ("Risco", "Muda o produto", "Exige pessoa")}
    pessoa = (
        "sim" if SO_DEPOIS in registro and not dispensa(ambiente, sim_no_pedido.adia_prova) else campos["Exige pessoa"]
    )
    achados, nota = Path("/tmp/achados.json"), Path("/tmp/achados.md")
    achados.write_text("[]", encoding="utf-8")
    nota.write_text(
        f"Sem segunda revisão. Parecer de {ambiente['HEAD_SHA']}; cada achado que segura a PR tem resposta "
        f"com commit deste conserto. Os checks deste commit continuam obrigatórios.{provas}",
        encoding="utf-8",
    )
    comando = [sys.executable, "-m", "scripts.freios.registrar_na_pr", "revisao", "--publicar"]
    comando += ["--pr", ambiente["PR_NUMBER"], "--head", ambiente["LEFT_SHA"], "--autor", "agent-implement-pr"]
    comando += ["--revisor", f"conserto conferido (execução {ambiente['GITHUB_RUN_ID']})", "--risco", campos["Risco"]]
    comando += ["--muda-produto", campos["Muda o produto"], "--exige-pessoa", pessoa]
    comando += sim_no_pedido.porta_herdada([textos])
    comando += ["--achados", str(achados), "--nota", str(nota)]
    dito = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", check=False).stdout
    if "Publicado; " not in dito:
        raise registro_do_revisor.Recusa("o registrador não confirmou a publicação")


def de_teste_da_suite(ponta, nome):
    return ultima_revisao.de_teste(nome) or (ultima_revisao.de_tela(nome) and prova_de_tela.roda_na_suite(ponta, nome))


def recusar_fora_do_teste(ambiente):
    cliente, numero, head = (Cliente(ambiente), ambiente["PR_NUMBER"], ambiente["HEAD_SHA"])
    mexidos = mexidos_no_conserto(head, ambiente["LEFT_SHA"])
    fora = [nome for nome in mexidos if not de_teste_da_suite(ambiente["LEFT_SHA"], nome)]
    if not fora:
        return False
    dados = ler_pr(cliente, numero)
    origem = prova_pedida.origem_do_conserto(cliente, numero, dados, head) if dados["head"] == head else None
    if not origem:
        return False
    nomes = ", ".join(re.sub(r"[^\w./-]", "?", nome) for nome in fora[:MAXIMO])
    motivo = f"o pedido de prova só aceita arquivo de teste, e o conserto mexeu em {nomes}: nada foi publicado"
    corpo = {"commit_id": head, "event": "COMMENT", "body": prova_pedida.recusa(origem, motivo, {})}
    cliente.pedir("POST", f"pulls/{numero}/reviews", corpo)
    return True


def avisar(ambiente):
    if recusar_fora_do_teste(ambiente):
        sys.exit(RECUSADO)
    mexidos = mexidos_no_conserto(ambiente["HEAD_SHA"], ambiente["LEFT_SHA"])
    decide = any(map(sim_no_pedido.decide_a_mescla, mexidos))
    if not (decide or travas.muda_trava(mexidos)) or dispensa(ambiente, sim_no_pedido.cobre):
        return
    ditas = MUDANCA.findall(ENTREGA.read_text(encoding="utf-8", errors="replace")) if ENTREGA.is_file() else []
    frase = re.sub(r"[^\w ,.:;()/-]", "", ditas[-1])[:200] if ditas else "o robô não disse; leia o diff"
    texto = f"<!-- fabrica:sim-do-conserto -->\nO que muda: {frase}\n\nEste conserto só mescla com o sim do dono."
    Cliente(ambiente).pedir("POST", f"issues/{ambiente['PR_NUMBER']}/comments", {"body": texto})


def dizer_por_que_nao(ambiente, motivo, aberta):
    texto = f"Este conserto não dispensa revisão: {motivo}. Se a segunda já foi usada, a PR vai ao chief."
    if aberta:
        marca = travas.SEGURANCA_ABERTA.format(ambiente["LEFT_SHA"])
        texto = f"{marca}\nO conserto não fechou um achado de segurança. A PR para e vai ao chief, sem o detalhe aqui."
    Cliente(ambiente).pedir("POST", f"issues/{ambiente['PR_NUMBER']}/comments", {"body": texto})


def decidir(ambiente):
    cliente, inicial, ponta = (Cliente(ambiente), ambiente["HEAD_SHA"], ambiente["LEFT_SHA"])
    dados = ler_pr(cliente, ambiente["PR_NUMBER"])
    if dados["head"] != ponta:
        return print("a PR recebeu outro commit: o conserto não libera nada")
    origem = prova_pedida.origem_do_conserto(cliente, ambiente["PR_NUMBER"], dados, inicial)
    provas = json.loads(ambiente.get("MEDIDOS") or "{}").get("provas", {})
    if origem and (feito := prova_pedida.da_pessoa(cliente, ambiente["PR_NUMBER"], dados, origem)):
        return decidir_da_pessoa(cliente, ambiente, dados, (origem, feito, provas))
    registro = parecer_de(dados["registros"], origem or inicial)
    medidas = json.loads(ambiente.get("MEDIDOS") or "{}")
    motivo, aberta = "não há parecer único do commit que o conserto recebeu", False
    sem_teste = ultima_revisao.sem_teste_na_segunda(registro or "")
    if registro:
        fechos = ler_resposta(ENTREGA.read_text(encoding="utf-8", errors="replace"))
        medidos = medidas.get("fechos", [])
        commits = commits_do_conserto(inicial, ponta)
        segunda = ultima_revisao.foi_a_segunda(dados["registros"]) or rigor.grave_na_segunda(
            dados["registros"], inicial
        )
        feito = Conserto(fechos, commits, medidos, segunda)
        motivo = (None if origem else sem_achado(registro)) or falta(registro, feito)
        aberta = bool(motivo) and seguranca_sem_fecho(registro, feito)
        motivo = motivo or (None if segunda else ultima_revisao.segunda_pedida(registro))
    reserva_pr.main(dict(ambiente, PONTA=ponta), ["vigiar"])
    if origem and registro and (motivo := motivo or prova_pedida.reprovada(provas)) and not aberta:
        corpo = {"commit_id": ponta, "event": "COMMENT", "body": prova_pedida.recusa(origem, motivo, provas)}
        return cliente.pedir("POST", f"pulls/{ambiente['PR_NUMBER']}/reviews", corpo)
    if motivo:
        dizer_por_que_nao(ambiente, motivo, aberta)
    if sem_teste:
        return registro_do_revisor.parar_sem_prova(ambiente, sem_teste)
    if motivo:
        return None
    registrar(dict(ambiente, HEAD_SHA=origem or inicial), registro, prova_pedida.linhas_da_prova(provas))
    return liberar(ambiente)


def liberar(ambiente):
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print(f"liberado={ambiente['LEFT_SHA']}", file=saida)


def decidir_da_pessoa(cliente, ambiente, dados, caso):
    origem, feito, provas = caso
    numero, ponta = ambiente["PR_NUMBER"], ambiente["LEFT_SHA"]
    reserva_pr.main(dict(ambiente, PONTA=ponta), ["vigiar"])
    if depois_das_revisoes.seguranca_aberta(feito):
        texto = f"{travas.SEGURANCA_ABERTA.format(ponta)}\nA PR para e vai ao chief, sem o detalhe aqui."
        return cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
    if motivo := prova_pedida.reprovada(provas):
        corpo = {"commit_id": ponta, "event": "COMMENT", "body": prova_pedida.recusa(origem, motivo, provas)}
        return cliente.pedir("POST", f"pulls/{numero}/reviews", corpo)
    extra = ("conserto conferido", prova_pedida.linhas_da_prova(provas))
    depois_das_revisoes.dizer_o_que_muda(cliente, numero, feito)
    if not depois_das_revisoes.publicar(ambiente, dados, feito, extra):
        raise registro_do_revisor.Recusa("o registrador não confirmou a publicação")
    return liberar(ambiente)


def base_da_pessoa(ambiente):
    cliente, numero, inicial = (Cliente(ambiente), ambiente["PR_NUMBER"], ambiente["HEAD_SHA"])
    dados = ler_pr(cliente, numero)
    tentativa = prova_pedida.anterior(dados["registros"], inicial)
    if not (feito := prova_pedida.da_pessoa(cliente, numero, dados, tentativa.origem if tentativa else inicial)):
        return
    with open(ambiente["GITHUB_ENV"], "a", encoding="utf-8") as saida:
        print(f"BASE_DA_PROVA={com_a_principal(feito.revisado, ambiente['LEFT_SHA'])}", file=saida)


def com_a_principal(revisado, ponta):
    principal = git("merge-base", "refs/remotes/origin/main", ponta).strip()
    try:
        if not git("rev-list", "--ignore-missing", "--max-count=1", revisado):
            git("fetch", "--quiet", "--no-tags", "origin", revisado)
        arvore = git("merge-tree", "--write-tree", "-X", "ours", revisado, principal).split()[0]
    except subprocess.CalledProcessError:
        return revisado
    quem = ["-c", f"user.name={IDENTIDADE['GIT_COMMITTER_NAME']}"]
    quem += ["-c", f"user.email={IDENTIDADE['GIT_COMMITTER_EMAIL']}"]
    return git(*quem, "commit-tree", arvore, "-p", revisado, "-m", "base da prova").strip()


def medir(ambiente):
    resposta = ENTREGA.read_text(encoding="utf-8", errors="replace")
    citados = testes_citados(ler_resposta(resposta))
    bons = [t for t in citados if falhava_e_passa(t, ambiente["HEAD_SHA"], ambiente["LEFT_SHA"])]
    medidas = {"fechos": bons, "provas": medir_provas(resposta, ambiente["LEFT_SHA"])}
    with open(ambiente["GITHUB_OUTPUT"], "a", encoding="utf-8") as saida:
        print("medidos=" + json.dumps(medidas), file=saida)


if __name__ == "__main__":
    acoes = {"base": base_da_pessoa, "medir": medir, "avisar": avisar, "decidir": decidir}
    acoes[sys.argv[1]](dict(rt.entrar(os.environ)))
