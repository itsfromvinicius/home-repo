import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from scripts.fabrica import juntar_listas
from scripts.fabrica import repo_de_trabalho as rt
from scripts.fabrica.entrega import github_diferente
from scripts.fabrica.porteiro import caminho_seguro


class Recusa(RuntimeError):
    pass


class RamoAndou(Recusa):
    pass


VEDADAS = (".githooks/", "scripts/freios/", ".github/")
PROTEGIDOS = {".git", ".claude", ".mcp.json", ".gitconfig", ".gitmodules", ".vscode", ".idea", ".ripgreprc"}
PROTEGIDOS |= {".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile"}
PARADA = "A atualização automática parou: "
MARCAS = re.compile(r"^\+(?:<{7,}|>{7,}|\|{7,})(?: |$)|^\+={7,}$", re.MULTILINE)
IDENTIDADE = {
    "GIT_AUTHOR_NAME": "agent-factory[bot]",
    "GIT_AUTHOR_EMAIL": "48294278+itsfromvinicius@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "agent-factory[bot]",
    "GIT_COMMITTER_EMAIL": "48294278+itsfromvinicius@users.noreply.github.com",
}
TRAVA = """#!/bin/sh
while read -r local_ref local_sha remote_ref remote_sha; do
    if [ "$remote_sha" != "$HEAD_ESPERADO" ]; then
        echo 'Branch advanced during update-branch run.' >&2
        exit 1
    fi
done
"""


def rodar(*args, env=None):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )


def git(*args, env=None):
    resultado = rodar(*args, env=env)
    if resultado.returncode:
        raise Recusa(f"git {args[0]} falhou")
    return resultado.stdout.strip()


def merge_limpo(head, base):
    return prever(head, base)[0]


def prever(head, base):
    ancestral = rodar("merge-base", "--is-ancestor", base, head)
    if ancestral.returncode == 0:
        return None, False
    if ancestral.returncode != 1:
        raise Recusa("git merge-base não confirmou a relação entre os commits")
    limpa, arvore, conflitos = juncao_automatica(head, base)
    if not limpa:
        return False, citar(em_github(conflitos)) or False
    novo = git(
        "commit-tree",
        arvore,
        "-p",
        head,
        "-p",
        base,
        "-m",
        "Merge the principal branch into the pull request",
        env={**os.environ, **IDENTIDADE},
    )
    return novo, False


def juncao_automatica(head, base):
    resultado = rodar("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", head, base)
    if resultado.returncode not in (0, 1):
        raise Recusa("git merge-tree falhou sem produzir conflito")
    arvore, *conflitos = resultado.stdout.split("\0")
    if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", arvore):
        raise Recusa("git merge-tree não informou a árvore do conflito")
    return resultado.returncode == 0, arvore, [nome for nome in conflitos if nome]


def em_github(caminhos):
    return [nome for nome in caminhos if nome.split("/")[0] == ".github"]


def ajustes_extras(head, base, novo):
    _, automatica, conflitos = juncao_automatica(head, base)
    mudados = lista_z("diff", "--name-only", "--no-renames", "--no-ext-diff", automatica, novo)
    return sorted(set(mudados) - set(conflitos))


def ajustaveis(head, base, conflitos):
    modos = {}
    for item in lista_z("ls-files", "-s"):
        dados, caminho = item.split("\t", 1)
        modos[caminho] = dict.fromkeys(("2", "3"), dados.split()[0])
    da_pr = lista_z("diff", "--name-only", "--no-renames", f"{base}...{head}")
    livres = (nome for nome in da_pr if nome not in conflitos)
    return [nome for nome in livres if not motivo_nao_gravavel(nome, modos.get(nome, {}))]


def liberados(estado):
    return estado["conflitos"] + estado["ajustaveis"]


def conferir(head, base, novo):
    if git("show", "-s", "--format=%P", novo) != f"{head} {base}":
        raise Recusa("o resultado não é um único merge do head com a principal")
    _, automatica, conflitos = juncao_automatica(head, base)
    if vedados := em_github(conflitos):
        raise Recusa(f"conflito dentro de `.github`: {citar(vedados)}")
    if github_diferente(automatica, novo):
        raise Recusa(".github não ficou idêntica à junção automática do git")
    if github_diferente(base, novo) and not github_diferente(git("merge-base", head, base), head):
        raise Recusa("a PR não muda .github, mas a junção mudou")
    diff = git("diff", "--no-ext-diff", "--no-textconv", "--unified=0", base, novo)
    if MARCAS.search(diff):
        raise Recusa("o merge deixou marcadores de conflito nas linhas da PR")


def conferir_pasta(head, base):
    if rodar("rev-parse", "--verify", "MERGE_HEAD").returncode == 0:
        raise Recusa("o merge ainda está em andamento")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise Recusa("o agente deixou mudanças fora do commit")
    conferir(head, base, "HEAD")


def lista_z(*args):
    return [item for item in git(*args, "-z").split("\0") if item]


def travar(pasta, liberados=()):
    abertos = {os.path.join(pasta, nome) for nome in liberados}
    for caminho in caminhos_reais(pasta):
        if caminho not in abertos:
            os.chmod(caminho, os.stat(caminho).st_mode & ~0o222)


def caminhos_reais(pasta):
    for raiz, _, arquivos in os.walk(pasta):
        for caminho in (raiz, *(os.path.join(raiz, nome) for nome in arquivos)):
            if not os.path.islink(caminho):
                yield caminho


def abrir_pasta_do_agente(estado):
    pasta = Path(estado["pasta_do_agente"])
    pasta.mkdir(parents=True)
    os.rename(os.getcwd(), pasta / "pr")
    git("-C", str(pasta), "init", "-q")
    git("-C", str(pasta), "commit", "-q", "--allow-empty", "-m", "base", env={**os.environ, **IDENTIDADE})
    (pasta / "package.json").write_text("{}\n", encoding="utf-8")
    travar(pasta / "pr", liberados(estado))


def retrato(pasta):
    itens = {".": [os.lstat(pasta).st_mode, ""]}
    for raiz, pastas, arquivos in os.walk(pasta):
        if raiz == str(pasta):
            pastas[:] = [nome for nome in pastas if nome != ".git"]
        for nome in pastas + arquivos:
            caminho = os.path.join(raiz, nome)
            modo = os.lstat(caminho).st_mode
            if stat.S_ISLNK(modo):
                conteudo = os.readlink(caminho)
            else:
                conteudo = sha256(Path(caminho).read_bytes()).hexdigest() if stat.S_ISREG(modo) else ""
            itens[os.path.relpath(caminho, pasta)] = [modo, conteudo]
    return itens


def ler_arquivo_comum(caminho, nome):
    if caminho.is_symlink() or not caminho.is_file():
        raise Recusa(f"o conflito deixou de ser arquivo comum: `{nome}`")
    with open(caminho, "rb", opener=lambda alvo, modo: os.open(alvo, modo | os.O_NOFOLLOW)) as arquivo:
        if os.path.realpath(f"/proc/self/fd/{arquivo.fileno()}") != os.path.abspath(caminho):
            raise Recusa(f"o conflito mudou durante a leitura: `{nome}`")
        return arquivo.read()


def resolucoes(estado):
    pasta = Path(estado["pasta_do_agente"]) / "pr"
    antes, depois, abertos = estado["retrato"], retrato(pasta), liberados(estado)
    mudados = {nome for nome in antes.keys() | depois.keys() if antes.get(nome) != depois.get(nome)}
    if fora := sorted(mudados - set(abertos)):
        raise Recusa(f"o agente mudou arquivo fora do conflito: {citar(fora)}")
    for nome in abertos:
        dados = ler_arquivo_comum(pasta / nome, nome)
        if depois[nome][0] != antes[nome][0]:
            raise Recusa(f"o agente mudou o modo do arquivo em conflito: `{nome}`")
        yield dados


def recolher(estado):
    saida = Path(os.environ["OUTPUT_DIR"]) / "resolvidos"
    lidos = list(resolucoes(estado))
    saida.mkdir(parents=True)
    for numero, dados in enumerate(lidos):
        (saida / str(numero)).write_bytes(dados)
    entregar(None, True)


def motivo_nao_gravavel(caminho, modos):
    if caminho.startswith(VEDADAS) or PROTEGIDOS & set(caminho.split("/")):
        return "lugar vedado ao agente"
    if any(modos.get(lado) not in {"100644", "100755"} for lado in ("2", "3")):
        return "apagado, renomeado, link ou submódulo"
    if b"\0" in Path(caminho).read_bytes():
        return "binário"
    return None


def conferir_gravaveis(conflitos):
    modos = {}
    for item in lista_z("ls-files", "-u"):
        dados, caminho = item.split("\t", 1)
        modo, _, lado = dados.split()
        modos.setdefault(caminho, {})[lado] = modo
    motivos = ((caminho, motivo_nao_gravavel(caminho, modos.get(caminho, {}))) for caminho in conflitos)
    if vedados := [f"`{caminho}` ({motivo})" for caminho, motivo in motivos if motivo]:
        raise Recusa(f"o agente não pode gravar o conflito em {', '.join(vedados)}")


def preparar_merge(head, base, mensagem):
    if git("rev-parse", "HEAD") != head:
        raise RamoAndou("o ramo andou antes do merge")
    if rodar("merge-base", "--is-ancestor", base, head).returncode == 0:
        return None
    resultado = rodar("merge", "--no-ff", "--no-commit", base, env={**os.environ, **IDENTIDADE})
    conflitos = lista_z("diff", "--name-only", "--diff-filter=U")
    if resultado.returncode and not conflitos:
        raise Recusa("git merge falhou sem informar conflito")
    if not conflitos:
        git("commit", "-qm", mensagem, env={**os.environ, **IDENTIDADE})
    return conflitos


def citar(caminhos):
    return ", ".join(f"`{caminho_seguro(caminho)}`" for caminho in caminhos)


def entregar(comentario, empurrar_merge):
    pasta = Path(os.environ["OUTPUT_DIR"])
    pasta.mkdir(parents=True, exist_ok=True)
    if comentario:
        (pasta / "comment.md").write_text(comentario, encoding="utf-8")
    (pasta / "should_push.txt").write_text("true" if empurrar_merge else "false", encoding="utf-8")


def iniciar():
    head, base, ref, ramo = (os.environ[nome] for nome in ("HEAD_SHA", "BASE_SHA", "BASE_REF", "BRANCH"))
    mensagem = f"chore: merge origin/{ref} into {ramo}"
    conflitos = preparar_merge(head, base, mensagem)
    if conflitos is None:
        return entregar(f"`agent:update-branch`: branch is already up to date with `origin/{ref}`.", False)
    if not conflitos:
        aviso = f"`agent:update-branch`: merged `origin/{ref}` (`{base[:7]}`) into `{ramo}` cleanly — no conflicts."
        return entregar(aviso, True)
    if os.environ.get("FABRICA_ATUALIZA") != "tudo":
        raise Recusa(f"o conflito em {citar(conflitos)} só é resolvido no modo tudo")
    if juntar_listas.juntar(conflitos):
        git("commit", "-qm", mensagem, env={**os.environ, **IDENTIDADE})
        aviso = f"`agent:update-branch`: `origin/{ref}` juntada por script, sem LLM: listas em {citar(conflitos)}."
        return entregar(aviso, True)
    conferir_gravaveis(conflitos)
    extras = ajustaveis(head, base, conflitos)
    return dict(head=head, base=base, conflitos=conflitos, ajustaveis=extras, mensagem=mensagem)


def preparar():
    if estado := iniciar():
        estado["pasta_do_agente"] = str(Path(os.environ["RUNNER_TEMP"]) / "pasta_do_agente")
        abrir_pasta_do_agente(estado)
        estado["retrato"] = retrato(Path(estado["pasta_do_agente"]) / "pr")
    return estado


def juntar():
    if not (estado := iniciar()):
        return
    entrega = Path(os.environ["RESOLUCAO"])
    comentario = ler_arquivo_comum(entrega / "comment.md", "comment.md").decode("utf-8", "replace")
    if ler_arquivo_comum(entrega / "should_push.txt", "should_push.txt") != b"true":
        return entregar(comentario, False)
    for numero, nome in enumerate(liberados(estado)):
        dados = ler_arquivo_comum(entrega / "resolvidos" / str(numero), nome)
        if b"\0" in dados:
            raise Recusa(f"a resolução é binária: `{nome}`")
        if nome in estado["ajustaveis"] and dados == Path(nome).read_bytes():
            continue
        modo = "100755" if os.stat(nome).st_mode & stat.S_IXUSR else "100644"
        Path(nome).write_bytes(dados)
        blob = git("hash-object", "-w", "--no-filters", "--", nome)
        git("update-index", "--add", "--cacheinfo", f"{modo},{blob},{nome}")
    git("commit", "-qm", estado["mensagem"], env={**os.environ, **IDENTIDADE})
    conferir_pasta(estado["head"], estado["base"])
    entregar(comentario, True)


def endereco(repo):
    return f"https://github.com/{repo}.git"


def autorizacao(token):
    auth = b64encode(f"x-access-token:{token}".encode()).decode()
    return "-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}"


def juntada(url, head, principal, token):
    if rodar(*autorizacao(token), "fetch", "--no-tags", url, f"refs/heads/{principal}").returncode:
        raise Recusa("git fetch falhou")
    novo = prever(head, git("rev-parse", "FETCH_HEAD"))[0]
    if novo is False:
        print("::warning::Há conflito com a principal; o ramo sobe como está, para o atualizador.")
    return novo or head


def subir(url, commit, ramo, token):
    resultado = rodar(*autorizacao(token), "push", url, f"{commit}:refs/heads/{ramo}")
    print(resultado.stderr, file=sys.stderr)
    return resultado.returncode == 0


def publicar_ramo(destino, head, principal, token):
    url, ramo = destino
    try:
        novo = juntada(url, head, principal, token)
    except (Recusa, subprocess.CalledProcessError) as erro:
        print(f"::warning::Não juntei a principal antes de abrir a PR: {erro}")
        novo = head
    if novo != head and subir(url, novo, ramo, token):
        return
    if not subir(url, head, ramo, token):
        raise Recusa("git push falhou")


def main(acao):
    if acao == "publicar-ramo":
        ramo, head, principal, token = (os.environ[nome] for nome in ("BRANCH", "HEAD_SHA", "BASE_REF", "GH_TOKEN"))
        return publicar_ramo((endereco(os.environ["GH_REPO"]), ramo), head, principal, token)
    try:
        if acao == "preparar":
            print(json.dumps(preparar()))
        elif acao == "recolher":
            recolher(json.load(sys.stdin))
        else:
            juntar()
    except Recusa as erro:
        print(f"::error::{erro}", file=sys.stderr)
        entregar(f"{PARADA}{erro}. O chief deve juntar à mão.", False)
        if acao == "preparar":
            print("null")


def remoto(url, ramo):
    return git("ls-remote", "--refs", url, f"refs/heads/{ramo}").split("\t")[0]


def empurrar(destino, head, novo, token):
    url, ramo = destino
    if remoto(url, ramo) != head:
        raise RamoAndou("Branch advanced during update-branch run.")
    with tempfile.TemporaryDirectory() as pasta:
        hook = Path(pasta) / "pre-push"
        hook.write_text(TRAVA, encoding="utf-8")
        hook.chmod(0o700)
        git(
            "-c",
            f"core.hooksPath={pasta}",
            *autorizacao(token),
            "push",
            "--porcelain",
            url,
            f"{novo}:refs/heads/{ramo}",
            env={**os.environ, "HEAD_ESPERADO": head},
        )


if __name__ == "__main__":
    rt.entrar(os.environ)
    main(sys.argv[1])
