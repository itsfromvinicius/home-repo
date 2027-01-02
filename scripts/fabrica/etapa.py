import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.fabrica import estado, passo_do_mapa, pergunta_do_dono
from scripts.fabrica.contexto_mapa import rodape
from scripts.fabrica.entrega import Recusa, conferir_texto, exigir_sem_segredo

MEDICAO = {
    "protocol": "Protocolo",
    "commands": "Comandos",
    "data": "Registros da medição",
    "result": "Resultado",
    "limits": "Limites",
}


def texto(valor):
    if not isinstance(valor, str) or not valor.strip() or "\0" in valor:
        raise Recusa("material incompleto")
    return valor


APRENDIZADO = {"none": set(), "technical": {"change"}, "product": {"question"}}


def aprendizado(item):
    if item["kind"] == "prototype":
        return "none", ""
    dados = item["material"].get("learning")
    tipo = dados.get("kind") if isinstance(dados, dict) else None
    if tipo not in APRENDIZADO or set(dados) != {"kind"} | APRENDIZADO[tipo]:
        raise Recusa("aprendizado inválido")
    linha = "".join(texto(dados[campo]) for campo in APRENDIZADO[tipo])
    if len(linha.splitlines()) > 1:
        raise Recusa("o aprendizado precisa caber em uma linha")
    return tipo, linha


def arquivos(item):
    tipo = item["kind"]
    fora = "escolha" if tipo == "prototype" else "learning"
    material = {c: v for c, v in item["material"].items() if c != fora}
    if tipo == "research" and set(material) == {"texto"}:
        return {"ETAPA.md": texto(material["texto"])}
    if tipo == "prototype" and set(material) == {"html"}:
        return {"prototipo.html": texto(material["html"])}
    if tipo == "benchmark" and set(material) == set(MEDICAO):
        if not any(c.isdigit() for c in texto(material["result"])):
            raise Recusa("medição sem números")
        partes = [f"## {titulo}\n\n{texto(material[chave])}" for chave, titulo in MEDICAO.items()]
        return {"ETAPA.md": "\n\n".join(partes) + "\n"}
    raise Recusa("campos inesperados ou ausentes na etapa")


SEM_ESCOLHA = "este protótipo serve ou o que muda nele?"


def pergunta_da_escolha(item):
    dados = item["material"].get("escolha")
    if item["kind"] != "prototype" or dados is None:
        return ""
    if not pergunta_do_dono.valida(dados):
        raise Recusa("escolha inválida")
    return f"Decisão nova: {dados['pergunta']}\n\n{pergunta_do_dono.escrever(dados)}"


def decisao_da_etapa(etapa, aprendido, escolha):
    tipo, linha = aprendido
    if etapa == "prototype" and not escolha:
        return f"\n\nDecisão nova: {SEM_ESCOLHA}"
    return f"\n\nDecisão nova: {linha}" if tipo == "product" else ""


def resposta(item, fonte):
    resumo = texto(item["comment"])
    if len(resumo) > 800:
        raise Recusa("resposta extensa")
    return resumo.strip() + rodape(item["kind"], fonte)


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


def api(caminho, **dados):
    args = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{caminho}"]
    if dados:
        args.extend(["--input", "-"])
    feito = subprocess.run(args, input=json.dumps(dados), capture_output=True, text=True, check=False)
    if feito.returncode:
        sys.stderr.write(feito.stderr)
        feito.check_returncode()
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


def comentar(n, comentario, versao):
    exigir_sem_segredo("comentário", comentario)
    publicado = api(f"issues/{n}/comments", body=comentario)
    if versao and (motivo := passo_do_mapa.concluir(n, publicado, comentario)):
        api(f"issues/{n}/comments", body=f"Etapa não fechada: {motivo}.")


def comentar_escolha(n, escolha):
    if escolha:
        comentar(n, escolha, None)


def pedido_tecnico(repo, n, fonte, aprendido):
    tipo, linha = aprendido
    if tipo != "technical":
        return "", ""
    return f"Aprendizado da issue #{n}", f"{linha}\n\nOrigem: https://github.com/{repo}/issues/{n}\nFonte: {fonte}"


def abrir(repo, n, titulo, corpo):
    filho = api("issues", title=titulo, body=corpo)
    api(f"issues/{n}/comments", body=f"Pedido: https://github.com/{repo}/issues/{int(filho['number'])}")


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
    titulo = f"Etapa da issue #{n}"
    material = arquivos(item)
    fonte = f"https://github.com/{repo}/blob/{ramo}/{next(iter(material))}"
    comentario = resposta(item, fonte)
    tipo, linha = aprendizado(item)
    pedido, corpo = pedido_tecnico(repo, n, fonte, (tipo, linha))
    versao = None
    if tipo != "product" and estado.CATALOGO["agent:" + item["kind"]]["fechaNoMapa"]:
        versao = json.loads(os.getenv("VERSOES", "{}")).get(f"mapa:{n}")
    if versao:
        comentario += f"\n\n<!-- mapa:{versao} -->"
    escolha = pergunta_da_escolha(item)
    comentario += decisao_da_etapa(item["kind"], (tipo, linha), escolha)
    privacidade([titulo, *material, *material.values(), comentario, pedido, corpo, escolha])
    if not guardar(ramo, base, titulo, material):
        print(f"::warning::Já existe {ramo}. Confira o comentário antes de retomar.")
        estado.main("issue", str(n), estado.BLOQUEIO)
        return
    comentar(n, comentario, versao)
    comentar_escolha(n, escolha)
    if pedido:
        abrir(repo, n, pedido, corpo)
    if item["kind"] == "prototype" or tipo == "product":
        estado.main("issue", str(n), estado.PESSOA)


if __name__ == "__main__":
    plano = json.loads((Path(os.environ["RUNNER_TEMP"]) / "plan.json").read_text(encoding="utf-8"))
    entrada = next(uma for uma in plano["issues"] if uma["number"] == int(sys.argv[1]))
    publicar(entrada, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"])
