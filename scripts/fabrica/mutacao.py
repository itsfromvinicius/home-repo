import json
import re
import sys
from pathlib import Path

from scripts.fabrica.entrega import MEDICAO, git
from scripts.freios.segredo import achar_na_linha
from scripts.mutar import relatorio

SECAO = re.compile(rf"^{re.escape(MEDICAO)}\n.*?^(~{{4,}})\n.*?^\1$", re.M | re.S)
LETRAS = 15000
LINHAS_DA_SAIDA = 15
AVISO = "Medido pelo implementador na própria máquina da Fábrica: orienta a revisão, não aprova nem trava a PR."


def _publicavel(texto):
    linhas = ["(linha omitida: parece segredo)" if achar_na_linha(linha) else linha for linha in texto.split("\n")]
    limpo = "\n".join(linhas).replace("factory:reviewed", "factory-reviewed").replace("<!--", "<! --")
    if len(limpo) <= LETRAS:
        return limpo
    return limpo[:LETRAS].rsplit("\n", 1)[0] + "\n(cortado: a lista inteira está no log desta etapa)"


def _secao(resumo, detalhe):
    detalhe = _publicavel(detalhe)
    cerca = "~" * (max([3, *map(len, re.findall("~+", detalhe))]) + 1)
    return "\n".join([MEDICAO, "", *resumo, "", AVISO, "", cerca, detalhe, cerca])


def _resumo(dados):
    vivos = relatorio.contar(dados, "vivo")
    if dados["problemas"] or relatorio.contar(dados, "nao_rodado"):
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
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def montar(pasta, head):
    pasta = Path(pasta)
    exato = pasta / f"{head}.json"
    outros = sorted(pasta.glob("*.json"), key=lambda a: a.stat().st_mtime, reverse=True)
    for arquivo in [exato, *(a for a in outros if a != exato)]:
        lido = _ler(arquivo)
        if lido:
            resumo = [lido[0], f"Commit medido: {arquivo.stem}."]
            if arquivo != exato:
                resumo.append(f"O commit final, {head}, não foi medido.")
            return _secao(resumo, lido[1]), arquivo == exato
    try:
        fim = "\n".join(
            (pasta / "saida.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-LINHAS_DA_SAIDA:]
        )
    except OSError:
        fim = ""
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
    if corpo.is_file() and not corpo.is_symlink():
        antes = SECAO.sub("", corpo.read_text(encoding="utf-8", errors="replace")).rstrip()
        corpo.write_text(f"{antes}\n\n{secao}\n", encoding="utf-8")
    if mediu:
        return 0
    print("::error title=Mutação não medida::O commit final não tem medição; a PR segue e o motivo está no corpo dela.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
