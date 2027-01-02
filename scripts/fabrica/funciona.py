import ast
import json
import re
import sys
from pathlib import Path

from scripts.fabrica.entrega import git, sem_palavras_de_fechar
from scripts.fabrica.ultima_revisao import TESTES_DE_TELA, de_teste
from scripts.freios.registro_da_pr import CAMINHOS_SENSIVEIS
from scripts.freios.registro_da_pr import TITULO as CARTAO
from scripts.freios.registro_texto import igual, linhas_do_corpo
from scripts.freios.segredo import achar_na_linha

SIM, NAO, NAO_DEU, SO_TEXTO = "sim", "não", "não deu para ver", "só texto"
TITULO = "Funciona"
PRINT = re.compile(r"/tmp/evidence/[\w.-]+\.png")
RODA_TESTE = re.compile(
    r"(?<![\w.-])(?:(?:python[\d.]*\s+(?:-[A-Za-z]\s+)*-m\s+)?(?:unittest|pytest)"
    r"|(?:npx\s+)?vitest|p?npm\s+(?:run\s+)?test|node\s+--test)\b"
)
OUTRO_USO = re.compile(
    r"(?<![\w./-])(?:\./\w|(?:python3?|node|bash|sh|npx|npm|tsx|curl|gh|agent-browser|navegador|simulador)\b)", re.I
)


def importados(caminho):
    try:
        arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return set()
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom) and no.module:
            nomes.add(no.module)
            nomes.update(f"{no.module}.{um.name}" for um in no.names)
        elif isinstance(no, ast.Import):
            nomes.update(um.name for um in no.names)
    return nomes


def ensaia(caminho):
    return "scripts.fabrica.simulador.Simulador" in importados(caminho)


def coberto_pelo_ensaio(arquivo, raiz):
    if not arquivo.startswith("scripts/fabrica/") or not arquivo.endswith(".py"):
        return False
    modulo = arquivo.removesuffix(".py").replace("/", ".")
    testes = (raiz / "scripts/fabrica").glob("test_*.py")
    return any(ensaia(teste) and modulo in importados(teste) for teste in testes)


def teste_que_ensaia(comando, raiz):
    for nome in re.findall(r"scripts(?:[./]\w+)+", comando):
        partes = nome.replace("/", ".").removesuffix(".py").split(".")
        if any(ensaia(raiz.joinpath(*partes[:fim]).with_suffix(".py")) for fim in range(len(partes), 1, -1)):
            return True
    return False


def so_teste_de_unidade(usado, raiz):
    resto, testes = RODA_TESTE.subn(" ", usado)
    return bool(testes) and not OUTRO_USO.search(resto) and not teste_que_ensaia(usado, raiz)


def so_texto(arquivos):
    return all(nome.lower().endswith(".md") and not nome.startswith(CAMINHOS_SENSIVEIS) for nome in arquivos)


def so_de_teste(arquivos):
    resto = [nome for nome in arquivos if not (de_teste(nome) or nome.endswith(TESTES_DE_TELA))]
    return len(resto) < len(arquivos) and so_texto(resto)


def falta_no_uso(resposta, arquivos, raiz):
    for campo, nome in (("used", "o que foi usado"), ("where", "onde ver")):
        if not resposta.get(campo, "").strip():
            return f"falta dizer {nome}"
    if not so_de_teste(arquivos) and so_teste_de_unidade(resposta["used"], raiz):
        return "teste de unidade sozinho não responde: use a mudança pela entrada real"
    for imagem in PRINT.findall(resposta["where"]):
        if not Path(imagem).is_file():
            return f"o print {imagem} não existe"
    return None


def falta_no_que_nao_se_viu(resposta, depois, arquivos, raiz):
    if not resposta.get("reason", "").strip():
        return "ficou prova para depois sem o motivo de não existir antes da mescla, em `reason`"
    arquivo = resposta.get("unseen", "").strip()
    if arquivo not in arquivos or so_texto([arquivo]):
        return "diga em `unseen` qual arquivo da mudança, com efeito em execução, não deu para ver"
    if coberto_pelo_ensaio(arquivo, raiz):
        return f"o ensaio cobre {arquivo}: ensaie o caminho inteiro com o simulador"
    if not depois:
        return "o que não deu para ver precisa ir em `proofAfterMerge`, com o comando que vai conferir"
    return None


def incompleta(parecer, arquivos, raiz):
    resposta = parecer["works"]
    if not resposta.get("result", "").strip():
        return "falta dizer o resultado"
    depois = parecer.get("proofAfterMerge")
    if resposta["answer"] == SO_TEXTO:
        if not so_texto(arquivos):
            return "a mudança tem efeito em execução: não é só texto"
        return "mudança só de texto não ganha espera: deixe `proofAfterMerge` vazio" if depois else None
    if resposta["answer"] == NAO_DEU:
        return falta_no_que_nao_se_viu(resposta, depois, arquivos, raiz)
    falta = falta_no_uso(resposta, arquivos, raiz)
    if falta or not depois or resposta["answer"] != SIM:
        return falta
    return falta_no_que_nao_se_viu(resposta, depois, arquivos, raiz)


def motivo_da_parada(resposta):
    if falta := resposta.get("incomplete"):
        return f"a revisão não respondeu se a mudança funciona, mesmo devolvida uma vez: {falta}"
    if resposta["answer"] == NAO:
        return "a revisão usou a mudança e ela não funciona, depois dos consertos que cabiam nela"
    return None


def publica(texto):
    linha = sem_palavras_de_fechar(" ".join((texto or "").replace("<!--", "").split()))
    linha = PRINT.sub(lambda achado: f"print {Path(achado[0]).name}, no comentário da revisão", linha)
    return "[omitido]" if achar_na_linha(linha) else linha


def secao(parecer):
    resposta = parecer["works"]
    veredito = "não respondido" if resposta.get("incomplete") else resposta["answer"]
    linhas = [f"## {TITULO}", "", f"**{TITULO}: {veredito}.** {publica(resposta.get('result'))}"]
    campos = [("used", "Usado"), ("where", "Onde ver")]
    if resposta["answer"] == NAO_DEU or parecer.get("proofAfterMerge"):
        campos.append(("reason", "Por que só depois"))
    for campo, rotulo in campos:
        if valor := publica(resposta.get(campo)):
            linhas.append(f"- {rotulo}: {valor}")
    linhas += [f"- Primeiro caso real: {publica(um)}" for um in parecer.get("proofAfterMerge", [])]
    return "\n".join(linhas)


def sem_secao(corpo):
    ficam, dentro, escrita = [], False, False
    for linha, crua in zip(linhas_do_corpo(corpo), corpo.split("\n"), strict=True):
        if linha.nivel in (1, 2):
            dentro, escrita = linha.nivel == 2 and igual(linha.texto, TITULO), False
        elif crua.strip():
            escrita = True
        elif escrita:
            dentro = False
        if not dentro:
            ficam.append(crua)
    return "\n".join(ficam)


def no_alto(corpo, texto):
    corpo = sem_secao(corpo.replace("\r\n", "\n"))
    linhas, cruas = linhas_do_corpo(corpo), corpo.split("\n")
    cheias = [i for i, crua in enumerate(cruas) if crua.strip()]
    onde = 0
    if cheias and linhas[cheias[0]].nivel == 2 and igual(linhas[cheias[0]].texto, CARTAO):
        onde = next((i for i in range(cheias[0] + 1, len(linhas)) if linhas[i].nivel in (1, 2)), len(linhas))
    antes, depois = "\n".join(cruas[:onde]).strip("\n"), "\n".join(cruas[onde:]).strip("\n")
    return "\n\n".join(um for um in (antes, texto, depois) if um) + "\n"


def main(base):
    parecer = json.load(sys.stdin)
    nomes = git("diff", "--name-only", "--no-renames", "-z", f"refs/remotes/origin/{base}...HEAD")
    arquivos = [nome for nome in nomes.split("\0") if nome]
    falta = incompleta(parecer, arquivos, Path.cwd())
    parecer["works"]["incomplete"] = falta or ""
    json.dump({"incomplete": falta, "section": secao(parecer)}, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
