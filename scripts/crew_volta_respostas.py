import json
import os
import sys

Fail = None
crew = None

TEXTO_MAX = 1500
BOM = "bom"
AJUSTE = "ajuste"


def arquivo():
    return os.path.join(crew.STATE, "volta_respostas.json")


def ler():
    try:
        with open(arquivo(), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def guardar(respostas):
    novo = arquivo() + ".novo"
    with open(novo, "w", encoding="utf-8") as f:
        json.dump(respostas, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(novo, arquivo())


def trancado():
    os.makedirs(crew.STATE, exist_ok=True)
    return crew.module("crew_fila").trancar(arquivo(), "volta", "as respostas da volta estão trancadas")


def entrega_lida(numero):
    dados = crew.module("crew_volta").ultima_leitura() or {}
    for entrega in dados.get("entregas", []):
        if isinstance(entrega, dict) and type(numero) is int and entrega["pr"] == numero:
            return entrega
    raise Fail("volta", "essa entrega saiu da lista; recarregue a página")


def texto_de(resposta, pedido):
    if resposta == BOM:
        return ""
    texto = pedido.get("texto")
    if resposta != AJUSTE or not isinstance(texto, str):
        raise Fail("volta", "não entendi o toque")
    texto = "".join(c for c in " ".join(texto.split()) if c.isprintable())
    if not texto or len(texto) > TEXTO_MAX:
        raise Fail("volta", "escreva o ajuste em até %d letras" % TEXTO_MAX)
    return texto


def a_caminho(feita):
    return feita["avisado"] != (feita["texto"] or None)


def frase(feita):
    if feita["resposta"] == BOM:
        return "Avaliação guardada: Ficou bom."
    inicio = "Ajuste guardado, ainda a caminho do Chief" if a_caminho(feita) else "Ajuste enviado"
    return "%s: %s" % (inicio, feita["texto"])


def recado(feita):
    onde = "«%s» (tarefa #%d, PR #%d)" % (feita["nome"], feita["tarefa"], feita["pr"])
    if feita["resposta"] == BOM:
        return "[volta] o dono trocou o ajuste por Ficou bom em %s. Esqueça o ajuste anterior." % onde
    troca = "TROCOU o ajuste; vale este" if feita["avisado"] else "pediu ajuste"
    return "[volta] o dono %s na entrega %s: %s" % (troca, onde, feita["texto"])


def avisar(respostas, chave):
    feita = respostas[chave]
    if not a_caminho(feita):
        return
    chefes = crew.module("crew_chefes")
    try:
        chefes.escrever(chefes.caixa_de_quem_pediu(chefes.FABRICA), recado(feita))
    except (Fail, OSError) as e:
        sys.stderr.write("volta: ajuste não entregue: %s\n" % (getattr(e, "error", None) or e))
        return
    feita["avisado"] = feita["texto"] or None
    guardar(respostas)


def responder(pedido):
    resposta = pedido.get("resposta")
    texto = texto_de(resposta, pedido)
    with trancado():
        entrega = entrega_lida(pedido.get("entrega"))
        respostas, chave = ler(), str(entrega["pr"])
        anterior = respostas.get(chave, {})
        respostas[chave] = dict(
            {campo: entrega[campo] for campo in ("pr", "tarefa", "nome")},
            resposta=resposta,
            texto=texto,
            avisado=anterior.get("avisado"),
        )
        guardar(respostas)
        avisar(respostas, chave)
    return dict(ok=True, resposta=resposta, frase=frase(respostas[chave]))


def rodada():
    with trancado():
        respostas = ler()
        for chave in respostas:
            avisar(respostas, chave)
