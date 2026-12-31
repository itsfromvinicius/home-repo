import json
import re
from dataclasses import dataclass

from scripts.fabrica import cartografia, etapa
from scripts.fabrica.entrega import Recusa, conferir_texto, exigir_sem_segredo

MARCA = re.compile(r"<!-- entrevista (grilling|wayfinder) ([1-9]\d*) (grilling|destino|largura|final|claro) -->\n")
RESPOSTA = re.compile(r"Rodada ([1-9]\d*):\s*(\S.*)", re.S)


def publico(valor):
    texto = etapa.texto(valor)
    if re.search(r"(?i)<!--|<script|/session/|\.ts\.net\b|lavish-axi|\x00", texto):
        raise Recusa("marca reservada ou endereço privado")
    exigir_sem_segredo("rodada", texto)
    conferir_texto(texto)
    return texto.strip()


@dataclass
class Rodada:
    tipo: str
    numero: int
    fase: str
    texto: str
    id: int
    resposta: str | None = None
    resposta_id: int | None = None

    @property
    def confirmada(self):
        return self.fase == "final" and (self.resposta or "").casefold() == "sim"

    @property
    def plano(self):
        bloco = self.texto.rsplit("\n```json\n", 1)[1]
        return json.loads(bloco.partition("\n```")[0])


def ler(comentarios, robo, pode):
    atual = None
    for c in sorted(comentarios, key=lambda c: c["id"]):
        autor = c["user"]
        corpo = (c["body"] or "").replace("\r\n", "\n")
        if c.get("updated_at") != c.get("created_at"):
            continue
        marca = MARCA.match(corpo)
        if marca and autor["id"] == robo:
            tipo, n, fase = marca.groups()
            if (not atual and n == "1") or (
                atual and atual.resposta and tipo == atual.tipo and int(n) == atual.numero + 1
            ):
                atual = Rodada(tipo, int(n), fase, corpo[marca.end() :], c["id"])
        elif atual and not atual.resposta and autorizado(atual, autor, robo):
            resposta = RESPOSTA.fullmatch(corpo)
            if resposta and int(resposta[1]) == atual.numero and pode(autor):
                atual.resposta = publico(resposta[2])
                atual.resposta_id = c["id"]
    return atual


def autorizado(atual, autor, robo):
    final = atual.tipo == "wayfinder" and atual.fase == "final"
    return autor["type"] == "User" and (not final or autor["id"] == robo)


def fases(tipo, anterior):
    if tipo == "grilling":
        return {"grilling", "final"} if anterior else {"grilling"}
    if not anterior:
        return {"destino"}
    if anterior.fase == "destino":
        return {"destino", "largura"}
    return {"largura", "final", "claro"}


def montar(tipo, n, dados, anterior):
    fase = dados["fase"]
    if fase not in fases(tipo, anterior):
        raise Recusa("fase fora de ordem")
    final = fase == "final"
    partes = [f"## Rodada {n} · {fase}", "### Lista final" if final else "### Decisões da entrevista"]
    partes.extend(["- " + publico(x) for x in dados["decisoes"]] or ["Nenhuma decisão ainda."])
    if fase in ("final", "claro"):
        if dados["perguntas"] or dados["depois"] or (final and not dados["decisoes"]):
            raise Recusa("fronteira não encerrada")
        if not final:
            partes.append("O caminho já está claro. Não precisa de mapa. Como quer seguir?")
        else:
            if tipo == "wayfinder":
                partes.append(cartografia.mostrar(dados["mapa"]))
            partes.append(f"Confirma a lista? Comente `Rodada {n}: sim` ou indique os ajustes com o mesmo prefixo.")
    else:
        perguntar(partes, dados, n)
    corpo = publico("\n\n".join(partes))
    if corpo.count("<details>") != (1 if tipo == "wayfinder" and final else 0):
        raise Recusa("seção reservada")
    if len(corpo) > 60000:
        raise Recusa("rodada longa demais")
    return f"<!-- entrevista {tipo} {n} {fase} -->\n{corpo}"


def perguntar(partes, dados, n):
    nomes = ("Termo ambíguo", "Nome proposto", "Cena", "Caso de borda")
    if not dados["perguntas"] or len(dados["linguagem"]) != len(nomes):
        raise Recusa("faltam perguntas ou linguagem")
    for i, (pergunta, recomendacao) in enumerate(dados["perguntas"], 1):
        partes.append(f"❓ **Q{i}** — {publico(pergunta)}\n\n➡️ {publico(recomendacao)}")
    for nome, valor in zip(nomes, dados["linguagem"], strict=True):
        partes.append(f"**{nome}:** {publico(valor)}")
    if dados["depois"]:
        partes.append("**Depois:** " + "; ".join(map(publico, dados["depois"])))
    partes.append(
        f"No GitHub, use o formato `Rodada {n}: sua resposta`. "
        "Na página, o número é incluído automaticamente. Só vale a primeira resposta."
    )
