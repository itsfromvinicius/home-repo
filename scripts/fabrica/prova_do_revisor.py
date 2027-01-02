import ast
import json
import logging
import subprocess
from pathlib import Path

from scripts.fabrica import prova_de_tela, ultima_revisao
from scripts.fabrica.conserto import MAXIMO, falhava_e_passa, medir_provas
from scripts.fabrica.entrega import git

VEREDITO = Path("/tmp/review-verdict.md")


def casos(commit, nome):
    try:
        arvore = ast.parse(git("show", f"{commit}:{nome}"))
    except (subprocess.CalledProcessError, SyntaxError, ValueError):
        return {}
    modulo = nome.removesuffix(".py").replace("/", ".")
    return {
        f"{modulo}.{classe.name}.{metodo.name}": ast.dump(metodo)
        for classe in arvore.body
        if isinstance(classe, ast.ClassDef)
        for metodo in classe.body
        if isinstance(metodo, ast.FunctionDef) and metodo.name.startswith("test_")
    }


def testes_novos(commit):
    novos = []
    for nome in filter(ultima_revisao.de_teste, ultima_revisao.mexidos(commit)):
        antes = casos(f"{commit}^", nome)
        novos += [teste for teste, corpo in casos(commit, nome).items() if antes.get(teste) != corpo]
    return novos[:MAXIMO]


def provado(commit, ponta):
    if any(falhava_e_passa(teste, f"{commit}^", ponta) for teste in testes_novos(commit)):
        return True
    de_tela = list(filter(ultima_revisao.de_tela, ultima_revisao.mexidos(commit)))[:MAXIMO]
    return any(prova_de_tela.falhava_e_passa(arquivo, f"{commit}^", ponta) for arquivo in de_tela)


def anotar(inicial):
    ultima_revisao.ARQUIVO.unlink(missing_ok=True)
    try:
        ponta = git("rev-parse", "HEAD").strip()
        commits = ultima_revisao.commits_do_revisor(inicial, ponta)
        vistos = [c for c in commits if ultima_revisao.muda_codigo(c) and provado(c, ponta)]
        texto = VEREDITO.read_text(encoding="utf-8", errors="replace") if VEREDITO.is_file() else ""
        dados = json.dumps({"ponta": ponta, "provados": vistos, "provas": medir_provas(texto, ponta)})
        ultima_revisao.ARQUIVO.write_text(dados, encoding="utf-8")
    except (subprocess.CalledProcessError, OSError) as erro:
        logging.warning("não medi os testes do conserto do revisor: %s", type(erro).__name__)
