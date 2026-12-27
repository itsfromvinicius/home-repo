import argparse
import json
import sys
import time
from functools import partial
from pathlib import Path
from typing import NamedTuple

from scripts import agy_contas
from scripts.aprender import caderno
from scripts.aprender.atualizada import PASTA
from scripts.freios import saida_utf8
from scripts.video.escrita import neon
from scripts.video.escrita.vaga import ESCRITOR, PAPEIS, REVISOR

TENTAR_DE_NOVO_S = 600
QUEM = {
    ESCRITOR: """Você é o escritor fixo dos posts do dono. Escreva em inglês falado, para UMA pessoa, por "you".
Use só os fatos do PEDIDO. Não invente número, causa nem resultado, e não copie frase dos posts do GOSTO.
Se houver NOTA, ela manda: atenda o que ela pede. Responda só no formato que o PEDIDO traz.""",
    REVISOR: """Você é o revisor fixo dos posts do dono. Você não escreveu o TEXTO. Julgue só o que está nele.
Diga "refaz" se um fato não estiver no PEDIDO, se a NOTA não foi atendida, se quem nunca viu o projeto dele não entende na primeira leitura, ou se o inglês soa escrito, e não falado. Opinião firme, sem fato, pode passar. Pista sozinha nunca é motivo.
Responda só com este JSON, sem nada em volta: {"decisao": "passa" ou "refaz", "motivos": [{"trecho": "cópia do TEXTO", "porque": "motivo, na língua do dono", "troca": "em inglês, ou vazio"}]}""",
}


class ErroDoPapel(Exception):
    pass


class Pedido(NamedTuple):
    post: str
    fatos: str
    nota: str = ""
    texto: str = ""


def _uma(linha):
    motivo = " / ".join(nota["comentario"] for nota in linha["notas"] if nota["comentario"])
    return f"- {linha['texto']}" + (f"\n  motivo dele: {motivo}" if motivo else "")


def gosto(linhas, fora=()):
    boas, ruins = {}, {}
    for linha in (l for l in linhas if l["familia"] not in fora):
        chave = caderno.chave(linha["texto"])
        ruins.pop(chave, None)
        if linha["decisao"] in ("aprovou", "gostou"):
            boas[linha["post"]] = linha
        elif any(nota["comentario"] for nota in linha["notas"]):
            ruins[chave] = linha
            if caderno.chave(boas.get(linha["post"], linha)["texto"]) == chave:
                boas.pop(linha["post"], None)
    return "\n".join(["ELE APROVOU:", *map(_uma, boas.values()), "ELE DEVOLVEU, COM O MOTIVO:", *map(_uma, ruins.values())])


def _do_post(linhas, post):
    familia = next((linha["familia"] for linha in linhas if linha["post"] == post), post)
    return familia, [linha for linha in linhas if linha["familia"] == familia]


def montar(papel, pasta, pedido):
    linhas = caderno.atualizar(pasta)
    familia, anteriores = _do_post(linhas, pedido.post)
    partes = [("REGRAS VIVAS", caderno.pistas(pasta)), ("GOSTO", gosto(linhas, (familia,) if papel == REVISOR else ())), ("PEDIDO", pedido.fatos), ("NOTA", pedido.nota)]
    if papel == REVISOR:
        if not pedido.texto.strip():
            raise ErroDoPapel("o revisor precisa do --texto")
        recebe, atual = caderno.chave(f"{pedido.fatos} {pedido.nota}"), caderno.chave(pedido.texto)
        if any(caderno.chave(linha["texto"]) in recebe and caderno.chave(linha["texto"]) != atual for linha in anteriores):
            raise ErroDoPapel("o pedido ou a nota traz um rascunho anterior deste post, e o revisor não pode ver")
        partes.append(("TEXTO", pedido.texto))
    elif pedido.texto:
        raise ErroDoPapel("--texto é só do revisor; o escritor recebe o pedido e a nota")
    return "\n\n".join([QUEM[papel], *(f"<{nome}>\n{corpo.strip()}\n</{nome}>" for nome, corpo in partes if corpo.strip())]) + "\n"


def _json(resposta):
    dados = json.loads(resposta[resposta.index("{") : resposta.rindex("}") + 1])
    if dados.get("decisao") not in ("passa", "refaz") or not isinstance(dados.get("motivos"), list):
        raise ValueError
    return json.dumps({campo: dados[campo] for campo in ("decisao", "motivos")}, ensure_ascii=False, indent=1)


def _ate_a_cota():
    falta = min(agy_contas.volta(casa) for casa in agy_contas.CONTAS) - time.time()
    return min(falta, TENTAR_DE_NOVO_S) if falta > 0 else TENTAR_DE_NOVO_S


def perguntar(papel, montado):
    while True:
        try:
            return neon.perguntar(neon.MODELO, montado(), papel)
        except neon.SemCotaAgora as falta:
            sys.stderr.write(f"papel {papel}: esperando a cota, sem trocar de modelo. {falta}\n")
            sys.stderr.flush()
            time.sleep(_ate_a_cota())


def _ler(caminho):
    return caminho.read_text(encoding="utf-8") if caminho else ""


def main(lista=None):
    saida_utf8.configurar()
    analisador = argparse.ArgumentParser(prog="python -m scripts.aprender.papel", description="o único caminho até o Neon nos posts: um escritor e um revisor, uma chamada por papel na máquina inteira, sessão nova a cada pedido")
    analisador.add_argument("papel", choices=PAPEIS)
    analisador.add_argument("--post", required=True, help="id do post no app")
    analisador.add_argument("--pedido", type=Path, required=True, help="os fatos, a pessoa e o formato da resposta")
    analisador.add_argument("--nota", type=Path, help="a nota do dono")
    analisador.add_argument("--texto", type=Path, help="só do revisor: o texto a julgar")
    analisador.add_argument("--pasta", type=Path, default=PASTA)
    analisador.add_argument("--mostrar", action="store_true", help="mostra o pedido inteiro, sem chamar o modelo")
    opcoes = analisador.parse_args(lista)
    try:
        pedido = Pedido(opcoes.post, _ler(opcoes.pedido), _ler(opcoes.nota), _ler(opcoes.texto))
        montado = partial(montar, opcoes.papel, opcoes.pasta, pedido)
        resposta = montado() if opcoes.mostrar else perguntar(opcoes.papel, montado)
        print(_json(resposta) if opcoes.papel == REVISOR and not opcoes.mostrar else resposta)
    except (OSError, ErroDoPapel, neon.ErroDoNeon) as erro:
        sys.stderr.write(f"papel {opcoes.papel}: {erro}\n")
        return 2
    except ValueError:
        sys.stderr.write(f"papel {opcoes.papel}: a resposta não veio no formato pedido\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
