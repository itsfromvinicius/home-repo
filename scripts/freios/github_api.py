import copy
import http.client
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from scripts.freios import caminhos_do_repo, prova_da_fabrica, sim_herdado

QUEM_REGISTRA = ("OWNER", "MEMBER", "COLLABORATOR")
POR_PAGINA = 100
LIMITE_DE_USO = ": limite de uso"
SEM_PERMISSAO = ": sem permissão"
SO_TEXTO = "- Só texto ou teste depois de: "


class ErroDoGitHub(Exception):
    pass


def motivo_da_recusa(erro):
    if erro.code != 403:
        return ""
    try:
        texto = erro.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        texto = ""
    if erro.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in texto:
        return LIMITE_DE_USO
    return SEM_PERMISSAO if "Resource not accessible" in texto else ""


def token_do_gh():
    gh = shutil.which("gh")
    if not gh:
        return ""
    feito = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, check=False)
    return feito.stdout.strip() if feito.returncode == 0 else ""


def token_do_ambiente(env):
    return env.get("GITHUB_TOKEN") or env.get("GH_TOKEN") or token_do_gh()


class Cliente:
    def __init__(self, env):
        self.base = env.get("GITHUB_API_URL") or "https://api.github.com"
        self.repositorio = env["GITHUB_REPOSITORY"]
        self.token = token_do_ambiente(env)

    def em(self, repositorio):
        outro = copy.copy(self)
        outro.repositorio = repositorio
        return outro

    def cabecalhos(self):
        cabecalhos = {"Accept": "application/vnd.github+json", "Content-Type": "application/json"}
        if self.token:
            cabecalhos["Authorization"] = f"Bearer {self.token}"
        return cabecalhos

    def pedir(self, metodo, caminho, corpo=None):
        dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
        url = f"{self.base}/repos/{self.repositorio}/{caminho}"
        pedido = urllib.request.Request(url, data=dados, method=metodo, headers=self.cabecalhos())
        try:
            with urllib.request.urlopen(pedido, timeout=30) as resposta:
                texto = resposta.read().decode("utf-8")
        except urllib.error.HTTPError as erro:
            raise ErroDoGitHub(f"o GitHub respondeu {erro.code} a {caminho}{motivo_da_recusa(erro)}") from erro
        except urllib.error.URLError as erro:
            raise ErroDoGitHub(f"não consegui falar com o GitHub em {caminho}: {erro.reason}") from erro
        return json.loads(texto) if texto else None

    def graphql(self, consulta, variaveis):
        dados = json.dumps({"query": consulta, "variables": variaveis}).encode()
        pedido = urllib.request.Request(f"{self.base}/graphql", data=dados, headers=self.cabecalhos())
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            resultado = json.load(resposta)
        if resultado.get("errors") or not resultado.get("data"):
            raise ErroDoGitHub("não consegui confirmar o histórico pelo GraphQL")
        return resultado["data"]

    def todas(self, caminho):
        itens = []
        pagina = 1
        while True:
            lote = self.pedir("GET", f"{caminho}?per_page={POR_PAGINA}&page={pagina}")
            itens.extend(lote)
            if len(lote) < POR_PAGINA:
                return itens
            pagina += 1


class Registro(str):
    quando = ""


def registro_datado(dados):
    registro = Registro(dados.get("body") or "")
    if "submitted_at" in dados or "commit_id" in dados:
        registro.commit_id = dados.get("commit_id")
    if dados.get("author_association") == "OWNER" and dados.get("submitted_at") and dados.get("state") != "DISMISSED":
        registro.revisao_do_dono = dados.get("commit_id")
    registro.quando = dados.get("submitted_at") or dados.get("created_at") or ""
    return registro


def corpos_em_ordem(registros):
    aceitos = [r for r in registros if r.get("author_association") in QUEM_REGISTRA]
    aceitos.sort(key=lambda r: r.get("submitted_at") or r.get("created_at") or "")
    return [registro_datado(r) for r in aceitos]


def caminhos_dos_arquivos(arquivos):
    caminhos = []
    for arquivo in arquivos:
        caminhos.append(arquivo["filename"])
        if arquivo.get("previous_filename"):
            caminhos.append(arquivo["previous_filename"])
    return caminhos


def ler_prova(cliente, numero, dados):
    try:
        return prova_da_fabrica.ler(cliente, numero, dados)
    except ErroDoGitHub as erro:
        if "respondeu 404 " in str(erro) or str(erro).endswith(SEM_PERMISSAO):
            return None
        raise


def ler_sensiveis(cliente, base):
    if not base:
        return ()
    try:
        dados = cliente.pedir("GET", f"contents/{caminhos_do_repo.LISTA}?ref={urllib.parse.quote(base, safe='')}")
    except ErroDoGitHub as erro:
        if "respondeu 404 " in str(erro):
            return ()
        raise
    return caminhos_do_repo.ler_resposta(dados)


def so_texto_depois(registros, head):
    antes = None
    for _ in registros:
        do_commit = [um for um in registros if getattr(um, "revisao_do_dono", None) == head]
        linhas = [linha for um in do_commit for linha in um.splitlines() if linha.startswith(SO_TEXTO)]
        if not linhas or linhas[-1].removeprefix(SO_TEXTO) == head:
            return antes
        antes = head = linhas[-1].removeprefix(SO_TEXTO)
    return antes


def ler_pr(cliente, numero, *, somente_api=False):
    pr = cliente.pedir("GET", f"pulls/{numero}")
    registros = cliente.todas(f"issues/{numero}/comments") + cliente.todas(f"pulls/{numero}/reviews")
    arquivos = cliente.todas(f"pulls/{numero}/files")
    if len(arquivos) >= 3000 or len(arquivos) != pr.get("changed_files", len(arquivos)):
        raise ErroDoGitHub("lista de arquivos incompleta")
    dados = {
        "etiquetas": {item["name"] for item in pr.get("labels", [])},
        "corpo": pr.get("body") or "",
        "registros": corpos_em_ordem(registros),
        "head": pr["head"]["sha"],
        "arquivos": caminhos_dos_arquivos(arquivos),
        "autor": (pr.get("user") or {}).get("login"),
        "criada": pr.get("created_at"),
        "base": (pr.get("base") or {}).get("ref"),
    }
    dados["sensiveis_do_repo"] = ler_sensiveis(cliente, dados["base"])
    if somente_api:
        if sim_herdado.assinados_antes(dados["registros"], dados["head"]):
            raise ErroDoGitHub("sim anterior: só o Actions pode conferir a junção com git")
    else:
        dados = sim_herdado.herdar(os.environ.get("GITHUB_WORKSPACE") or ".", numero, dados)
    if antes := so_texto_depois(dados["registros"], dados["head"]):
        dados = dict(dados, herdado=antes)
    prova = ler_prova(cliente, numero, dados)
    if not prova and "herdado" in dados:
        prova = ler_prova(cliente, numero, dict(dados, head=dados["herdado"]))
    return dict(dados, prova=prova)
