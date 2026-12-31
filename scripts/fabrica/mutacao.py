import json
import re
import sys
from pathlib import Path

from scripts.fabrica.entrega import AVISO_DA_MEDICAO, MEDICAO, MEDICAO_NO_FIM, SECAO_MEDIDA, git
from scripts.freios.segredo import achar_na_linha
from scripts.mutar import relatorio

SECAO = re.compile(SECAO_MEDIDA, re.M)
TITULO = re.compile(rf"^{re.escape(MEDICAO)}[ \t]*$", re.M)
TITULO_DO_AGENTE = "## Mutação, texto do implementador"
COMMIT = re.compile("[0-9a-f]{40}")
LETRAS = 15000
LINHAS_DA_SAIDA = 15


def _publicavel(texto):
    texto = texto.encode("utf-8", "replace").decode("utf-8")
    linhas = ["(linha omitida: parece segredo)" if achar_na_linha(linha) else linha for linha in texto.split("\n")]
    limpo = "\n".join(linhas).replace("factory:reviewed", "factory-reviewed").replace("<!--", "<! --")
    if len(limpo) <= LETRAS:
        return limpo
    return limpo[:LETRAS].rsplit("\n", 1)[0] + "\n(cortado: a lista inteira está no log desta etapa)"


def _secao(resumo, detalhe):
    detalhe = _publicavel(detalhe)
    cerca = "~" * (max([3, *map(len, re.findall("~+", detalhe))]) + 1)
    return "\n".join([MEDICAO, "", *resumo, "", AVISO_DA_MEDICAO, "", cerca, detalhe, cerca])


def _resumo(dados):
    vivos = relatorio.contar(dados, "vivo")
    sem_teste = dados["mutantes"] and not any(relatorio.contar(dados, estado) for estado in relatorio.TESTADOS)
    if dados["problemas"] or sem_teste or relatorio.contar(dados, "nao_rodado"):
        return f"**Mutação:** incompleta, {vivos} sobreviventes até onde mediu."
    if vivos:
        return f"**Mutação:** completa, {vivos} sobreviventes sem motivo."
    if not dados["mutantes"]:
        return "**Mutação:** sem linha mutável, nada foi medido."
    return "**Mutação:** completa, sem sobreviventes."


def _ler(arquivo):
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        return _resumo(dados), relatorio.texto(dados)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def _comum(arquivo):
    return arquivo.is_file() and not arquivo.is_symlink()


def montar(pasta, head):
    pasta = Path(pasta)
    exato = pasta / f"{head}.json"
    medidos = [a for a in pasta.glob("*.json") if _comum(a) and COMMIT.fullmatch(a.stem)]
    for arquivo in sorted(medidos, key=lambda a: (a == exato, a.stat().st_mtime), reverse=True):
        lido = _ler(arquivo)
        if lido:
            resumo = [lido[0], f"Commit medido: {arquivo.stem}."]
            if arquivo != exato:
                resumo.append(f"O commit final, {head}, não foi medido.")
            return _secao(resumo, lido[1]), arquivo == exato
    saida = pasta / "saida.txt"
    linhas = saida.read_text(encoding="utf-8", errors="replace").splitlines() if _comum(saida) else []
    fim = "\n".join(linhas[-LINHAS_DA_SAIDA:])
    resumo = ["**Mutação:** não medida, a ferramenta não deixou resultado.", f"Commit sem medição: {head}."]
    return _secao(resumo, fim or "O agente não rodou a medição ou ela não escreveu nada."), False


def ultima(textos):
    achadas = [m.group(0) for texto in textos for m in SECAO.finditer((texto or "").replace("\r\n", "\n"))]
    return achadas[-1] if achadas else None


def main(argv):
    pasta, corpo = argv
    secao, mediu = montar(pasta, git("rev-parse", "HEAD").strip())
    print(secao)
    corpo = Path(corpo)
    if _comum(corpo):
        antes = MEDICAO_NO_FIM.sub("", corpo.read_text(encoding="utf-8", errors="replace")).rstrip()
        antes = TITULO.sub(TITULO_DO_AGENTE, antes)
        corpo.write_text(f"{antes}\n\n{secao}\n", encoding="utf-8")
    if mediu:
        return 0
    print("::error title=Mutação não medida::O commit final não tem medição; a PR segue e o motivo está no corpo dela.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
