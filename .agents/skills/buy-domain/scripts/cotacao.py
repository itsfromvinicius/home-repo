import json
import os
import re
import subprocess
import sys
import tempfile
from decimal import ROUND_UP, Decimal

import cambio
import cf_domain as cf
import hostinger as h
import vps_site

AQUI = os.path.dirname(os.path.realpath(__file__))
IMPOSTO, TAXA_FIXA = Decimal("1.182"), Decimal("1.09")
NOMES = {"hostinger": "Hostinger", "cloudflare": "Cloudflare"}
APROVAR, TENTAR, NAO = "Comprar", "Tentar de novo", "Não comprar"
SEM_SIM = 6


def ate(fornecedor, valor, moeda):
    reais = cambio.em_reais(valor, moeda)
    if fornecedor == "hostinger":
        reais = reais * IMPOSTO + TAXA_FIXA
    return reais.quantize(Decimal("0.01"), ROUND_UP)


def em_texto(reais):
    return "R$ " + str(reais).replace(".", ",")


def pasta():
    return os.path.join(os.path.dirname(os.path.abspath(h.ENV)), "buy-domain-cotacoes")


def arquivo(dominio):
    return os.path.join(pasta(), dominio + ".json")


def guardar(cotacao):
    os.makedirs(pasta(), mode=0o700, exist_ok=True)
    descritor, temporario = tempfile.mkstemp(dir=pasta())
    with os.fdopen(descritor, "w") as saida:
        json.dump(cotacao, saida)
    os.replace(temporario, arquivo(cotacao["dominio"]))


def ler(dominio):
    try:
        with open(arquivo(dominio)) as entrada:
            return json.load(entrada)
    except (OSError, ValueError):
        return None


def exigir_chave_do_dns():
    try:
        cf.account()
    except (OSError, ValueError, SystemExit):
        h.parar(8, "falta uma chave da Cloudflare que funcione: ela faz o DNS de qualquer compra. Nada foi comprado.")


def faltando(dominio, fornecedor):
    if vps_site.ja_servido(dominio):
        h.parar(7, "o nginx desta VPS já serve %s: não compro por cima" % dominio)
    if vps_site.rodar([*vps_site.CERTBOT, "--version"]).returncode:
        h.parar(7, "o certbot não responde nesta VPS")
    if fornecedor == "hostinger":
        h.conferir_conta(dominio)
        validos = [
            c for c in h.ler("/api/billing/v1/payment-methods") if not c.get("is_expired") and not c.get("is_suspended")
        ]
        padrao = [c for c in validos if c.get("is_default")] or validos
        return final_do_cartao(padrao[0].get("identifier"), padrao[0].get("name")) if len(padrao) == 1 else None
    estado, dados = cf.call("GET", "/accounts/%s/billing/profile" % cf.account())
    if estado != 200 or not dados.get("result"):
        h.parar(8, "não vejo cartão na conta da Cloudflare: salve um no painel")
    return final_do_cartao(dados["result"].get("card_number"))


def final_do_cartao(*campos):
    for campo in campos:
        achado = re.search(r"[*•xX][*•xX -]*(\d{4})$", str(campo))
        if achado:
            return achado.group(1)
    return None


def cobrado(pedido):
    if not isinstance(pedido, dict) or "total" not in pedido:
        return None
    return cambio.em_reais(h.dinheiro(pedido["total"]), pedido.get("currency", "BRL")).quantize(Decimal("0.01"))


def pasta_do_crew():
    achado = subprocess.run(
        ["git", "-C", AQUI, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True,
        text=True,
        check=True,
    )
    return os.path.join(os.path.dirname(achado.stdout.strip()), "scripts")


def slide(cotacao, opcao):
    dominio, fornecedor, total = cotacao["dominio"], NOMES[cotacao["fornecedor"]], em_texto(cotacao["ate"])
    cartao = "cartão final %s" % cotacao["cartao"] if cotacao.get("cartao") else "cartão padrão"
    return {
        "pergunta": "Comprar %s por até %s?" % (dominio, total),
        "opcoes": [{"nome": opcao, "aprova": True}, {"nome": NAO, "nada": True}],
        "recomendada": opcao,
        "motivo": "%s, %s" % (fornecedor, cartao),
        "se_errar": "Domínio comprado não tem reembolso.",
        "tipo": "gasto",
        "efeito": "Comprar %s na %s por até %s, renovação desligada" % (dominio, fornecedor, total),
        "visual": {
            "tipo": "numeros",
            "itens": [
                {"valor": total, "nome": "primeiro ano, no máximo"},
                {"valor": em_texto(cotacao["renovacao"]), "nome": "renovação por ano"},
            ],
            "legenda": "A renovação automática fica desligada",
        },
    }


def perguntar(cotacao, opcao=APROVAR):
    pergunta = slide(cotacao, opcao)
    with tempfile.TemporaryDirectory() as temporaria:
        caminho = os.path.join(temporaria, "slide.json")
        with open(caminho, "w") as saida:
            json.dump(pergunta, saida, ensure_ascii=False)
        quem = [] if os.environ.get("CREW_AGENT_NAME") else ["--repo", "home-repo"]
        comando = [
            sys.executable,
            os.path.join(pasta_do_crew(), "crew.py"),
            "ask",
            "--para",
            "dono",
            "--slide",
            caminho,
            "--recommend",
            opcao,
            *quem,
            pergunta["pergunta"],
        ]
        feito = subprocess.run(comando, capture_output=True, text=True)
    if feito.returncode:
        h.parar(7, "não consegui fazer a pergunta ao dono: %s" % (feito.stdout + feito.stderr).strip())
    codigo = json.loads(feito.stdout)["id"]
    guardar(dict(cotacao, decisao=codigo))
    return codigo


def decisao(codigo):
    sys.path.insert(0, pasta_do_crew())
    import crew

    return crew.decisions().get(codigo) or {}


def exigir_sim(cotacao, codigo):
    if not cotacao or cotacao.get("decisao") != codigo:
        h.parar(SEM_SIM, "a decisão %s não é a da cotação deste domínio. Nada foi comprado." % codigo)
    resposta = decisao(codigo)
    aprovam = [o["nome"] for o in resposta.get("opcoes") or [] if o.get("aprova")]
    if (resposta.get("status"), resposta.get("via"), resposta.get("tipo")) != (
        "answered",
        "pagina",
        "gasto",
    ) or resposta.get("opcao") not in aprovam:
        h.parar(SEM_SIM, "a decisão %s não tem o sim do dono no botão. Nada foi comprado." % codigo)
    if "O dono acrescentou:" in str(resposta.get("answer")):
        h.parar(SEM_SIM, "o dono escreveu junto do sim; leia antes. Nada foi comprado. %s" % resposta["answer"])
