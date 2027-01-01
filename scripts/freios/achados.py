import datetime
import json
import os
import re
import subprocess
from typing import NamedTuple

from scripts.freios.registro_texto import hexas_de, linhas_que_valem, sem_caixa_nem_acento, valores_de

CORTE = 5
PERIGO_QUE_SEMPRE_CONSERTA = 5
CAMPOS = ("arquivo", "linha", "oque", "repeticao", "perigo", "prova")
FAIXAS = {"repeticao": (0, 5), "perigo": (1, 5)}
CONTAGEM = re.compile(r"^Achados:\s*(\d+)\s*$")
ITEM = re.compile(r"^\s*[-*]\s*Achado\b")
LINHA = re.compile(
    r"^- Achado \d+: (?P<arquivo>\S+):(?P<linha>\d+) \| (?P<oque>[^|]+?) \| Repetição: (?P<repeticao>\d+) "
    r"\| Perigo: (?P<perigo>\d+) \| Nota: (?P<nota>\d+) \| Prova: (?P<prova>\S.*)$"
)
LINHA_ESCONDIDA = re.compile(
    r"^- Achado \d+: segurança \| Repetição: (?P<repeticao>\d+) \| Perigo: (?P<perigo>\d+) \| Nota: (?P<nota>\d+)$"
)
SENSIVEL = re.compile(r"\b(vaza\w*|segredos?|tokens?|senhas?|credenci\w+|chave privada|injec\w+|permiss\w+)\b")
CABECALHO = re.compile(r"^\W*(veredito|head|autor|revisor|risco|achados)\W*:")
GRAVIDADE = r"(?:baix[oa]|medi[oa]|grave|bloqueia|segura)[sm]?\b"
ROTULO_SOLTO = re.compile(
    r"^[\s>#*_\-\d.)]*(?:(?:um|dois|\d+)\s+)?(?:(?:pontos?|achados?)\s+)?" + GRAVIDADE + r"[^:\n]{0,60}:"
    r"|(?<!nao )\b(?:segura|bloqueia) (?:a pr|o merge|o clean)\b"
)
LINHA_DE_PROVA = re.compile(r"^- (?:Comando: .* \| |Só depois do merge: )")


class ErroDeAchado(Exception):
    pass


class Achado(NamedTuple):
    arquivo: str
    linha: int
    oque: str
    repeticao: int
    perigo: int
    prova: str
    seguranca: bool = False
    classe: str = ""

    @property
    def nota(self):
        return self.repeticao * self.perigo

    @property
    def conserta(self):
        return self.nota >= CORTE or self.perigo == PERIGO_QUE_SEMPRE_CONSERTA


def de_seguranca(achado):
    return achado.seguranca or bool(SENSIVEL.search(sem_caixa_nem_acento(f"{achado.oque} {achado.prova}")))


def linha_publica(posicao, a):
    conta = f"Repetição: {a.repeticao} | Perigo: {a.perigo} | Nota: {a.nota}"
    if de_seguranca(a):
        return f"- Achado {posicao}: segurança | {conta}"
    return f"- Achado {posicao}: {a.arquivo}:{a.linha} | {a.oque.strip()} | {conta} | Prova: {a.prova.strip()}"


def veredito(achados):
    return "FINDINGS" if any(achado.conserta for achado in achados) else "CLEAN"


def falta_do_valor(campo, valor):
    if campo in FAIXAS:
        menor, maior = FAIXAS[campo]
        inteiro = type(valor) is int and menor <= valor <= maior
        return None if inteiro else f'"{campo}" é um inteiro de {menor} a {maior}; veio {valor!r}'
    if campo == "linha":
        return None if type(valor) is int and valor > 0 else f'"linha" é um inteiro maior que zero; veio {valor!r}'
    texto = valor if isinstance(valor, str) else ""
    if not texto.strip() or "\n" in texto or "<!--" in texto:
        return f'"{campo}" é um texto de uma linha, não vazio'
    if campo == "arquivo" and len(texto.split()) != 1:
        return '"arquivo" é um caminho sem espaço'
    if campo == "oque" and "|" in texto:
        return '"oque" não pode ter "|"'
    return None


def achado_dos_dados(posicao, dados):
    if not isinstance(dados, dict):
        raise ErroDeAchado(f"achado {posicao}: cada achado é um objeto JSON")
    faltam = [campo for campo in CAMPOS if campo not in dados]
    if faltam:
        raise ErroDeAchado(f"achado {posicao}: faltam os campos {', '.join(faltam)}")
    estranhos = [campo for campo in dados if campo not in Achado._fields]
    if estranhos:
        raise ErroDeAchado(f"achado {posicao}: campo desconhecido {', '.join(estranhos)} (a nota é calculada)")
    erro = next(filter(None, (falta_do_valor(campo, dados[campo]) for campo in CAMPOS)), None)
    if erro:
        raise ErroDeAchado(f"achado {posicao}: {erro}")
    return Achado(**dados)


def ler_dados(texto):
    try:
        dados = json.loads(texto)
    except ValueError as erro:
        raise ErroDeAchado(f"--achados não é JSON: {erro}") from erro
    if not isinstance(dados, list):
        raise ErroDeAchado("--achados é uma lista JSON; [] quando não há achado")
    return [achado_dos_dados(posicao, item) for posicao, item in enumerate(dados, 1)]


def linhas_dos_achados(achados):
    itens = [linha_publica(posicao, a) for posicao, a in enumerate(achados, 1)]
    return [f"Achados: {len(achados)}", *([""] if itens else []), *itens]


def achado_da_linha(texto):
    casada = LINHA.match(texto.rstrip()) or LINHA_ESCONDIDA.match(texto.rstrip())
    if not casada:
        return None, f'linha de achado fora do formato: "{texto.strip()[:80]}"'
    dados = casada.groupdict()
    nota = int(dados.pop("nota"))
    escondida = casada.re is LINHA_ESCONDIDA
    campos = tuple(FAIXAS) if escondida else CAMPOS
    numeros = {campo: int(dados[campo]) for campo in ("linha", "repeticao", "perigo") if campo in dados}
    escondidos = {"arquivo": "", "linha": 0, "oque": "", "prova": "", "seguranca": True} if escondida else {}
    achado = Achado(**{**escondidos, **dados, **numeros})
    erro = next(filter(None, (falta_do_valor(campo, getattr(achado, campo)) for campo in campos)), None)
    if erro:
        return None, erro
    if nota != achado.nota:
        conta = f"{achado.repeticao} × {achado.perigo} = {achado.nota}"
        onde = "achado de segurança" if escondida else f"{achado.arquivo}:{achado.linha}"
        return None, f"conta errada em {onde}: {conta}, e o registro diz {nota}"
    return achado, None


def ler_registro(corpo):
    linhas = [linha.crua for linha in linhas_que_valem(corpo)]
    lidos = [achado_da_linha(linha) for linha in linhas if ITEM.match(linha)]
    ditas = [int(casada.group(1)) for casada in map(CONTAGEM.match, linhas) if casada]
    return ditas, [a for a, _ in lidos if a], [erro for _, erro in lidos if erro]


def rotulo_solto(corpo):
    for linha in linhas_que_valem(corpo):
        limpa = sem_caixa_nem_acento(linha.crua)
        lida = ITEM.match(linha.crua) or LINHA_DE_PROVA.match(linha.crua) or CABECALHO.match(limpa)
        if not lida and ROTULO_SOLTO.search(limpa):
            return linha.crua.strip()[:80]
    return None


def falta_do_formato(corpo):
    ditas, achados, erros = ler_registro(corpo)
    if len(ditas) != 1:
        return 'o registro não tem uma (e só uma) linha "Achados: N": publique-o pelo registrador, com --achados'
    if erros:
        return erros[0]
    if ditas[0] != len(achados):
        return f'o registro diz "Achados: {ditas[0]}" e lista {len(achados)}'
    dito = valores_de([linha.texto for linha in linhas_que_valem(corpo)], "Veredito")
    conta = veredito(achados)
    if dito != [conta]:
        return f"o veredito do registro é {' e '.join(dito) or 'vazio'}, e a conta dos achados dá {conta}"
    solto = rotulo_solto(corpo)
    if solto:
        return f'achado fora da lista, sem nota: "{solto}" (ponha-o em --achados com repetição, perigo e prova)'
    return None


def chave(achado):
    return achado.arquivo, sem_caixa_nem_acento(achado.oque)


def baixou_sem_prova(antigo, novo):
    baixou = novo.repeticao < antigo.repeticao or novo.perigo < antigo.perigo
    return antigo.conserta and baixou and sem_caixa_nem_acento(novo.prova) == sem_caixa_nem_acento(antigo.prova)


def falta_do_rebaixamento(anteriores, corpo):
    antigos = [a for registro in anteriores for a in ler_registro(registro)[1]]
    for novo in ler_registro(corpo)[1]:
        for antigo in antigos:
            if not novo.seguranca and chave(antigo) == chave(novo) and baixou_sem_prova(antigo, novo):
                return (
                    f"a nota de {novo.arquivo}:{novo.linha} caiu de {antigo.nota} para {novo.nota} com a mesma prova: "
                    "rebaixar um achado registrado pede prova nova ou conserto"
                )
    return None


def regra_desde(pasta):
    comando = ["git", "-C", pasta, "log", "--first-parent", "--diff-filter=A", "-1", "--format=%cI", "origin/main"]
    feito = subprocess.run([*comando, "--", ":/scripts/freios/achados.py"], capture_output=True, text=True, check=False)
    return feito.stdout.strip() if feito.returncode == 0 else ""


def instante_de(texto):
    try:
        lido = datetime.datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    return lido if lido.tzinfo else lido.replace(tzinfo=datetime.timezone.utc)


def anterior_a_regra(registro, desde):
    quando, corte = instante_de(getattr(registro, "quando", "")), instante_de(desde)
    if quando and corte:
        return quando < corte
    return not ler_registro(registro)[0]


def falta_nos_registros(registros, head):
    desde = regra_desde(os.environ.get("GITHUB_WORKSPACE") or ".")
    anteriores = []
    for registro in registros:
        textos = [linha.texto for linha in linhas_que_valem(registro)]
        if not valores_de(textos, "Veredito"):
            continue
        if head in hexas_de(valores_de(textos, "Head")) and not anterior_a_regra(registro, desde):
            falta = falta_do_formato(registro) or falta_do_rebaixamento(anteriores, registro)
            if falta:
                return falta
        anteriores.append(registro)
    return None
