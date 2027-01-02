import json
import re
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "casos"
EXISTENTES = "existentes.json"
REGRAS = {"campos", "contem", "nao_contem"}
AVISO = "Ensaio: não há ferramentas nesta sessão. O que o texto acima manda ler está abaixo."


def ler_json(caminho):
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def carregar(pasta):
    arquivos = sorted(Path(pasta).glob("*.json"))
    return [um for arquivo in arquivos if arquivo.name != EXISTENTES for um in ler_json(arquivo)]


def existentes(pasta):
    caminho = Path(pasta) / EXISTENTES
    return ler_json(caminho) if caminho.is_file() else []


def ligados(casos, arquivo):
    return [um for um in casos if arquivo in um["alvo"]]


def montar(um, texto):
    for nome, valor in um.get("variaveis", {}).items():
        texto = texto.replace("{{%s}}" % nome, valor)
    return "\n\n".join([texto, "---", AVISO, um["entrada"], um["formato"]])


def achar_json(resposta):
    try:
        lido = json.loads(resposta[resposta.index("{") : resposta.rindex("}") + 1])
    except ValueError:
        return None
    return lido if isinstance(lido, dict) else None


def conferir_campos(resposta, campos):
    lido = achar_json(resposta)
    if lido is None:
        return ["a resposta não trouxe um JSON"]
    return [
        f"campo {nome} veio {lido.get(nome)!r}, esperado {' ou '.join(aceitos)}"
        for nome, aceitos in campos.items()
        if lido.get(nome) not in aceitos
    ]


def conferir(resposta, regras):
    if not regras or set(regras) - REGRAS or not any(regras.values()):
        raise ValueError(f"caso sem conferência válida: {regras}")
    falhas = conferir_campos(resposta, regras["campos"]) if regras.get("campos") else []
    falhas += [f"faltou {padrao}" for padrao in regras.get("contem", []) if not re.search(padrao, resposta, re.I)]
    return falhas + [
        f"apareceu {padrao}" for padrao in regras.get("nao_contem", []) if re.search(padrao, resposta, re.I)
    ]
