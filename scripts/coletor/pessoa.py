import re

from scripts.coletor import filtro, segredo

CAMPO_DE_FICHA = re.compile(
    r"\b(?:cpf|rg|nome|mae|pai|nascimento|nasc|endereco|cep|telefones?|cartoes|renda)\b[^\n]{0,20}[:\]]"
)
CAMPOS_DE_UMA_FICHA = 3
LIGA = r"(?:\s+[^\W\d]+){0,4}\s*[:=]?\s*"
OUTRO_ASSUNTO = r"\be\s+o\s+(?:total|valor|pre[cç]o|custo|saldo)\b"
LIGA_DA_SENHA = rf"(?:\s+(?!{OUTRO_ASSUNTO})[^\W\d]+){{0,4}}\s*[:=]?\s*"
PASSO = r"(?:\[segredo\]|(?!\[segredo\])[^\n.;!?])"
SO_DA_SENHA = rf"(?:(?!{OUTRO_ASSUNTO}){PASSO}){{0,80}}?"
QUEM = r"(?:(?:eu|mim|(?:a\s+)?gente|voc[eê]|vc|ele|ela)\s+)?"
EXPLICACAO = rf"{SO_DA_SENHA}\b(?:q(?:ue)?|onde|quando|com|cuj[oa]s?|(?:p(?:a)?ra|de)\s+{QUEM}[^\W\d]+r)\b"
SENHA_EXPLICADA = rf"(?={EXPLICACAO})(?:(?!\[segredo\](?!{EXPLICACAO})){PASSO}){{0,80}}?"
FRASE_DA_SENHA = rf"(?:{SO_DA_SENHA}|{SENHA_EXPLICADA})"
NOME_DE_RUA = r"(?:[^\W\d][\w.']*\s+){0,6}[^\W\d][\w.']*"
NUMERO_DITO = r"\d(?:[ .-]?\d){2,11}"
REGRAS = (
    (
        re.compile(rf"(?i)\b((?:senhas?|pin)\b{FRASE_DA_SENHA}(?:\b(?:[eé]h?|era)\s|[:=,])\s*){NUMERO_DITO}(?![\w/:])"),
        r"\1[segredo]",
    ),
    (
        re.compile(
            rf"(?i)(?<![\w/:.-]){NUMERO_DITO}(\s+(?:[eé]h?|era)\s+(?:a\s+)?(?:minha\s+|nossa\s+|sua\s+)?senha)\b"
        ),
        r"[segredo]\1",
    ),
    (
        re.compile(
            rf"(?i)\b((?:senhas?|pin|pass(?:word)?|пароль|contraseña|clave){LIGA_DA_SENHA})\d(?:[ .-]?\d){{2,11}}(?![\w/:])"
        ),
        r"\1[segredo]",
    ),
    (
        re.compile(
            rf"(?i)\b((?:cvv|cvc|c[oó]digo\s+(?:de\s+(?:seguran[cç]a|verifica[cç][aã]o)|do\s+cart[aã]o)){LIGA})\d(?:[ .-]?\d){{2,7}}(?!\w)"
        ),
        r"\1[segredo]",
    ),
    (
        re.compile(
            rf"(?i)\b((?:rg|identidade|cnh|passaporte){LIGA})(?=[\w.-]*\d)[a-z]{{0,2}}\d[\d.]{{4,}}(?:-?[\dx])?(?!\w)"
        ),
        r"\1[documento]",
    ),
    (re.compile(r"(?i)(?<![\w.-])\d{1,2}\.\d{3}\.\d{3}-[\dx](?!\w)"), "[documento]"),
    (
        re.compile(
            r"(?i)\b((?:ag[eê]ncia|ag|conta(?:\s+(?:corrente|poupan[cç]a))?|c/c|cc)\.?\s*(?:[:=]|[eé]\s|n[ºo°.]*\s)?\s*)\d[\d.]{2,}(?:-[\dx])?(?![\w%])"
        ),
        r"\1[conta]",
    ),
    (
        re.compile(
            rf"(?i)\b(?:rua|r\.|avenida|av\.?|travessa|alameda|estrada|rodovia|pra[cç]a|улица|ул\.|calle)\s+{NOME_DE_RUA}\s*,?\s*(?:n[ºo°.]*\s*)?\d{{1,5}}\b"
        ),
        "[endereço]",
    ),
    (re.compile(r"(?i)(?<![\w.-])\d{2}\.?\d{3}-\d{3}(?![\w-])"), "[endereço]"),
    (re.compile(r"(?i)\b(cep\W{0,3})\d{8}\b"), r"\1[endereço]"),
    (re.compile(r"(?<![\w/=.-])9\d{4}[ .-]?\d{4}(?![\w-])"), "[telefone]"),
    (re.compile(r"(?<![\w/=.-])\+?(?:\d[ ()./-]{0,2}){9,}\d(?!\w)"), "[número]"),
)


def sem_dado_de_pessoa(texto):
    if len(set(CAMPO_DE_FICHA.findall(filtro.dobrar(texto)))) >= CAMPOS_DE_UMA_FICHA:
        return "[ficha de pessoa]"
    texto = filtro.LINK_DE_CONVERSA.sub(r"\1[telefone]", filtro.EMAIL.sub("[email]", segredo.sem_segredo(texto)))
    for padrao, troca in REGRAS:
        trocas = 1
        while trocas:
            texto, trocas = padrao.subn(troca, texto)
    return texto
