import base64
import hashlib
import json
import re
from typing import NamedTuple

from scripts.fabrica.porta import PERIGOS, RESPOSTAS
from scripts.freios import achados as regra

LIMPO, ACHADOS = "CLEAN", "FINDINGS"
RISCOS = ("BAIXA", "MÉDIA", "ALTA")
MAXIMO_DE_ACHADOS, MAXIMO_DE_LETRAS = 20, 1500
TEXTOS_DO_ACHADO = ("arquivo", "oque", "prova")
CAMPOS_DO_ACHADO = {
    **{campo: {"type": "string"} for campo in TEXTOS_DO_ACHADO},
    "linha": {"type": "integer", "minimum": 1},
    "seguranca": {"type": "boolean"},
    **{
        campo: {"type": "integer", "minimum": menor, "maximum": maior} for campo, (menor, maior) in regra.FAIXAS.items()
    },
}
CAMPOS = {"risco", "porta", "muda_a_tela", "achados"}
SEGREDO = re.compile(
    r"sk-ant-|gh[pousr]_\w{20}|github_pat_|PRIVATE KEY|AKIA[0-9A-Z]{12}|AIza[\w-]{20}|xox[abp]-|eyJ[\w-]{15,}\.eyJ"
)
SIM_OU_NAO = (*PERIGOS, "revert_basta")
MAXIMO_DO_MOTIVO = 600
ESCONDIDO = "detalhe fora do repositório público"
PORTA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["qual", "motivo", *SIM_OU_NAO],
    "properties": {
        "qual": {"enum": list(RESPOSTAS)},
        "motivo": {"type": "string"},
        **{campo: {"type": "boolean"} for campo in SIM_OU_NAO},
    },
}
ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": sorted(CAMPOS),
    "properties": {
        "risco": {"enum": list(RISCOS)},
        "porta": PORTA,
        "muda_a_tela": {"type": "boolean"},
        "achados": {
            "type": "array",
            "maxItems": MAXIMO_DE_ACHADOS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": sorted(CAMPOS_DO_ACHADO),
                "properties": CAMPOS_DO_ACHADO,
            },
        },
    },
}


class Invalida(Exception):
    pass


class Registro(NamedTuple):
    head: str
    autor: str
    revisor: str
    conferencia: bool
    corpo: str


def exigir(condicao, motivo):
    if not condicao:
        raise Invalida(motivo)


def formas_da_chave(chave):
    bruto = chave.encode()
    em_base64 = [base64.b64encode(b"x" * n + bruto).decode()[4:-4] for n in range(3)]
    return [chave, chave[::-1], bruto.hex(), *em_base64]


def tem_segredo(texto, chaves):
    junto = re.sub(r"\s", "", texto)
    formas = [forma for chave in chaves if chave for forma in formas_da_chave(chave)]
    return bool(SEGREDO.search(texto) or SEGREDO.search(junto)) or any(forma in junto for forma in formas)


def conferir_achado(achado, caminhos):
    exigir(isinstance(achado, dict) and set(achado) == set(CAMPOS_DO_ACHADO), "achado fora do formato")
    exigir(achado["arquivo"] in caminhos, "achado em arquivo que a PR não muda")
    exigir(
        all(isinstance(achado[campo], str) and len(achado[campo]) <= MAXIMO_DE_LETRAS for campo in TEXTOS_DO_ACHADO),
        "achado sem texto ou longo demais",
    )
    exigir(type(achado["seguranca"]) is bool, "achado que não diz se é de segurança")


def conferir_porta(dita):
    exigir(isinstance(dita, dict) and set(dita) == {"qual", "motivo", *SIM_OU_NAO}, "porta fora do formato")
    exigir(dita["qual"] in RESPOSTAS, "porta desconhecida")
    exigir(
        isinstance(dita["motivo"], str) and 0 < len(dita["motivo"].strip()) and len(dita["motivo"]) <= MAXIMO_DO_MOTIVO,
        "porta sem motivo ou com motivo longo demais",
    )
    exigir(all(type(dita[campo]) is bool for campo in SIM_OU_NAO), "porta com resposta que não é sim nem não")


def sem_o_detalhe(achado):
    resumo = hashlib.sha256(f"{achado['arquivo']} {achado['oque']}".encode()).hexdigest()[:12]
    return {
        **achado,
        "arquivo": "escondido",
        "linha": 1,
        "oque": f"Achado de segurança {resumo}",
        "prova": ESCONDIDO,
        "seguranca": True,
    }


def esconder(dado):
    sensiveis = [regra.de_seguranca(publico) for publico in publicos(dado["achados"])]
    if not any(sensiveis):
        return dado
    achados = [
        sem_o_detalhe(achado) if sensivel else achado
        for achado, sensivel in zip(dado["achados"], sensiveis, strict=True)
    ]
    return {**dado, "achados": achados, "porta": {**dado["porta"], "motivo": ESCONDIDO}}


def validar(dado, caminhos):
    exigir(isinstance(dado, dict) and set(dado) == CAMPOS, "resposta fora do formato")
    exigir(isinstance(dado["muda_a_tela"], bool), "muda_a_tela não é sim ou não")
    exigir(dado["risco"] in RISCOS, "risco desconhecido")
    conferir_porta(dado["porta"])
    achados = dado["achados"]
    exigir(isinstance(achados, list) and len(achados) <= MAXIMO_DE_ACHADOS, "lista de achados fora do formato")
    for achado in achados:
        conferir_achado(achado, caminhos)
    return {"veredito": regra.veredito(publicos(achados)), **esconder(dado)}


def ler_resposta(texto, caminhos, chaves=()):
    exigir(not tem_segredo(texto, chaves), "a resposta tem cara de segredo")
    try:
        fora = json.loads(texto)
    except ValueError as erro:
        raise Invalida("a resposta não é JSON") from erro
    exigir(
        isinstance(fora, dict) and fora.get("is_error") is False and fora.get("subtype") == "success",
        "o agente não terminou",
    )
    dado = validar(fora.get("structured_output"), caminhos)
    exigir(not tem_segredo(json.dumps(dado, ensure_ascii=False), chaves), "a resposta tem cara de segredo")
    return dado


def limpo(texto):
    seguro = " ".join(texto.split()).replace("&", "&amp;").replace("<", "&lt;").replace("`", "'")
    return re.sub(r"(@|#(?=\d)|://|\]\()", lambda achado: achado.group(0)[0] + "\u200b" + achado.group(0)[1:], seguro)


def publicos(achados):
    textos = [
        {
            "arquivo": limpo(a["arquivo"]).replace(" ", "%20"),
            "oque": limpo(a["oque"]).replace("|", "/"),
            "prova": limpo(a["prova"]),
        }
        for a in achados
    ]
    try:
        return [
            regra.achado_dos_dados(n, {**achado, **limpos})
            for n, (achado, limpos) in enumerate(zip(achados, textos, strict=True), 1)
        ]
    except regra.ErroDeAchado as erro:
        raise Invalida(str(erro)) from None


def a_consertar(achados):
    return [achado for achado, publico in zip(achados, publicos(achados), strict=True) if publico.conserta]


def pede_gente(achados):
    return any(achado.get("seguranca") for achado in a_consertar(achados))


def texto_do_registro(dado, registro):
    linhas = [
        "Registro da conferência do conserto" if registro.conferencia else "Registro de revisão independente",
        "",
        f"Veredito: {dado['veredito']}",
        f"Head: {registro.head}",
        f"Autor: {registro.autor}",
        f"Revisor: {registro.revisor}",
        f"Risco: {dado['risco']}",
        *regra.linhas_dos_achados(publicos(dado["achados"])),
    ]
    return "\n".join(linhas) + "\n"


def marca(dado, registro):
    corpo = {"head": registro.head, "corpo": registro.corpo, **dado}
    return f"<!-- fabrica:{base64.b64encode(json.dumps(corpo, ensure_ascii=False).encode()).decode()} -->"


def ler_marca(corpo):
    achado = re.search(r"<!-- fabrica:([A-Za-z0-9+/=]+) -->\s*\Z", corpo or "")
    return json.loads(base64.b64decode(achado.group(1))) if achado else None
