import hashlib
import os
import re
import unicodedata
from pathlib import Path

from scripts.freios.contexto import Achado

ID = "dados_pessoais"
TITULO = "Nenhum e-mail, IP, caminho de usuário ou nome de pessoa nas linhas novas"
CONSERTO = (
    "Troque o dado por um exemplo: e-mail @example.com (ou o noreply do GitHub), IP de documentação "
    "(192.0.2.x, 198.51.100.x, 203.0.113.x) ou 127.0.0.1, caminho com <usuário>, $USER, ~ ou %USERPROFILE% no lugar do nome. "
    "O valor não é mostrado de propósito: este log pode ser público. Se o dado já foi publicado numa branch, "
    "apagar o commit depois não o recupera. "
    "Os nomes vêm de uma lista fora do repositório: o arquivo apontado por FREIOS_NOMES ou ~/.config/freios/nomes.txt, "
    "um nome por linha (# comenta). "
    "Uma exceção é um glob com motivo em scripts/freios/excecoes.json, só por PR revisada pelo dono. "
    "Só o dado novo reprova: o que já estava na main fica no teto dela."
)
VARIAVEL_DA_LISTA = "FREIOS_NOMES"
LISTA_PADRAO = (".config", "freios", "nomes.txt")
AVISO_SEM_LISTA = (
    "dados_pessoais: cobertura parcial, não foi possível ler a lista de nomes "
    "(aponte FREIOS_NOMES para um arquivo ou crie ~/.config/freios/nomes.txt, "
    "um nome por linha); nesta máquina só e-mail, IP e caminho são conferidos"
)
AVISO_LISTA_INCOMPLETA = (
    "dados_pessoais: cobertura parcial, lista de nomes vazia ou com formato duvidoso; confira as entradas"
)
NOMES_SEM_CONFERIR = "nomes de pessoa"

EMAIL = re.compile(r"(?<![\w.%+-])[A-Za-z0-9][A-Za-z0-9._%+-]*@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![\w-])")
ENDERECOS_SEM_DONO = {"noreply", "no-reply", "git"}
DOMINIOS_DE_EXEMPLO = (
    "example.com",
    "example.net",
    "example.org",
    "exemplo.com",
    "exemplo.com.br",
    "noreply.github.com",
)
FINAIS_RESERVADOS = {"example", "test", "invalid", "localhost"}

IP = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\w|\.\d)")
PRIMEIROS_OCTETOS_DE_EXEMPLO = {0, 127, 255}
FAIXAS_DE_DOCUMENTACAO = {(192, 0, 2), (198, 51, 100), (203, 0, 113)}

CAMINHO_NO_WINDOWS = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]{1,2}(?i:Users)[\\/]{1,2}([^\\/\s\"'`:]+)")
CAMINHO_NO_MAC = re.compile(r"(?<![\w:.~$%}-])/Users/([^\\/\s\"'`:]+)")
INICIO_DE_MARCADOR = ("<", "$", "%", "{", "[", "(", "*", "~", ".", "…")
PASTAS_GENERICAS = {"public", "default", "shared", "all", "user", "username", "usuario", "usuário", "nome", "name"}


def _dominio_de_exemplo(dominio):
    if dominio.rsplit(".", 1)[-1] in FINAIS_RESERVADOS:
        return True
    return any(dominio == base or dominio.endswith("." + base) for base in DOMINIOS_DE_EXEMPLO)


def _emails_pessoais(linha):
    valores = []
    for achado in EMAIL.finditer(linha):
        local = achado.group(0).rsplit("@", 1)[0].lower()
        if local not in ENDERECOS_SEM_DONO and not _dominio_de_exemplo(achado.group(1).lower()):
            valores.append(achado.group(0).lower())
    return valores


def _ips_reais(linha):
    valores = []
    for achado in IP.finditer(linha):
        octetos = tuple(int(parte) for parte in achado.groups())
        if max(octetos) > 255 or octetos[0] in PRIMEIROS_OCTETOS_DE_EXEMPLO or octetos[:3] in FAIXAS_DE_DOCUMENTACAO:
            continue
        valores.append(achado.group(0))
    return valores


def _nome_de_pessoa(nome):
    return not (nome.startswith(INICIO_DE_MARCADOR) or nome.lower() in PASTAS_GENERICAS)


def _caminhos_pessoais(linha):
    achados = list(CAMINHO_NO_WINDOWS.finditer(linha)) + list(CAMINHO_NO_MAC.finditer(linha))
    return [achado.group(1).lower() for achado in achados if _nome_de_pessoa(achado.group(1))]


def _dobrar(texto):
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return sem_acento.casefold()


def _padrao_dos_nomes(nomes):
    partes = [re.escape(_dobrar(nome)) for nome in nomes]
    return re.compile(r"(?<!\w)(?:" + "|".join(partes) + r")(?!\w)") if partes else None


def _caminho_da_lista():
    apontado = os.environ.get(VARIAVEL_DA_LISTA)
    return Path(apontado) if apontado else Path.home().joinpath(*LISTA_PADRAO)


def _lista_incompleta(linhas):
    entradas = [nome for nome in map(str.strip, linhas) if nome and not nome.startswith("#")]
    return not entradas or any(not any(c.isalnum() for c in _dobrar(nome)) for nome in entradas)


def _nomes_da_lista(ctx):
    try:
        texto = _caminho_da_lista().read_text(encoding="utf-8")
    except (OSError, RuntimeError, UnicodeDecodeError):
        ctx.avisos.append(AVISO_SEM_LISTA)
        ctx.sem_conferir[ID] = NOMES_SEM_CONFERIR
        return None
    linhas = texto.removeprefix("\ufeff").splitlines()
    if _lista_incompleta(linhas):
        ctx.avisos.append(AVISO_LISTA_INCOMPLETA)
        ctx.sem_conferir[ID] = NOMES_SEM_CONFERIR

    nomes = [linha.strip() for linha in texto.splitlines() if linha.strip() and not linha.startswith("#")]
    padroes = [_padrao_dos_nomes(nomes)] if nomes else []
    if texto.startswith("\ufeff") and linhas:
        primeiro = linhas[0].strip()
        if primeiro and not primeiro.startswith("#"):
            padroes.append(_padrao_dos_nomes([primeiro]))
    return padroes


def _nomes_na_linha(linha, padroes):
    if not padroes:
        return []
    texto = _dobrar(linha)
    return [f"{i}:{valor}" for i, padrao in enumerate(padroes) for valor in padrao.findall(texto)]


def _tipos_da_linha(linha, nomes):
    tipos = [
        ("e-mail", _emails_pessoais(linha) if "@" in linha else []),
        ("endereço IP", _ips_reais(linha) if "." in linha else []),
        ("caminho com o nome de um usuário", _caminhos_pessoais(linha) if "users" in linha.lower() else []),
        ("nome da lista de nomes proibidos", _nomes_na_linha(linha, nomes)),
    ]
    return [(tipo, valores) for tipo, valores in tipos if valores]


def _grupo(caminho, tipo, valores):
    resumo = hashlib.sha256("\n".join(sorted(set(valores))).encode("utf-8")).hexdigest()[:16]
    return f"{caminho}#{tipo}#{resumo}"


def _achados_do_texto(caminho, texto, nomes):
    achados = []
    for numero, linha in enumerate(texto.split("\n"), start=1):
        for tipo, valores in _tipos_da_linha(linha, nomes):
            detalhe = f"{tipo} (o valor não é mostrado)"
            achados.append(Achado(ID, caminho, detalhe, numero, grupo=_grupo(caminho, tipo, valores)))
    return achados


def verificar(ctx):
    nomes = _nomes_da_lista(ctx)
    achados = []
    for entrada in ctx.alvos:
        if ctx.excecao(ID, entrada.caminho):
            continue
        texto = ctx.texto(entrada)
        if texto is not None:
            achados += _achados_do_texto(entrada.caminho, texto, nomes)
    return achados
