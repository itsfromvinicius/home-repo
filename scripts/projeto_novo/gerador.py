import argparse
import json
import re
import sys
from pathlib import Path

MODELO = Path(__file__).with_name("modelo")
CHAMADA = Path(__file__).resolve().parents[1] / "fabrica" / "chamada.yml"
ETIQUETA_DA_CHAMADA = "@v0\n"
PONTEIRO = ".github/workflows/fabrica.yml"
CONTRATO = "wiki/contrato.json"
ESTATICOS = {
    "AGENTS.md": "AGENTS.md.modelo",
    "wiki/index.md": "index.md.modelo",
    "wiki/primeira-tarefa.md": "primeira-tarefa.md.modelo",
}
SHA_INTEIRO = re.compile(r"[0-9a-f]{40}")
REFERENCIA = re.compile(r"^ *uses: *(\S+@[0-9a-f]{40})$", re.MULTILINE)


class Recusa(ValueError):
    pass


def ponteiro(sha):
    if not SHA_INTEIRO.fullmatch(sha):
        raise Recusa(f"«{sha}» não é um SHA inteiro (40 hexadecimais): etiqueta e branch mudam sozinhas")
    texto = CHAMADA.read_text(encoding="utf-8")
    if texto.count(ETIQUETA_DA_CHAMADA) != 1:
        raise Recusa(f"{CHAMADA.name} não tem exatamente uma referência @v0 para fixar")
    return texto.replace(ETIQUETA_DA_CHAMADA, f"@{sha}\n")


def contrato(declarado):
    intencao, limites, verificacao = (declarado[campo] for campo in ("intencao", "limites", "verificacao"))
    if not intencao.strip():
        raise Recusa("falta a intenção do projeto")
    if not limites or not all(limite.strip() for limite in limites):
        raise Recusa("falta pelo menos um limite, e nenhum pode ser vazio")
    if not verificacao.strip() or len(verificacao.splitlines()) != 1:
        raise Recusa("a verificação é um comando só, numa linha")
    dados = {"intencao": intencao, "limites": list(limites), "verificacao": verificacao}
    return json.dumps(dados, ensure_ascii=False, indent=2) + "\n"


def exigir_pasta_vazia(destino):
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        raise Recusa(f"{destino} já tem conteúdo: o gerador só escreve em pasta nova ou vazia")


def gerar(destino, sha, declarado):
    destino = Path(destino)
    arquivos = {nome: (MODELO / modelo).read_text(encoding="utf-8") for nome, modelo in ESTATICOS.items()}
    arquivos[PONTEIRO] = ponteiro(sha)
    arquivos[CONTRATO] = contrato(declarado)
    exigir_pasta_vazia(destino)
    for nome, texto in arquivos.items():
        caminho = destino / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8", newline="\n")
    return sorted(arquivos)


def recibo(projeto, base, arquivos, codigo=None):
    projeto = Path(projeto)
    dados = json.loads((projeto / CONTRATO).read_text(encoding="utf-8"))
    referencia = REFERENCIA.search((projeto / PONTEIRO).read_text(encoding="utf-8"))
    if not referencia:
        raise Recusa(f"{PONTEIRO} não aponta para um SHA inteiro")
    linhas = [
        "# Recibo",
        f"- Base: {base}",
        f"- Ponteiro: {referencia[1]}",
        f"- Comando: {dados['verificacao']}",
        f"- Código de saída: {'não executado' if codigo is None else codigo}",
        f"- Arquivos: {', '.join(arquivos)}",
        "- Workflow central: não executado externamente",
    ]
    return "\n".join(linhas) + "\n"


def main(argv=None, saida=sys.stdout):
    analisador = argparse.ArgumentParser(prog="python -m scripts.projeto_novo.gerador")
    analisador.add_argument("destino")
    analisador.add_argument("--sha", required=True, help="SHA inteiro do home-repo")
    analisador.add_argument("--intencao", required=True)
    analisador.add_argument("--limite", action="append", required=True, help="repita para cada limite")
    analisador.add_argument("--verificacao", required=True, help="um comando, só registrado, nunca executado")
    args = analisador.parse_args(argv)
    try:
        declarado = {"intencao": args.intencao, "limites": args.limite, "verificacao": args.verificacao}
        arquivos = gerar(args.destino, args.sha, declarado)
    except Recusa as recusa:
        saida.write(f"✗ {recusa}\n")
        return 1
    tarefa = (Path(args.destino) / "wiki/primeira-tarefa.md").read_text(encoding="utf-8")
    saida.write(tarefa + "\n" + recibo(args.destino, "sem commit (pasta recém-gerada)", arquivos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
