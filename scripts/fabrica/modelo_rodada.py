import json
import subprocess
from pathlib import Path

from scripts import texto_ao_modelo

RAIZ = Path(".agents/skills")
SKILLS = [
    "grill-with-docs/SKILL.md",
    "grilling/SKILL.md",
    "grilling/LAVISH.md",
    "domain-modeling/SKILL.md",
    "domain-modeling/GLOSSARY-FORMAT.md",
    "domain-modeling/ADR-FORMAT.md",
]
CAMINHO = ".sandcastle/agent-workflows/entrevista/prompt.md"
PROMPT = Path(CAMINHO)


def instrucoes(tipo):
    arquivos = SKILLS + (["wayfinder/SKILL.md"] if tipo == "wayfinder" else [])
    partes = [(RAIZ / p).read_text(encoding="utf-8") for p in arquivos]
    return "\n\n".join([*partes, PROMPT.read_text(encoding="utf-8")])


def pedido(tipo, dados):
    return f"{instrucoes(tipo)}\n\nDados públicos JSON:\n{dados}"


def chamar(comando, prompt=None, *, pasta=None, prazo=600):
    return subprocess.run(
        comando, input=prompt, cwd=pasta, capture_output=True, check=True, text=True, timeout=prazo
    ).stdout


def gerar():
    contexto = Path("/tmp/entrada.json").read_text(encoding="utf-8")
    tipo = json.loads(contexto)["tipo"]
    comando = ["claude", "-p", "--tools", "", "--no-session-persistence", "--setting-sources", "user"]
    saida = chamar(comando, texto_ao_modelo.limpar(pedido(tipo, contexto)))
    proposta = json.dumps(json.loads(saida), ensure_ascii=False)
    Path("/tmp/saida.json").write_text(texto_ao_modelo.voltar(proposta), encoding="utf-8")


if __name__ == "__main__":
    gerar()
