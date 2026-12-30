import re
import subprocess
import tempfile

from scripts.fabrica.entrega import Recusa
from scripts.fabrica.sintese_mapa import selo

REGISTRO = re.compile(r"<!-- perguntas-da-spec:(\d+):([a-f0-9]{64}):[a-f0-9]{64} -->")


def robo(item):
    autor = item.get("user") or {}
    return autor.get("id") == 41898282 and autor.get("login") == "github-actions[bot]"


def registro(execucao, perguntas, dados):
    return f"<!-- perguntas-da-spec:{execucao}:{selo(perguntas)}:{selo(dados)} -->"


def localizar(comentarios, marca):
    return next((c for c in comentarios if robo(c) and selo(c["body"]) == marca[2]), None)


def exigir(corpo, comentarios):
    if marca := REGISTRO.search(corpo):
        if pergunta := localizar(comentarios, marca):
            return pergunta
        raise Recusa("Falta o comentário de perguntas desta versão da spec.")
    return None


def recuperar(repo, execucao, ler):
    with tempfile.TemporaryDirectory() as pasta:
        comando = ["gh", "run", "download", execucao, "--repo", repo, "--name", "sintese", "--dir", pasta]
        subprocess.run(comando, check=True, capture_output=True, timeout=60)
        return ler({"RUNNER_TEMP": pasta})


def comentar(cliente, numero, perguntas):
    if perguntas:
        cliente.pedir("POST", f"issues/{numero}/comments", {"body": perguntas})


def retomar(cliente, spec, reconstruir):
    corpo = spec.get("body") or ""
    marca = REGISTRO.search(corpo)
    if not marca or not robo(spec):
        return ""
    comentarios = cliente.todas(f"issues/{spec['number']}/comments")
    if localizar(comentarios, marca):
        return ""
    try:
        if any(robo(c) and c["body"].startswith("### Do dono\n") for c in comentarios):
            raise Recusa("comentário de perguntas alterado")
        esperado, perguntas = reconstruir(marca[1])
        if esperado == corpo and selo(perguntas) == marca[2]:
            comentar(cliente, spec["number"], perguntas)
            return ""
    except (subprocess.SubprocessError, OSError, Recusa):
        pass
    return "\n\nPerguntas pendentes. Confira a versão e o artefato de síntese antes de prosseguir."
