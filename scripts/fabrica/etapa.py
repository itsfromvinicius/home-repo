import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.fabrica import estado, pesquisa_no_mapa
from scripts.fabrica.entrega import Recusa, conferir_texto, exigir_sem_segredo

CAMPOS = {
    "question": "Pergunta",
    "method": "Método",
    "commands": "Comandos",
    "data": "Dados e saída bruta",
    "result": "Resultado",
    "limits": "Limites",
}


def texto(valor):
    if not isinstance(valor, str) or not valor.strip() or "\0" in valor:
        raise Recusa("material incompleto")
    return valor


def arquivos(item):
    material = item["material"]
    tipo = item["kind"]
    if tipo not in ("research", "comparison", "benchmark", "prototype"):
        raise Recusa("tipo de etapa desconhecido")
    html = tipo == "prototype"
    if set(material) != {*CAMPOS, "learning"} | ({"html"} if html else set()):
        raise Recusa("campos inesperados ou ausentes na etapa")
    partes = [f"## {titulo}\n\n{texto(material[chave])}" for chave, titulo in CAMPOS.items()]
    saida = {"ETAPA.md": "\n\n".join(partes) + "\n"}
    if html:
        saida["prototipo.html"] = texto(material["html"])
    return saida


def resposta(item, fonte):
    aprendizado = item["material"]["learning"]
    tipo = aprendizado.get("kind")
    if tipo == "technical" and set(aprendizado) == {"kind", "change"}:
        linha = texto(aprendizado["change"])
    elif tipo == "product" and set(aprendizado) == {"kind", "question"}:
        linha = texto(aprendizado["question"])
    elif aprendizado == {"kind": "none"}:
        linha = "nenhuma"
    else:
        raise Recusa("aprendizado inválido")
    if linha != linha.strip() or len(linha.splitlines()) != 1:
        raise Recusa("o aprendizado precisa caber em uma linha")
    ver = " Baixe prototipo.html e abra no navegador." if item["kind"] == "prototype" else ""
    resumo = texto(item["comment"])
    if len(resumo) > 800 or "aprendizado:" in resumo.casefold():
        raise Recusa("resposta extensa ou com aprendizado duplicado")
    return f"{resumo}\n\n{fonte} (ETAPA.md).{ver}\n\nAprendizado: {linha}"


def privacidade(partes):
    for parte in partes:
        exigir_sem_segredo("etapa", parte)
        conferir_texto(parte)
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_JOB") == "apply":
        return
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "etapa.txt"
        arquivo.write_text("\n".join(partes), encoding="utf-8")
        subprocess.run(
            args=[sys.executable, "-m", "scripts.aprender.vazamento", "--tudo-que-sobe", str(arquivo)],
            env={**os.environ, "GIT_EDITOR": ":"},
            check=True,
        )


def api(caminho, metodo=None, **dados):
    args = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{caminho}"]
    if metodo:
        args.extend(["--method", metodo])
    if dados:
        args.extend(["--input", "-"])
    feito = subprocess.run(args, input=json.dumps(dados), capture_output=True, text=True, check=True)
    return json.loads(feito.stdout)


def guardar(ramo, base, titulo, arquivos_da_etapa):
    arvore = api("git/commits/" + base)["tree"]["sha"]
    entradas = [
        {"path": nome, "mode": "100644", "type": "blob", "content": valor} for nome, valor in arquivos_da_etapa.items()
    ]
    nova = api("git/trees", base_tree=arvore, tree=entradas)
    novo = api("git/commits", message=titulo, tree=nova["sha"], parents=[base])
    referencia = f"refs/heads/{ramo}"
    try:
        api("git/refs", ref=referencia, sha=novo["sha"])
    except subprocess.CalledProcessError:
        if api(f"git/ref/heads/{ramo}").get("ref") != referencia:
            raise
        return False
    return True


def publicar(item, repo, base):
    n = item["number"]
    if (
        type(n) is not int
        or n <= 0
        or item.get("duplicate_of")
        or (item["tag"], item["route"]) != ("step", "requested-step")
    ):
        raise Recusa("não é uma etapa independente")
    ramo = f"etapa/{n}"
    fonte = f"https://github.com/{repo}/tree/{ramo}"
    titulo = f"Etapa da issue #{n}"
    material = arquivos(item)
    comentario = resposta(item, fonte)
    aprendizado = item["material"]["learning"]
    pedido = f"Aprendizado da issue #{n}"
    corpo = f"{aprendizado.get('change', '')}\n\nOrigem: https://github.com/{repo}/issues/{n}\nFonte: {fonte}"
    privacidade([titulo, *material, *material.values(), comentario, pedido, corpo])
    if not guardar(ramo, base, titulo, material):
        print(f"::warning::Já existe {ramo}. Confira o comentário e o pedido antes de retomar.")
        estado.main("issue", str(n), estado.BLOQUEIO)
        return
    if aprendizado["kind"] == "technical":
        filho = api("issues", title=pedido, body=corpo)
        comentario += f"\nPedido: https://github.com/{repo}/issues/{int(filho['number'])}"
    exigir_sem_segredo("comentário", comentario)
    api(f"issues/{n}/comments", body=comentario)
    if aprendizado["kind"] == "product":
        estado.main("issue", str(n), estado.PESSOA)
    if aviso := pesquisa_no_mapa.registrar(api, repo, item):
        print(f"::warning::{aviso}")


if __name__ == "__main__":
    plano = json.loads((Path(os.environ["RUNNER_TEMP"]) / "plan.json").read_text(encoding="utf-8"))
    entrada = next(uma for uma in plano["issues"] if uma["number"] == int(sys.argv[1]))
    publicar(entrada, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"])
