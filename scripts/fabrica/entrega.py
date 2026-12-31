import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import rigor
from scripts.fabrica.cercar import FORA_DO_ALCANCE
from scripts.freios.registro_da_pr import faltas_do_cartao
from scripts.freios.registro_texto import linhas_que_valem, sem_caixa_nem_acento, valores_de
from scripts.freios.segredo import achar_na_linha

MEDICAO = "## Mutação medida na implementação"
AVISO_DA_MEDICAO = (
    "Medido pelo implementador na própria máquina da Fábrica: orienta a revisão, não aprova nem trava a PR."
)
SECAO_MEDIDA = (
    rf"^{re.escape(MEDICAO)}\n\n\*\*Mutação:\*\* .*\n(?:(?:Commit|O commit) .*\n)+"
    rf"\n{re.escape(AVISO_DA_MEDICAO)}\n\n(~{{4,}})\n(?:(?!\1$).*\n)*\1$"
)
MEDICAO_NO_FIM = re.compile(rf"{SECAO_MEDIDA}\s*\Z", re.M)
PNG = b"\x89PNG\r\n\x1a\n"
DO_REGISTRO = {"Atenção": "MÉDIA", "Categoria": "recurso"}
REGISTRO = re.compile(r"(?i)veredito(?=\W{0,10}:)")
VEDADAS = tuple(pasta.rstrip("/") for pasta in FORA_DO_ALCANCE)


class Recusa(Exception):
    pass


class Segredo(Recusa):
    pass


def git(*args):
    comando = ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    return subprocess.run(
        comando, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    ).stdout


def exigir_sem_segredo(nome, texto):
    for linha in texto.split("\n"):
        tipo = achar_na_linha(linha)
        if tipo:
            raise Segredo(f"{nome}: parece {tipo} (o valor não é mostrado)")


def conferir_commits(base, novo):
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, novo], check=False).returncode:
        raise Recusa("o agente reescreveu o histórico da branch")
    faixa = f"{base}..{novo}"
    exigir_sem_segredo("mensagens de commit", git("log", "--format=%an%n%ae%n%B", faixa))
    mudancas = git("log", "-p", "-m", "--text", "--no-ext-diff", "--no-textconv", "--format=", faixa)
    exigir_sem_segredo("commits do agente", "\n".join(linha for linha in mudancas.split("\n") if linha.startswith("+")))


def tem_conteudo(caminho):
    if caminho.is_symlink() or caminho.is_dir():
        return True
    neutros = (b"{}",) if caminho == Path("package.json") else (b"", b"{}")
    return b"".join(caminho.read_bytes().split()) not in neutros


def exigir_nada_escondido():
    exclusoes = Path(git("rev-parse", "--git-path", "info/exclude").strip())
    if not exclusoes.is_file():
        return
    nomes = git("ls-files", "-z", "--others", "--ignored", f"--exclude-from={exclusoes}").split("\0")
    perdidos = [nome for nome in nomes if nome and tem_conteudo(Path(nome))]
    if perdidos:
        raise Recusa(
            f"arquivos escondidos do git ficariam fora da entrega: {', '.join(map(repr, perdidos))}. "
            "Para entregar, use `git add -f <arquivo>` e faça o commit; "
            "se não são da entrega, apague (o package.json da raiz volta a ser `{}`)"
        )


def diferentes(antes, depois, pastas):
    return bool(git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", antes, depois, "--", *pastas))


def github_diferente(antes, depois):
    return diferentes(antes, depois, (".github",))


def entradas_de(commit, pastas):
    return set(git("-c", "core.quotePath=true", "ls-tree", "-r", commit, "--", *pastas).split("\n"))


def merge_limpo(commit, pais, vedadas):
    try:
        dados = git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *pais)
    except subprocess.CalledProcessError as erro:
        if erro.returncode != 1:
            return False
        dados = erro.stdout
    arvore, *conflitos = dados.split("\0")
    if any(f"{nome}/".startswith(f"{pasta}/") for nome in conflitos for pasta in vedadas):
        return False
    if diferentes(arvore.strip(), commit, vedadas):
        return False
    entradas_com_mesmo_caminho_nos_pais = entradas_de(pais[0], vedadas) | entradas_de(pais[1], vedadas)
    return entradas_de(commit, vedadas) <= entradas_com_mesmo_caminho_nos_pais


def da_main(commit, principal):
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, principal], check=False).returncode == 0


def mexidas(base, novo):
    return [pasta for pasta in VEDADAS if git("rev-list", "--full-history", f"{base}..{novo}", "--", pasta).strip()]


def mexidas_pelo_commit(commit, pais, principal, tocadas):
    if len(pais) == 2 and da_main(pais[1], principal):
        return {pasta for pasta in tocadas if not merge_limpo(commit, pais, (pasta,))}
    return {pasta for pasta in tocadas if not pais or any(diferentes(pai, commit, (pasta,)) for pai in pais)}


def vedadas_tocadas(base, novo):
    tocadas = mexidas(base, novo)
    if not tocadas:
        return []
    try:
        principal = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}").strip()
    except subprocess.CalledProcessError:
        return tocadas
    do_agente = set()
    for linha in git("rev-list", "--parents", novo, f"^{base}", f"^{principal}").splitlines():
        commit, *pais = linha.split()
        do_agente |= mexidas_pelo_commit(commit, pais, principal, tocadas)
    return [pasta for pasta in tocadas if pasta in do_agente]


def mexidos(antes, depois):
    return git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", antes, depois).split("\0")


def mexidos_pelo_agente(commit, pais, principal):
    if len(pais) == 2 and da_main(pais[1], principal):
        try:
            dados = git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *pais)
        except subprocess.CalledProcessError as erro:
            if erro.returncode != 1:
                raise Recusa("não consegui conferir o merge da main no conserto") from erro
            dados = erro.stdout
        arvore, *conflitos = dados.split("\0")
        return [*conflitos, *mexidos(arvore.strip(), commit)]
    if not pais:
        return git("ls-tree", "-r", "--name-only", "-z", commit).split("\0")
    return [nome for pai in pais for nome in mexidos(pai, commit)]


def exigir_conserto_permitido(base, novo):
    principal = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}").strip()
    nomes = set()
    for linha in git("rev-list", "--parents", novo, f"^{base}", f"^{principal}").splitlines():
        commit, *pais = linha.split()
        nomes.update(mexidos_pelo_agente(commit, pais, principal))
    if proibidos := sorted(nome for nome in nomes if nome and rigor.fora_do_conserto(nome)):
        raise Recusa(
            f"o conserto mexeu em arquivo que só o chief altera: {', '.join(map(repr, proibidos))}. Nada foi publicado"
        )


def conferir_dados(valor):
    if isinstance(valor, str):
        conferir_texto(valor)
    elif isinstance(valor, (list, dict)):
        for parte in valor.values() if isinstance(valor, dict) else valor:
            conferir_dados(parte)


def conferir_texto(texto):
    linhas = [linha.texto for linha in linhas_que_valem(texto)]
    if valores_de(linhas, "Veredito") or "factory:reviewed" in texto:
        raise Recusa("o texto contém um campo reservado ao publicador")


def omitir_testes_alterados(original, limpo):
    dados = json.loads(limpo)
    antes = json.loads(original).get("findings", [])
    for posicao, achado in enumerate(dados.get("findings", [])):
        if achado.get("test") != antes[posicao].get("test"):
            achado.pop("test", None)
            print(f"::warning::Teste omitido na entrega do achado {posicao + 1}.")
    return json.dumps(dados, ensure_ascii=False)


def limpar_texto(caminho):
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    exigir_sem_segredo(caminho.name, texto)
    limpo = REGISTRO.sub("Parecer", texto)
    if caminho.suffix == ".json":
        conferir_dados(json.loads(limpo))
    conferir_texto(limpo)
    if caminho.name == "review-findings.json" and texto != limpo:
        limpo = omitir_testes_alterados(texto, limpo)
    caminho.write_text(limpo, encoding="utf-8")


def parcial(pasta, base):
    if git("rev-parse", "HEAD").strip() == base:
        return
    if recusadas := vedadas_tocadas(base, "HEAD"):
        raise Recusa(f"Não guardo alterações de {', '.join(recusadas)} no resgate.")
    guardar(pasta, base)


def guardar(pasta, base, *textos):
    pasta = Path(pasta)
    (pasta / "evidence").mkdir(parents=True)
    conferir_commits(base, "HEAD")
    exigir_nada_escondido()
    if git("rev-parse", "HEAD").strip() != base:
        git("bundle", "create", str(pasta / "commits.bundle"), "HEAD", f"^{base}")
    for texto in map(Path, textos):
        if texto.is_file() and not texto.is_symlink():
            shutil.copyfile(texto, pasta / texto.name)
            limpar_texto(pasta / texto.name)
    for foto in Path("/tmp/evidence").glob("*.png"):
        if foto.is_file() and not foto.is_symlink() and foto.read_bytes().startswith(PNG):
            shutil.copyfile(foto, pasta / "evidence" / foto.name)


def parecer_da_ponta(pasta, ponta):
    try:
        dados = json.loads((pasta / "review-comments.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(dados, dict) and dados.get("commit_id") == ponta


def receber(pasta, base, saida, tipo=None):
    pasta, novo = Path(pasta), base
    if (pasta / "commits.bundle").is_file():
        git("fetch", "-q", "--no-tags", str(pasta / "commits.bundle"), "HEAD")
        novo = git("rev-parse", "FETCH_HEAD").strip()
    if tipo == "revisao" and not parecer_da_ponta(pasta, novo):
        raise Recusa("parecer incompatível com a entrega")
    conferir_commits(base, novo)
    recusadas = ", ".join(vedadas_tocadas(base, novo))
    if not recusadas and "/agent-implement-pr.yml@" in os.environ.get("GITHUB_WORKFLOW_REF", ""):
        exigir_conserto_permitido(base, novo)
    for texto in [*pasta.glob("*.md"), *pasta.glob("*.json")]:
        limpar_texto(texto)
    with open(saida, "a", encoding="utf-8") as arquivo:
        arquivo.write(f"head={novo}\nworkflow_refused={'true' if recusadas else ''}\n")
        if recusadas:
            arquivo.write(f"refused_folders={recusadas}\n")
    if recusadas:
        raise Recusa(f"The agent changed {recusadas}, which the factory does not push.")


def plano(caminho):
    arquivo = Path(caminho)
    if arquivo.is_symlink() or not arquivo.is_file():
        raise Recusa("plano ausente ou indireto")
    bruto = arquivo.read_bytes().decode("utf-8")
    exigir_sem_segredo(arquivo.name, bruto)
    dados = json.loads(bruto)
    decodificado = json.dumps(dados, ensure_ascii=False)
    exigir_sem_segredo(arquivo.name, decodificado)
    if REGISTRO.search(decodificado):
        raise Recusa("marcador reservado no plano; o original foi preservado")
    conferir_dados(dados)
    conferir_texto(bruto)


def texto(*caminhos):
    for caminho in map(Path, caminhos):
        limpar_texto(caminho)


def vinculo(corpo, head):
    campos = [linha.texto for linha in linhas_que_valem(corpo)]
    if not re.fullmatch("[0-9a-f]{40}", head) or re.search(r"(?i)\bparcial\b", MEDICAO_NO_FIM.sub("", corpo)):
        return "Refs"
    pendencias = valores_de(campos, "Falta provar")
    if pendencias or "para decidir" in map(sem_caixa_nem_acento, campos):
        if [sem_caixa_nem_acento(p) for p in pendencias] != ["nada"]:
            return "Refs"
    return "Closes" if valores_de(campos, "Entrega") == [f"integral {head}"] else "Refs"


def completar(caminho, head=None):
    corpo = Path(caminho).read_text(encoding="utf-8")
    if head is not None:
        corpo = re.sub(
            r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b(?=\s*:?[ \t]*(?:#|https://github.com/|[\w.-]+/))",
            "Referência:",
            corpo,
        )
        Path(caminho).write_text(corpo, encoding="utf-8")
    ditas = [linha.texto for linha in linhas_que_valem(corpo)]
    faltam = [f"**{campo}:** {valor}" for campo, valor in DO_REGISTRO.items() if not valores_de(ditas, campo)]
    if re.search(r"\b(atencao|alta)\b", sem_caixa_nem_acento(corpo)):
        faltam = [linha for linha in faltam if not linha.startswith("**Atenção")]
    if faltam:
        Path(caminho).write_text("\n\n".join([corpo.rstrip(), *faltam]) + "\n", encoding="utf-8")
    if not head:
        return None
    return "Refs" if faltas_do_cartao(corpo) else vinculo(corpo, head)


PASSOS = {
    "plano": plano,
    "parcial": parcial,
    "guardar": guardar,
    "receber": receber,
    "texto": texto,
    "completar": completar,
}


def main(argv):
    try:
        resultado = PASSOS[argv[0]](*argv[1:])
        if resultado:
            print(resultado)
    except Recusa as erro:
        print(f"::error::{erro}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
