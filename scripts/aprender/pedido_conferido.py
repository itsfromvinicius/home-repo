import json
import re
from datetime import date

ARQUIVO = "modelos-em-uso.json"
MODELO = re.compile(
    r"\b(?:(?:opus|sonnet|haiku|fable|gemini|deepseek|grok|llama|qwen|kimi|mistral|glm)[ -]?(?:[vrk]?\d+(?:\.\d+)?|helium|argon)|gpt[ -]?\d+(?:\.\d+)?o?|o[134](?![.\w]))"
    r"(?:[ -](?:neon|argon|helium|pro|mini|flash|turbo|nano|codex|lite)\b)*",
    re.I,
)
FONTE = re.compile(
    r"\b(?:tabelas?|pesquisas?|estudos?|[íi]ndices?|benchmarks?|rankings?|contagem p[úu]blica|npm|links?)\b|https?://",
    re.I,
)
MESES = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
DATA = re.compile(
    rf"\b(?:(\d\d?)/(\d\d?)/(\d{{4}})|(\d{{4}})-(\d\d)-(\d\d)|(?:(\d\d?) de )?({'|'.join(MESES)}) de (\d{{4}}))\b", re.I
)
CAMPO = re.compile(r"^([A-ZÀ-Ü][A-ZÀ-Ü ]{2,})(?=[ \t]*(?:[(:]|$))")


def modelos_em_uso(pasta):
    arquivo = pasta / ARQUIVO
    if not arquivo.is_file():
        return None
    return json.loads(arquivo.read_text(encoding="utf-8"))["modelos"]


def _palavras(nome):
    return re.sub(r"(?<=[a-z])(?=\d)|-", " ", nome.lower()).split()


def _na_lista(nome, modelos):
    citado = _palavras(nome)
    return any(_palavras(modelo)[: len(citado)] == citado for modelo in modelos)


def _existe(achada):
    d, m, a, iso_a, iso_m, iso_d, dia, mes, ano = achada.groups()
    if mes:
        d, m, a = dia or 1, MESES.index(mes.lower()) + 1, ano
    try:
        date(int(a or iso_a), int(m or iso_m), int(d or iso_d))
    except ValueError:
        return False
    return True


def _datada(linha):
    return any(map(_existe, DATA.finditer(linha)))


def _sem_data(linhas):
    titulo = ""
    for numero, linha in enumerate(linhas, 1):
        campo = CAMPO.match(linha)
        if campo and not (titulo and FONTE.search(campo[1])):
            titulo = linha if campo[1].startswith("FATOS") else ""
        if titulo and FONTE.search(linha) and not _datada(linha) and not _datada(titulo):
            yield f"linha {numero}: fonte de fora sem data. Ponha nela, ou no título FATOS, a data da fonte (20/12/2025 ou dezembro de 2025): {linha.strip()}"


def problemas_do_pedido(texto, modelos):
    linhas = texto.splitlines()
    achados = []
    for numero, linha in enumerate(linhas, 1):
        for nome in (achado[0] for achado in MODELO.finditer(linha)):
            if modelos is None:
                achados.append(
                    f'linha {numero}: cita o modelo {nome} e falta o {ARQUIVO}. Crie-o na pasta da persona: {{"fonte": "...", "conferido": "AAAA-MM-DD", "modelos": ["..."]}}'
                )
            elif not _na_lista(nome, modelos):
                achados.append(
                    f"linha {numero}: {nome} não está no {ARQUIVO}. Troque por um modelo da lista; só o dono muda a lista"
                )
    return [*achados, *_sem_data(linhas)]
