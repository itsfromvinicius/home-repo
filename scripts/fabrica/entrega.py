import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.fabrica import corpo_da_pr, fluxos, liberacao, mudanca_de_fluxo, porteiro
from scripts.fabrica import repo_de_trabalho as rt
from scripts.freios.github_api import QUEM_REGISTRA, ErroDoGitHub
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
MOTIVO_DO_REFS = "**Por que Refs:** "
LINHA_DO_MOTIVO = re.compile(rf"\n*^{re.escape(MOTIVO_DO_REFS)}.*$", re.M)
REGISTRO = re.compile(r"(?i)veredito(?=\W{0,10}:)")
PROVA_DO_REVISOR = "/tmp/prova-do-revisor.json"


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
    try:
        principal = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}").strip()
    except subprocess.CalledProcessError:
        principal = base
    faixa = (f"{base}..{novo}", f"^{principal}")
    exigir_sem_segredo("mensagens de commit", git("log", "--format=%an%n%ae%n%B", *faixa))
    exigir_sem_segredo("commits do agente", "\n".join(linhas_novas(faixa, principal)))


def somadas(*diff):
    saida = git(*diff[:1], "-p", "--text", "--no-ext-diff", "--no-textconv", *diff[1:])
    return [linha for linha in saida.split("\n") if linha.startswith("+")]


def linhas_novas(faixa, principal):
    linhas = []
    for linha in git("rev-list", "--parents", *faixa).splitlines():
        commit, *pais = linha.split()
        if len(pais) == 2 and da_main(pais[1], principal):
            da_juncao = set(somadas("diff", pais[1], commit))
            linhas += [texto for texto in somadas("diff", pais[0], commit) if texto in da_juncao]
        else:
            linhas += somadas("log", "-1", "-m", "--format=", commit)
    return linhas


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


def github_diferente(antes, depois):
    return bool(git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", antes, depois, "--", ".github"))


def da_main(commit, principal):
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, principal], check=False).returncode == 0


def mexidos(antes, depois):
    return git("diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", antes, depois).split("\0")


def fluxos_misturados(commit, pais):
    nos_dois = set(mexidos(pais[0], commit)) & set(mexidos(pais[1], commit))
    return [nome for nome in nos_dois if nome and fluxos.e_fluxo(nome)]


def mexidos_pelo_agente(commit, pais, principal):
    if len(pais) == 2 and da_main(pais[1], principal):
        try:
            dados = git("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *pais)
        except subprocess.CalledProcessError as erro:
            if erro.returncode != 1:
                raise Recusa("não consegui conferir o merge da main no conserto") from erro
            dados = erro.stdout
        arvore, *conflitos = dados.split("\0")
        return [*conflitos, *mexidos(arvore.strip(), commit), *fluxos_misturados(commit, pais)]
    if not pais:
        return git("ls-tree", "-r", "--name-only", "-z", commit).split("\0")
    return [nome for pai in pais for nome in mexidos(pai, commit)]


def mexidos_no_conserto(base, novo):
    try:
        principal = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}").strip()
    except subprocess.CalledProcessError:
        principal = base
    nomes = set()
    for linha in git("rev-list", "--parents", novo, f"^{base}", f"^{principal}").splitlines():
        commit, *pais = linha.split()
        nomes.update(mexidos_pelo_agente(commit, pais, principal))
    return sorted(nome for nome in nomes if nome)


def fluxos_do_commit(commit):
    textos = {}
    for item in git("ls-tree", "-z", commit, "--", fluxos.PASTA).split("\0")[:-1]:
        dados, nome = item.split("\t", 1)
        modo, _, objeto = dados.split()
        if nome.endswith((".yml", ".yaml")):
            textos[nome] = git("cat-file", "blob", objeto) if modo.startswith("100") else None
    return textos


def recusadas_na_entrega(base, novo):
    nomes = mexidos_no_conserto(base, novo)
    barrados = mudanca_de_fluxo.recusados(nomes, lambda: fluxos_do_commit(novo), lambda: fluxos_do_commit(base))
    return [porteiro.caminho_seguro(nome) for nome in barrados]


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
    if recusadas := recusadas_na_entrega(base, "HEAD"):
        raise Recusa(f"Não guardo alterações de {', '.join(recusadas)} no resgate.")
    guardar(pasta, base)


def guardar(pasta, base, *textos):
    pasta = Path(pasta)
    (pasta / "evidence").mkdir(parents=True)
    conferir_commits(base, "HEAD")
    exigir_nada_escondido()
    if git("rev-parse", "HEAD").strip() != base:
        git("bundle", "create", str(pasta / "commits.bundle"), "HEAD", f"^{base}")
    if any(Path(texto).name == "review-findings.json" for texto in textos):
        textos = (*textos, PROVA_DO_REVISOR)
    if "RUNNER_TEMP" in os.environ:
        textos = (*textos, Path(os.environ["RUNNER_TEMP"], "conflito.md"))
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


def ponta_do_pacote(pasta, base):
    pacote = Path(pasta) / "commits.bundle"
    if not pacote.is_file():
        return base
    git("fetch", "-q", "--no-tags", str(pacote), "HEAD")
    return git("rev-parse", "FETCH_HEAD").strip()


def receber(pasta, base, saida, tipo=None):
    pasta = Path(pasta)
    novo = ponta_do_pacote(pasta, base)
    if tipo == "revisao" and not parecer_da_ponta(pasta, novo):
        raise Recusa("parecer incompatível com a entrega")
    conferir_commits(base, novo)
    recusadas = ", ".join(recusadas_na_entrega(base, novo))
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


def e_parcial(valor):
    return bool(re.match(r"parcial\b", sem_caixa_nem_acento(valor)))


def motivo_do_campo_entrega(valores, head):
    if valores == [f"integral {head}"]:
        return None
    if not valores:
        return "a PR não tem o campo `Entrega`"
    if len(valores) > 1:
        return "a PR tem mais de um campo `Entrega`"
    if e_parcial(valores[0]):
        return "o campo `Entrega` diz parcial"
    return f"o campo `Entrega` não é `integral` do commit final nem `{liberacao.FALTA_SO_A_PROVA}`"


def motivo_do_refs(corpo, head):
    if not re.fullmatch("[0-9a-f]{40}", head):
        return "o commit da entrega não foi identificado"
    if liberacao.declara_so_a_prova(corpo):
        return "falta a linha `Primeiro caso real`" if falta_o_caso_real(corpo) else None
    campos = [linha.texto for linha in linhas_que_valem(corpo)]
    if motivo := motivo_do_campo_entrega(valores_de(campos, "Entrega"), head):
        return motivo
    pendencias = valores_de(campos, "Falta provar")
    if pendencias or "para decidir" in map(sem_caixa_nem_acento, campos):
        if [sem_caixa_nem_acento(p) for p in pendencias] != ["nada"]:
            return "o campo `Falta provar` não diz só `nada`"
    return None


def vinculo(corpo, head):
    return "Refs" if motivo_do_refs(corpo, head) else "Closes"


def vincular(corpo, head):
    faltas = faltas_do_cartao(corpo, formato=False)
    motivo = "o cartão tem falta: " + "; ".join(faltas) if faltas else motivo_do_refs(corpo, head)
    corpo = LINHA_DO_MOTIVO.sub("", corpo)
    if not motivo:
        return "Closes", corpo
    return "Refs", f"{corpo.rstrip()}\n\n{MOTIVO_DO_REFS}{sem_palavras_de_fechar(motivo)}.\n"


def arrumar(caminho):
    corpo = corpo_da_pr.arrumar(Path(caminho).read_text(encoding="utf-8"))
    Path(caminho).write_text(corpo, encoding="utf-8")
    return corpo


def falta_o_caso_real(corpo):
    campos = [linha.texto for linha in linhas_que_valem(corpo)]
    return liberacao.declara_so_a_prova(corpo) and not valores_de(campos, "Primeiro caso real")


def conferir(caminho):
    corpo = arrumar(caminho)
    faltas = faltas_do_cartao(corpo)
    if falta_o_caso_real(corpo):
        faltas.append(f"`{liberacao.CAMPO}` pede a linha `Primeiro caso real: <qual será e como conferir>`")
    if faltas:
        raise Recusa("corrija o corpo da PR: " + "; ".join(faltas))


def sem_palavras_de_fechar(texto):
    return re.sub(
        r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b(?=\s*:?[ \t]*(?:#|https://github.com/|[\w.-]+/))",
        "Referência:",
        texto,
    )


def falta_declarada(linha, head):
    dita = next(iter(valores_de([linha.texto], "Entrega")), "")
    if e_parcial(dita):
        return "o que falta construir, escrito na entrega."
    if liberacao.declara_so_a_prova(linha.texto):
        return "o primeiro caso real, escrito na PR."
    return "nada" if dita == f"integral {head}" else None


def paragrafo_da_entrega(linhas, serve=corpo_da_pr.e_entrega):
    onde = [posicao for posicao, linha in enumerate(linhas) if serve(linha)]
    return (onde[0], corpo_da_pr.fim_do_paragrafo(linhas, onde[0])) if len(onde) == 1 else None


def declaracao_da_execucao(cliente, numero, execucao, head):
    marca = f"[logs](https://github.com/{rt.da_fabrica(cliente.repositorio)}/actions/runs/{execucao})"
    for item in reversed(cliente.todas(f"issues/{numero}/comments")):
        texto = item.get("body") or ""
        if item.get("author_association") in QUEM_REGISTRA and marca in texto:
            linhas = corpo_da_pr.inteiras(texto)
            if trecho := paragrafo_da_entrega(linhas, lambda linha: falta_declarada(linha, head)):
                return [sem_palavras_de_fechar(linha.crua.rstrip("\r")) for linha in linhas[slice(*trecho)]]
    return []


def redeclarar(corpo, declaracao, head):
    linhas = corpo_da_pr.inteiras(corpo)
    trecho = paragrafo_da_entrega(linhas)
    if not trecho:
        return corpo
    cruas = [linha.crua for linha in linhas]
    falta = falta_declarada(corpo_da_pr.inteiras(declaracao[0])[0], head)
    cartao = next((i for i, linha in enumerate(linhas) if valores_de([linha.texto], "Falta provar")), None)
    if cartao is not None:
        cruas[cartao] = f"- **Falta provar:** {falta}"
    cruas[slice(*trecho)] = declaracao
    return "\n".join(cruas)


def revincular(cliente, numero, execucao, head):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    if pr["head"]["sha"] != head or not porteiro.da_fabrica(pr, cliente.repositorio):
        return
    issue = porteiro.RAMO.fullmatch(pr["head"]["ref"])[1]
    url = f"https://github.com/{cliente.repositorio}/issues/{issue}"
    atual = pr["body"].replace("\r\n", "\n")
    rodape = re.search(rf"\n---\n\n(?:Closes|Refs) {re.escape(url)}\n", atual)
    declaracao = declaracao_da_execucao(cliente, numero, execucao, head) if rodape else []
    if not declaracao:
        return
    antes = atual[: rodape.start()]
    corpo = redeclarar(antes, declaracao, head)
    if corpo == antes:
        return
    link, corpo = vincular(corpo, head)
    fim = re.sub(r"(?:Closes|Refs) ", f"{link} ", atual[rodape.start() :], count=1)
    cliente.pedir("PATCH", f"pulls/{numero}", {"body": corpo + fim})


def tentar_revincular(cliente, numero, execucao, head):
    try:
        revincular(cliente, numero, execucao, head)
    except (ErroDoGitHub, OSError) as erro:
        print(f"::warning::não recalculei o vínculo da PR com a issue: {erro}")


def completar(caminho, head=None):
    corpo = arrumar(caminho)
    if head is not None:
        corpo = sem_palavras_de_fechar(corpo)
        Path(caminho).write_text(corpo, encoding="utf-8")
    ditas = [linha.texto for linha in linhas_que_valem(corpo)]
    faltam = [f"**{campo}:** {valor}" for campo, valor in DO_REGISTRO.items() if not valores_de(ditas, campo)]
    if re.search(r"\b(atencao|alta)\b", sem_caixa_nem_acento(corpo)):
        faltam = [linha for linha in faltam if not linha.startswith("**Atenção")]
    if faltam:
        corpo = "\n\n".join([corpo.rstrip(), *faltam]) + "\n"
        Path(caminho).write_text(corpo, encoding="utf-8")
    if not head:
        return None
    link, corpo = vincular(corpo, head)
    Path(caminho).write_text(corpo, encoding="utf-8")
    return link


PASSOS = {
    "plano": plano,
    "parcial": parcial,
    "guardar": guardar,
    "receber": receber,
    "texto": texto,
    "completar": completar,
    "conferir": conferir,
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
