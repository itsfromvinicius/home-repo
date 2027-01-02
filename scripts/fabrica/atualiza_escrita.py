import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

from scripts.fabrica.porteiro import caminho_seguro
from scripts.freios.contexto import casa
from scripts.freios.segredo import achar_na_linha

LIMITES = Path(__file__).resolve().parents[1] / "freios/limites.json"
MANIFESTO = "manifesto.json"
MOTIVOS = "motivos.json"
SOBRAS = {".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".gitconfig", ".gitmodules", ".mcp.json"}
SOBRAS |= {".vscode", ".idea", ".ripgreprc", "settings.json", "settings.local.json", "package.json"}
CABECALHO = "**Arquivos mudados fora do conflito**"


class Recusa(RuntimeError):
    pass


def recusar(nome, regra):
    raise Recusa(f"arquivo `{caminho_seguro(nome)}` barrado pela regra: {regra}")


def e_segredo_pelo_nome(nome):
    ultimo = nome.rsplit("/", 1)[-1].lower()
    if ultimo.startswith(".env.") and ultimo.endswith(("example", "sample")):
        return False
    limites = json.loads(LIMITES.read_text(encoding="utf-8"))
    return any(casa(glob, ultimo) for glob in limites["segredo"]["arquivos_proibidos"])


def exigir_dentro(nome):
    partes = nome.split("/")
    if nome.startswith("/") or {"", ".", ".."} & set(partes):
        recusar(nome, "fora do repositório")
    if ".git" in (parte.lower() for parte in partes):
        recusar(nome, "dentro de `.git/`")


def exigir_link_dentro(nome, alvo):
    resolvido = os.path.normpath(os.path.join(os.path.dirname(nome), alvo))
    if os.path.isabs(alvo) or resolvido.split("/")[0] == "..":
        recusar(nome, "link para fora do repositório")
    if ".git" in resolvido.lower().split("/"):
        recusar(nome, "link para dentro de `.git/`")


def versionavel(foto):
    return foto is not None and (stat.S_ISREG(foto[0]) or stat.S_ISLNK(foto[0]))


def sobra_do_cercado(nome, antes, caminho):
    if "__pycache__" in nome.split("/"):
        return True
    return antes is None and nome.rsplit("/", 1)[-1] in SOBRAS and caminho.lstat().st_size <= 2


def mudancas(antes, depois, pasta, conflitos):
    mudados = {nome for nome in antes.keys() | depois.keys() if antes.get(nome) != depois.get(nome)}
    resto = sorted(mudados - set(conflitos))
    for nome in [*conflitos, *resto]:
        velho, novo = antes.get(nome), depois.get(nome)
        if versionavel(novo):
            if nome not in conflitos and sobra_do_cercado(nome, velho, pasta / nome):
                continue
            exigir_dentro(nome)
            yield nome, novo
        elif versionavel(velho) or nome in conflitos:
            exigir_dentro(nome)
            yield nome, None
        elif ".git" in nome.split("/"):
            exigir_dentro(nome)


def empacotar(pasta, saida, lidos):
    saida.mkdir(parents=True)
    manifesto = []
    for numero, (nome, foto) in enumerate(lidos):
        if foto is None:
            manifesto.append({"nome": nome, "tipo": "apagado"})
        elif stat.S_ISLNK(foto[0]):
            manifesto.append({"nome": nome, "tipo": "link", "alvo": os.readlink(pasta / nome)})
        else:
            modo = "100755" if foto[0] & stat.S_IXUSR else "100644"
            manifesto.append({"nome": nome, "tipo": "arquivo", "modo": modo, "numero": numero})
            (saida / str(numero)).write_bytes(ler_comum(pasta / nome, nome))
    (saida / MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")


def ler_comum(caminho, nome):
    if caminho.is_symlink() or not caminho.is_file():
        recusar(nome, "deixou de ser arquivo comum")
    with open(caminho, "rb", opener=lambda alvo, modo: os.open(alvo, modo | os.O_NOFOLLOW)) as arquivo:
        if os.path.realpath(f"/proc/self/fd/{arquivo.fileno()}") != os.path.abspath(caminho):
            recusar(nome, "mudou durante a leitura")
        return arquivo.read()


def exigir_pais_comuns(nome):
    for pai in list(Path(nome).parents)[:-1]:
        if pai.is_symlink() or (pai.exists() and not pai.is_dir()):
            recusar(nome, "a pasta dele é um link ou um arquivo")


def remover(nome):
    destino = Path(nome)
    if destino.is_symlink() or destino.is_file():
        destino.unlink()
    elif destino.is_dir():
        shutil.rmtree(destino)


def ignorado(nome):
    comando = ["git", "-c", "core.hooksPath=/dev/null", "check-ignore", "-q", "--", nome]
    return subprocess.run(comando, check=False).returncode == 0


def conferir_item(item, conflitos):
    nome = item["nome"]
    exigir_dentro(nome)
    novo = item["tipo"] != "apagado" and not os.path.lexists(nome) and nome not in conflitos
    if novo and e_segredo_pelo_nome(nome):
        recusar(nome, "arquivo de segredo")
    if item["tipo"] == "link":
        exigir_link_dentro(nome, item["alvo"])
    return not (novo and ignorado(nome))


def aplicar(entrega, conflitos):
    manifesto = json.loads(ler_comum(entrega / MANIFESTO, MANIFESTO))
    itens = [item for item in manifesto if conferir_item(item, conflitos)]
    dados = {
        item["nome"]: ler_comum(entrega / str(item["numero"]), item["nome"])
        for item in itens
        if item["tipo"] == "arquivo"
    }
    for item in itens:
        if item["tipo"] != "arquivo":
            exigir_pais_comuns(item["nome"])
            remover(item["nome"])
    for item in sorted(itens, key=lambda item: item["tipo"] == "link"):
        if item["tipo"] != "apagado":
            gravar(item, dados.get(item["nome"]))
    return [item["nome"] for item in itens]


def gravar(item, dados):
    nome = item["nome"]
    exigir_pais_comuns(nome)
    destino = Path(nome)
    destino.parent.mkdir(parents=True, exist_ok=True)
    remover(nome)
    if item["tipo"] == "link":
        destino.symlink_to(item["alvo"])
    else:
        destino.write_bytes(dados)
        destino.chmod(0o755 if item["modo"] == "100755" else 0o644)


def linhas_do_diff(diff):
    nome, no_trecho = "", False
    for linha in diff.split("\n"):
        if linha.startswith("diff --git "):
            nome, no_trecho = re.split(r' "?b/', linha)[-1].rstrip('"'), False
        elif linha.startswith("@@"):
            no_trecho = True
        elif no_trecho and linha[:1] in ("+", "-"):
            yield nome, linha[0], linha[1:]


def exigir_sem_segredo(diff):
    for nome, sinal, texto in linhas_do_diff(diff):
        if sinal == "+" and (tipo := achar_na_linha(texto)):
            recusar(nome, f"parece {tipo} (segredo não entra)")


def motivos_ditos(entrega):
    try:
        ditos = json.loads(ler_comum(entrega / MOTIVOS, MOTIVOS))
        return {item["file"]: " ".join(str(item["reason"]).split())[:300] for item in ditos}
    except (Recusa, ValueError, TypeError, KeyError):
        return {}


def lista_do_comentario(extras, ditos):
    if not extras:
        return ""
    linhas = [f"- `{caminho_seguro(n)}`: {ditos.get(n) or 'o agente não disse o motivo'}" for n in extras]
    return f"\n\n{CABECALHO}\n\n" + "\n".join(linhas)
