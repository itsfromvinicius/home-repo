import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

from scripts.video.publicar.acesso import gravar, ler_segredo
from scripts.video.publicar.api import ErroDeEnvio, Pedido, trocar

GRAFO = "https://graph.facebook.com/v27.0"
SEGREDOS = Path.home() / ".config"
DA_PAGINA = {"pages_show_list", "pages_read_engagement", "pages_manage_posts"}
DO_INSTAGRAM = {"instagram_basic", "instagram_manage_contents"}
CHAVE_LONGA_S = 7 * 24 * 3600


class Recusa(Exception):
    pass


class Ambiente(NamedTuple):
    segredos: Path = SEGREDOS
    grafo: str = GRAFO
    agora: float | None = None


DE_VERDADE = Ambiente()


class Meta(NamedTuple):
    grafo: str
    app: str
    pagina: str
    instagram: str


def exigir(certo, tipo):
    if not certo:
        raise Recusa(tipo)


def ler(meta, caminho, chave, etapa, **consulta):
    url = f"{meta.grafo}/{caminho}?{urlencode({**consulta, 'access_token': chave})}"
    resposta = trocar(Pedido("GET", url))
    try:
        dados = json.loads(resposta.corpo or b"{}")
    except ValueError:
        dados = None
    exigir(isinstance(dados, dict), f"{etapa}: resposta que não é JSON ({resposta.codigo})")
    erro = dados.get("error")
    codigo = erro.get("code") if isinstance(erro, dict) else None
    codigo = codigo if isinstance(codigo, int) else "sem código"
    exigir(resposta.codigo == 200 and not erro, f"{etapa}: a Meta recusou ({resposta.codigo}, {codigo})")
    return dados


def ficha(meta, olhada, quem_olha, etapa):
    dados = ler(meta, "debug_token", quem_olha, etapa, input_token=olhada).get("data") or {}
    exigir(dados.get("is_valid") is True, f"{etapa}: chave inválida")
    exigir(str(dados.get("app_id")) == meta.app, f"{etapa}: chave de outro app")
    return dados


def trocar_pela_da_pagina(meta, pessoa, agora):
    dados = ficha(meta, pessoa, pessoa, "chave da pessoa")
    exigir(dados.get("type") == "USER", "chave da pessoa: não é chave de pessoa")
    permissoes = set(dados.get("scopes") or [])
    falta = sorted(DA_PAGINA - permissoes)
    exigir(not falta, f"chave da pessoa: falta permissão {', '.join(falta)}")
    vence = dados.get("expires_at")
    exigir(vence == 0 or vence and vence - agora > CHAVE_LONGA_S, "chave da pessoa: é a curta, falta estender")
    contas = ler(meta, "me/accounts", pessoa, "lista de Páginas", fields="id,access_token", limit=100).get("data") or []
    chaves = [conta.get("access_token") for conta in contas if conta.get("id") == meta.pagina]
    exigir(len(chaves) == 1 and chaves[0], "lista de Páginas: a nossa Página não veio")
    return chaves[0], permissoes


def conferir_pagina(meta, chave, pessoa):
    dados = ficha(meta, chave, pessoa, "chave da Página")
    exigir(
        dados.get("type") == "PAGE" and str(dados.get("profile_id")) == meta.pagina,
        "chave da Página: é de outra Página",
    )
    exigir(dados.get("expires_at") == 0, "chave da Página: tem data para vencer")
    exigir(
        str(ler(meta, "me", chave, "chave da Página", fields="id").get("id")) == meta.pagina,
        "chave da Página: abre outra conta",
    )
    ate = dados.get("data_access_expires_at")
    return {"vence_em": datetime.fromtimestamp(ate, UTC).date().isoformat()} if ate else {}


def conferir_instagram(meta, pessoa, permissoes):
    falta = sorted(DO_INSTAGRAM - permissoes)
    exigir(not falta, f"Instagram: falta permissão {', '.join(falta)}")
    lida = ler(meta, meta.pagina, pessoa, "Instagram", fields="instagram_business_account{username}")
    conta = (lida.get("instagram_business_account") or {}).get("username")
    exigir(conta == meta.instagram, "Instagram: a conta ligada à Página não é a nossa")


def tentar(acao, nome):
    try:
        acao()
    except (Recusa, ErroDeEnvio) as erro:
        print(f"{nome}: ERRO, {erro}; nada foi guardado")
    except Exception as erro:
        print(f"{nome}: ERRO inesperado, {type(erro).__name__}; confira antes de usar")
    else:
        print(f"{nome}: deu certo")
        return True
    return False


def rodar(escrito, instagram=False, ambiente=DE_VERDADE):
    pessoa, concedidas = escrito.strip(), set()
    segredos, grafo, agora = ambiente

    def ler_meta():
        contas = ler_segredo(segredos / "apagador/contas.json", "falta o arquivo local com os ids das contas")
        return Meta(grafo, contas["app"], contas["pagina"], contas["instagram"])

    def da_pagina():
        exigir(pessoa and pessoa.isascii() and pessoa.isalnum(), "entrada: não parece uma chave")
        meta = ler_meta()
        chave, permissoes = trocar_pela_da_pagina(meta, pessoa, agora or time.time())
        validade = conferir_pagina(meta, chave, pessoa)
        gravar(segredos / "facebook-pagina/pagina.json", {"pagina": meta.pagina, "token": chave, **validade})
        concedidas.update(permissoes)

    def do_instagram():
        conferir_instagram(ler_meta(), pessoa, concedidas)
        gravar(segredos / "instagram-apagar/acesso.json", {"token": pessoa})

    if not tentar(da_pagina, "Página"):
        return 1
    if instagram and not tentar(do_instagram, "Instagram"):
        return 3
    return 0


def main(argv=None):
    argumentos = argparse.ArgumentParser(
        description="Lê da entrada padrão a chave longa da pessoa, busca a da Página, confere e guarda."
    )
    argumentos.add_argument(
        "--instagram", action="store_true", help="guarda também a chave que apaga no Instagram; só com o sim do dono"
    )
    args = argumentos.parse_args(argv)
    if sys.stdin.isatty():
        print("ERRO: a chave vem pela entrada padrão, nunca digitada na tela")
        return 1
    return rodar(sys.stdin.read(), args.instagram)


if __name__ == "__main__":
    sys.exit(main())
