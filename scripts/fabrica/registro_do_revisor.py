import json
import os
import re
import subprocess
import sys
from pathlib import Path

from scripts.fabrica.porteiro import da_fabrica, no_laco
from scripts.freios.github_api import Cliente, ler_pr
from scripts.freios.registro_da_pr import com_veredito
from scripts.freios.registro_texto import falta_do_head

ACHADOS = "/tmp/achados.json"
SECOES = ("Standards", "Spec")


class Recusa(Exception):
    pass


def uma_linha(texto):
    return re.sub(r"\s+", " ", texto.replace("|", "/").replace("<!--", "")).strip()


def em_achado(um):
    return {
        "arquivo": re.sub(r"\s", "_", um["path"]),
        "linha": um["line"],
        "oque": uma_linha(um["title"]),
        "repeticao": um["repetition"],
        "perigo": um["danger"],
        "prova": uma_linha(um["proof"]),
        "seguranca": um["security"],
    }


def conferir_coerencia(parecer, texto, limpo):
    ditos = {nome: re.findall(rf"(?m)^## {nome}: (PASS|CHANGES REQUESTED)\b", texto) for nome in SECOES}
    if any(len(dito) != 1 for dito in ditos.values()):
        raise Recusa("o parecer não tem as duas seções com o resultado")
    passou = all(dito == ["PASS"] for dito in ditos.values())
    passou_nos_dados = parecer["standards"] == parecer["spec"] == "PASS"
    if not passou == passou_nos_dados == limpo:
        raise Recusa("o parecer se contradiz: o texto, os dados e a conta dos achados não dão o mesmo resultado")


def registrador(ambiente, parecer, *extra):
    comando = [sys.executable, "-m", "scripts.freios.registrar_na_pr", "revisao", "--achados", ACHADOS]
    quem = [
        "--autor",
        ambiente.get("PR_AUTHOR", "agent-implement"),
        "--revisor",
        f"agent-review (execução {ambiente['GITHUB_RUN_ID']})",
    ]
    qual = ["--pr", ambiente["PR_NUMBER"], "--head", ambiente["HEAD_SHA"], "--risco", parecer["risk"]]
    qual.extend(["--muda-produto", parecer.get("product", "dúvida")])
    qual.extend(["--exige-pessoa", parecer.get("requiresHuman", "dúvida")])
    return subprocess.run(
        [*comando, *quem, *qual, *extra], capture_output=True, text=True, encoding="utf-8", check=False
    ).stdout


def head_e_registros(ambiente):
    pr = ler_pr(Cliente(ambiente), ambiente["PR_NUMBER"])
    return pr["head"], com_veredito(pr["registros"])


def desarmar(ambiente):
    numero = ambiente["PR_NUMBER"]
    if Cliente(ambiente).pedir("GET", f"pulls/{numero}")["auto_merge"]:
        subprocess.run(["gh", "pr", "merge", numero, "--disable-auto"], check=True)


def registrar(ambiente, pasta):
    head = ambiente["HEAD_SHA"]
    if ambiente["LEFT_SHA"] != head:
        return "A revisão fez commit: quem aprova é a próxima, que lê só a diferença."
    if head_e_registros(ambiente)[0] != head:
        return "A PR recebeu outro commit durante a revisão: este parecer não vale para ele."
    parecer = json.loads((pasta / "review-findings.json").read_text(encoding="utf-8"))
    Path(ACHADOS).write_text(json.dumps([em_achado(um) for um in parecer["findings"]]), encoding="utf-8")
    ensaio = re.findall(r"(?m)^ *Veredito: (CLEAN|FINDINGS)$", registrador(ambiente, parecer))
    if len(ensaio) != 1:
        raise Recusa("o registrador não aceitou os achados deste parecer")
    conferir_coerencia(parecer, (pasta / "review-verdict.md").read_text(encoding="utf-8"), ensaio == ["CLEAN"])
    desarmar(ambiente)
    publicado = registrador(ambiente, parecer, "--publicar")
    if "Publicado; " not in publicado:
        raise Recusa("o registrador não confirmou a publicação")
    atual, registros = head_e_registros(ambiente)
    if atual != head or not any(not falta_do_head(textos, head, "") for textos in registros):
        raise Recusa("o registro não apareceu na PR")
    return f"Registro publicado no head {head}."


def main(ambiente):
    cliente = Cliente(ambiente)
    pr = cliente.pedir("GET", f"pulls/{ambiente['PR_NUMBER']}")
    rascunho = pr["draft"] and da_fabrica(pr, cliente.repositorio)
    if not no_laco({**pr, "draft": False} if rascunho else pr, cliente.repositorio):
        return 0
    try:
        print(registrar(ambiente, Path("/tmp/delivery")))
    except Recusa as erro:
        print(f"::error::{erro}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(dict(os.environ)))
