import hashlib
import json
import re


def codigo(achado):
    if achado["security"] or achado["path"].lower().endswith(".md"):
        return None
    texto = achado.get("test")
    if isinstance(texto, str) and texto.strip() and len(texto) <= 4096:
        return texto
    return None


def serializar(valor):
    return json.dumps(valor).replace("<", "\\u003c").replace("`", "\\u0060")


def nota_dos_testes(achados):
    casos = []
    usados = 0
    for achado in achados:
        fonte = codigo(achado)
        tamanho = len(serializar(fonte))
        if fonte and usados + tamanho <= 24000:
            usados += tamanho
            casos.append(fonte)
        else:
            casos.append(None)
    dados = serializar(casos)
    selo = hashlib.sha256(dados.encode()).hexdigest()
    return f"Testes propostos: {sum(map(bool, casos))}/{len(casos)}; SHA256: {selo}\n\n```json\n{dados}\n```"


def testes(registro, head):
    corpo = registro["body"].replace("\r\n", "\n")
    inicio = f"Registro de revisão independente\n\nVeredito: FINDINGS\nHead: {head}\n"
    if registro["commit_id"] != head or not corpo.startswith(inicio):
        raise ValueError("parecer de outra versão")
    if not re.search(r"(?m)^Revisor: agent-review \(execução [0-9]+\)$", corpo):
        raise ValueError("não é uma revisão da Fábrica")
    nota = re.search(r"Testes propostos: (\d+)/(\d+); SHA256: ([a-f0-9]{64})\n\n```json\n(.+)\n```$", corpo)
    if not nota or hashlib.sha256(nota[4].encode()).hexdigest() != nota[3]:
        raise ValueError("testes ausentes ou alterados")
    casos = json.loads(nota[4])
    if not isinstance(casos, list) or not casos or len(casos) != int(nota[2]):
        raise ValueError("lista incompleta")
    if re.findall(r"(?m)^Achados: (\d+)$", corpo) != [nota[2]] or sum(map(bool, casos)) != int(nota[1]):
        raise ValueError("contagem divergente")
    return casos, nota[3]
