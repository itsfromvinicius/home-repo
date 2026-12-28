import argparse
import getpass
import json
import re
import sys
from datetime import UTC, datetime, timedelta

from scripts.apagar_teste import (
    DE_VERDADE,
    ESPERAS_DA_PROVA_S,
    TEXTO,
    LinkedIn,
    apagar_e_provar,
    cabecalhos_do_linkedin,
    exigir,
    ler_json,
    motivo,
)
from scripts.video.publicar.acesso import gravar, ler_segredo
from scripts.video.publicar.api import Pedido, trocar

ACESSO = "linkedin-apagar/acesso.json"
NUMERO = re.compile(r"urn:li:(?:share|ugcPost):\d+")


def exigir_nossa_conta(pessoa, ambiente):
    esperada = ambiente.contas.get("linkedin_pessoa")
    exigir(
        esperada,
        "falta linkedin_pessoa no arquivo local das contas; "
        "guarde a chave de novo e, se o nome mostrado for o nosso perfil, anote lá o número",
    )
    exigir(pessoa == esperada, "a chave é de outra conta do LinkedIn")


def validar_emissao(dados):
    prazo = dados.get("expires_in")
    exigir(type(prazo) is int and 0 < prazo <= 60 * 86400, "validade ausente ou inválida na emissão")
    try:
        emitida = datetime.fromisoformat(dados.get("emitida", ""))
        agora = datetime.now(UTC)
        restante = timedelta(seconds=prazo) - (agora - emitida)
    except (ValueError, TypeError, OverflowError):
        exigir(False, "validade incerta: informe a emissão com data, hora e fuso")
    exigir(emitida <= agora, "validade incerta: emissão no futuro")
    exigir(restante > timedelta(hours=1), "validade esgotada ou inferior à margem de uma hora")


def identidade(chave, ambiente):
    exigir(isinstance(chave, str) and re.fullmatch(r"[!-~]+", chave), "não parece uma chave")
    pedido = Pedido("GET", f"{ambiente.enderecos.linkedin}/v2/userinfo", b"", (("Authorization", f"Bearer {chave}"),))
    codigo, dados = ler_json(pedido, "o LinkedIn")
    pessoa, nome = dados.get("sub"), dados.get("name")
    exigir(
        codigo == 200 and isinstance(pessoa, str) and re.fullmatch(r"[\w-]+", pessoa) and nome,
        f"o LinkedIn não aceitou a chave ({codigo})",
    )
    return pessoa, nome


def guardar(escrito, ambiente=DE_VERDADE, *, emitida=""):
    try:
        resposta = json.loads(escrito)
        dados = {"emitida": emitida, "expires_in": resposta.get("expires_in")}
        validar_emissao(dados)
        chave = resposta.get("access_token")
        pessoa, nome = identidade(chave, ambiente)
        ambiente.dizer(f"A chave é da conta de {nome}, número {pessoa}")
        exigir_nossa_conta(pessoa, ambiente)
        gravar(ambiente.segredos / ACESSO, {**dados, "token": chave, "pessoa": pessoa})
    except Exception as erro:
        ambiente.dizer(f"ERRO: {motivo(erro)}; nada foi guardado")
        return 1
    ambiente.dizer("Guardada")
    return 0


def reservar(ambiente):
    sim = ambiente.provas.parent / "sim-do-dono-ao-vivo.txt"
    exigir(
        sim.is_file() and "linkedin-direto" in sim.read_text(encoding="utf-8").split(),
        "sem o sim do dono para este teste",
    )
    guardado = ler_segredo(ambiente.segredos / ACESSO, LinkedIn.falta)
    exigir(guardado.get("pessoa"), "a chave guardada não diz de quem é; guarde de novo")
    exigir_nossa_conta(guardado["pessoa"], ambiente)
    validar_emissao(guardado)
    pessoa, _ = identidade(guardado.get("token"), ambiente)
    exigir(pessoa == guardado["pessoa"], "a chave é de outra conta do LinkedIn")
    try:
        (ambiente.provas / "direto-linkedin.unico").touch(exist_ok=False)
    except FileExistsError:
        exigir(False, "este teste já foi feito uma vez")
    return guardado


def pedido_do_teste(guardado, ambiente):
    corpo = {
        "author": f"urn:li:person:{guardado['pessoa']}",
        "commentary": TEXTO,
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    cabecalhos = cabecalhos_do_linkedin(guardado["token"], ("Content-Type", "application/json"))
    return Pedido("POST", f"{ambiente.enderecos.linkedin}/rest/posts", json.dumps(corpo).encode(), cabecalhos)


def id_publicado(resposta):
    numero = resposta.cabecalhos.get("x-restli-id") or ""
    exigir(resposta.codigo == 201 and NUMERO.fullmatch(numero), f"o LinkedIn não confirmou o post ({resposta.codigo})")
    return numero


def conferir_com_calma(post, ambiente):
    for espera in ESPERAS_DA_PROVA_S:
        ambiente.dormir(espera)
        try:
            return post.conferir()
        except Exception as erro:
            ultimo = erro
    raise ultimo


def provar_direto(ambiente=DE_VERDADE):
    dizer = ambiente.dizer
    try:
        pedido = pedido_do_teste(reservar(ambiente), ambiente)
    except Exception as erro:
        dizer(f"NÃO PUBLIQUEI: {motivo(erro)}")
        return 1
    try:
        numero = id_publicado(trocar(pedido))
    except Exception as erro:
        dizer(f"NÃO SEI se publicou: {motivo(erro)}. Abra o perfil e confira. Não repeti o pedido")
        return 2
    link = f"https://www.linkedin.com/feed/update/{numero}"
    dizer(f"Publicado: {link}")
    try:
        (ambiente.provas / "direto-linkedin.id").write_text(numero, encoding="utf-8")
        post = LinkedIn(link, None, ambiente)
        conferir_com_calma(post, ambiente)
    except Exception as erro:
        dizer(f"NÃO APAGUEI: {motivo(erro)}. O post segue no ar, apague à mão: {link}")
        return 2
    return apagar_e_provar(post, link, ambiente)


def main(argv=None):
    argumentos = argparse.ArgumentParser(
        description="Guarda a chave do LinkedIn e prova que ela apaga um post criado por ela mesma."
    )
    argumentos.add_argument("acao", choices=("guardar", "provar"))
    if argumentos.parse_args(argv).acao == "provar":
        return provar_direto()
    print("Sem o horário de emissão e a resposta OAuth com expires_in, pare. Não estime a validade.")
    emitida = input("Emissão do LinkedIn em ISO 8601 com fuso: ").strip()
    resposta = getpass.getpass("Resposta JSON de emissão em uma linha (oculta): ")
    return guardar(resposta, emitida=emitida)


if __name__ == "__main__":
    sys.exit(main())
