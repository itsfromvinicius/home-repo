import json
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from typing import NamedTuple

from scripts import pessoal, texto_ao_modelo
from scripts.aprender import caderno
from scripts.video.escrita import conteudo, do_dono, guardadas, memoria, neon, vaga
from scripts.video.escrita.invencoes import invencoes

PADROES = Path(__file__).resolve().parents[3] / "docs" / "video" / "padroes-de-copy.md"
PERGUNTAS = PADROES.parent / "revisor" / "perguntas.md"
IDENTIDADE = PERGUNTAS.with_name("identidade.md")
CHAVE_DA_PERSONA = "persona_da_copy"
CHAVE_DAS_FALAS = "falas_da_copy"
LADOS = ("spec", "copy", "funcao")
VOLTA = "volta"
VOLTA_NO_TIPO = ("post",)
VOLTA_A_PARTIR_DE = 2
PEDIDO = "pedido"
LINHA_DA_REGRA = re.compile(r"^\| `([a-z0-9-]+)` \|", re.M)
CAMPOS = {"regra", "frase", "porque", "melhor"}
CAMPOS_DA_RESPOSTA = {"pergunta", "resposta", "frase", "porque", "melhor"}
RESPOSTAS = ("sim", "nao", "nao-se-aplica")
PRAZO_S = 300
SELO_DO_CADERNO = re.compile(r"\bselo\b\W*[0-9a-f]{8}\b", re.I)
DA_API_PAGA = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
)
DO_LADO = {"spec": (), "copy": (PADROES,), "funcao": (IDENTIDADE,), VOLTA: (IDENTIDADE,), PEDIDO: (), conteudo.LADO: ()}
FORA_DO_TIPO = {"post": frozenset({"p-gancho", "p-so-ele"})}
SEM_TROCA = frozenset({"p-ferramenta"})
FICA = "frase ditada ou aprovada por ele: fica"
SEM_PERSONA = "persona: rodou sem persona"
SEM_FALAS = "falas: rodou sem as falas reais dele"


class ErroDoRevisor(Exception):
    pass


class Achado(NamedTuple):
    regra: str
    frase: str
    porque: str
    melhor: str


class Resposta(NamedTuple):
    pergunta: str
    resposta: str
    frase: str
    porque: str
    melhor: str


class Material(NamedTuple):
    tipo: str
    persona: str = ""
    falas: str = ""
    spec: str = ""


class Revisao(NamedTuple):
    achados: list
    recusados: list
    segundos: float
    respostas: tuple = ()
    sem_prova: tuple = ()
    dele: tuple = ()
    faltou: tuple = ()
    guardada: bool = False


def regras_dos_padroes():
    return LINHA_DA_REGRA.findall(PADROES.read_text(encoding="utf-8"))


def _secao(titulo):
    return re.search(rf"^## {titulo}.*?(?=^## |\Z)", PERGUNTAS.read_text(encoding="utf-8"), re.M | re.S)[0]


def _do_lado(lado, tipo):
    fora = FORA_DO_TIPO.get(tipo, ())
    linhas = _secao(f"Lado {lado}").splitlines(keepends=True)
    return "".join(linha for linha in linhas if not set(LINHA_DA_REGRA.findall(linha)) & set(fora))


def perguntas(lado, tipo=""):
    return LINHA_DA_REGRA.findall(_do_lado(lado, tipo))


def ler_privado(chave, apontado, nome, sem):
    relativo = apontado or pessoal.dado(chave)
    if not relativo:
        return "", f"{sem} (a chave {chave} não está configurada)"
    caminho = Path(relativo).expanduser() if apontado else pessoal.pasta() / Path(relativo).expanduser()
    if apontado and not caminho.is_file():
        raise ErroDoRevisor(f"{nome}: o arquivo {apontado} não existe")
    if not caminho.is_file():
        return "", f"{sem} (o caminho configurado não existe)"
    try:
        return caminho.read_text(encoding="utf-8"), f"{nome}: lida do caminho configurado"
    except (OSError, UnicodeDecodeError) as erro:
        raise ErroDoRevisor(f"{nome}: não deu para ler {caminho.name} ({type(erro).__name__})") from erro


def ler_persona(apontada=None):
    return ler_privado(CHAVE_DA_PERSONA, apontada, "persona", SEM_PERSONA)


def ler_falas(apontadas=None):
    return ler_privado(CHAVE_DAS_FALAS, apontadas, "falas", SEM_FALAS)


def instrucao(lado, material):
    partes = [_secao("Como responder"), _do_lado(lado, material.tipo)]
    partes += [arquivo.read_text(encoding="utf-8") for arquivo in DO_LADO[lado]]
    da_voz = () if lado == VOLTA else (("PERSONA", material.persona), ("FALAS_REAIS", material.falas))
    anexos = (("SPEC", material.spec),) if lado in ("spec", conteudo.LADO) else da_voz
    partes += [f"<{nome}>\n{corpo.strip()}\n</{nome}>\n" for nome, corpo in anexos if corpo.strip()]
    return "\n".join(partes)


def chamar(modelo, sistema, texto):
    if os.environ.get("CI"):
        raise ErroDoRevisor("o revisor de IA não roda no CI")
    if modelo.startswith("gemini"):
        try:
            return neon.perguntar(modelo, f"{sistema}\n{texto}", vaga.REVISOR)
        except neon.ErroDoNeon as erro:
            raise ErroDoRevisor(str(erro)) from erro
    return _claude(modelo, sistema, texto)


def _claude(modelo, sistema, texto):
    ambiente = {k: v for k, v in os.environ.items() if k not in DA_API_PAGA}
    comando = [
        "claude",
        "-p",
        "--model",
        modelo,
        "--safe-mode",
        "--tools",
        "",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--system-prompt-file",
    ]
    with tempfile.TemporaryDirectory() as vazia, tempfile.TemporaryDirectory() as privada:
        instrucoes = Path(privada, "sistema.md")
        try:
            instrucoes.write_text(sistema, encoding="utf-8")
            feito = subprocess.run(
                [*comando, str(instrucoes)],
                input=texto_ao_modelo.limpar(texto),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=PRAZO_S,
                cwd=vazia,
                env=ambiente,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as erro:
            raise ErroDoRevisor(f"{modelo}: o claude não rodou ({type(erro).__name__})") from erro
    try:
        resposta = json.loads(feito.stdout)
        falhou, resultado = resposta["is_error"], str(resposta["result"])
    except (ValueError, KeyError, TypeError) as erro:
        raise ErroDoRevisor(f"{modelo}: o claude não devolveu JSON (saída {feito.returncode})") from erro
    if falhou or feito.returncode:
        raise ErroDoRevisor(f"{modelo}: {resultado}")
    return texto_ao_modelo.voltar(resultado)


def _junto(texto):
    return " ".join(str(texto or "").split())


def _do_texto(frase, limpo):
    achada = re.search(re.escape(frase), limpo, re.IGNORECASE) if frase else None
    return achada.group() if achada else ""


def _itens(dados, chave, campos):
    itens = dados.get(chave) if isinstance(dados, dict) else None
    if not isinstance(itens, list) or not all(isinstance(i, dict) and set(i) == campos for i in itens):
        raise ErroDoRevisor(f"a resposta precisa de “{chave}”, cada item com exatamente: {', '.join(sorted(campos))}")
    return itens


def _segura(melhor, limpo, regra):
    if regra in SEM_TROCA:
        return ""
    inventou = invencoes(melhor, limpo)
    return f"sem troca segura: a do revisor inventou {', '.join(inventou)}" if inventou else melhor


def _arquivo_da_pessoa(achado):
    return (
        achado.regra == "escrita-detalhe"
        and re.search(r"\.md\b", achado.frase)
        and not any(padrao.search(achado.frase) for padrao, _nome in do_dono.DETALHES)
    )


def _respostas(itens, limpo, conhecidas):
    boas, recusados = {}, []
    for item in itens:
        r = Resposta(*(_junto(item[campo]) for campo in Resposta._fields))
        if r.pergunta not in conhecidas or r.resposta not in RESPOSTAS:
            recusados.append("respondeu uma pergunta que não existe, ou não disse sim nem não")
        elif r.resposta != "nao-se-aplica" and not _do_texto(r.frase, limpo):
            recusados.append(f"{r.pergunta}: “{r.resposta}” sem uma frase do texto que prove")
        else:
            boas[r.pergunta] = r._replace(frase=_do_texto(r.frase, limpo), melhor=_segura(r.melhor, limpo, r.pergunta))
    faltou = sorted(conhecidas - set(boas) - {r.split(":")[0] for r in recusados})
    return tuple(boas.values()), recusados + [f"{p}: ficou sem resposta" for p in faltou], tuple(faltou)


def _achados(itens, limpo, conhecidas):
    achados, recusados = [], []
    for item in itens:
        achado = Achado(*(_junto(item[campo]) for campo in Achado._fields))
        if not _do_texto(achado.frase, limpo):
            recusados.append("citou uma frase que não está no texto")
        elif achado.regra not in conhecidas:
            recusados.append("citou uma regra que não existe")
        elif _arquivo_da_pessoa(achado):
            recusados.append(f"escrita-detalhe em arquivo .md, que a pessoa também tem: {achado.frase}")
        else:
            achados.append(
                achado._replace(
                    frase=_do_texto(achado.frase, limpo), melhor=_segura(achado.melhor, limpo, achado.regra)
                )
            )
    return achados, recusados


def ler_resposta(resposta, texto, lado="copy", tipo=""):
    try:
        dados = json.loads(re.sub(r"^\s*```(?:json)?|```\s*$", "", resposta))
    except ValueError as erro:
        raise ErroDoRevisor("a resposta não é JSON") from erro
    limpo, suas = _junto(texto), set(perguntas(lado, tipo))
    regras = suas | set(regras_dos_padroes()) if lado == "copy" else suas
    achados, recusados = _achados(_itens(dados, "achados", CAMPOS), limpo, regras)
    respostas, sem_prova, faltou = _respostas(_itens(dados, "respostas", CAMPOS_DA_RESPOSTA), limpo, suas)
    return Revisao(achados, recusados, 0.0, respostas, tuple(sem_prova), faltou=faltou)


def versao_das_perguntas(lado, material):
    partes = [
        _secao("Como responder"),
        _do_lado(lado, material.tipo),
        *(arquivo.read_text(encoding="utf-8") for arquivo in DO_LADO[lado]),
    ]
    return guardadas.selo(*partes, SELO_DO_CADERNO.sub("", material.spec) if lado in ("spec", conteudo.LADO) else "")


def terminou(lado, revisao):
    return bool(revisao.respostas) and (lado != VOLTA or len(revisao.respostas) == len(perguntas(VOLTA)))


def _pedir(lado, texto, modelo, material):
    return chamar(modelo, instrucao(lado, material), f"Tipo: {material.tipo}\n<TEXTO>\n{texto}\n</TEXTO>\n")


def revisar_de_novo(lado, texto, modelo, material):
    inicio = time.monotonic()
    return ler_resposta(_pedir(lado, texto, modelo, material), texto, lado, material.tipo)._replace(
        segundos=time.monotonic() - inicio
    )


def revisar(lado, texto, modelo, material):
    inicio = time.monotonic()

    def ler(resposta):
        return ler_resposta(resposta, texto, lado, material.tipo)

    def vale(resposta):
        try:
            revisao = ler(resposta)
        except ErroDoRevisor:
            return False
        return terminou(lado, revisao) and not revisao.faltou

    chave = guardadas.selo(texto, material.tipo, lado, modelo, versao_das_perguntas(lado, material))
    resposta, guardada = guardadas.responder(chave, partial(_pedir, lado, texto, modelo, material), vale)
    return ler(resposta)._replace(segundos=time.monotonic() - inicio, guardada=guardada)


def separar_as_dele(revisao, frases, lembrada):
    def dele(item):
        return memoria.e_dele(lembrada, item.frase, frases)

    respostas = tuple(r._replace(melhor=FICA) if r.resposta == "nao" and dele(r) else r for r in revisao.respostas)
    return revisao._replace(
        respostas=respostas,
        achados=[a for a in revisao.achados if not dele(a)],
        dele=tuple(a for a in revisao.achados if dele(a)),
    )


def _onde(frase, frases):
    return next((f.onde for f in frases if frase in _junto(f.texto) or _junto(f.texto) in frase), "?")


def _bloco(onde, titulo, item):
    return [
        f"  {onde}: [{titulo}] {item.frase}",
        f"    por quê: {item.porque}",
        f"    melhor: {item.melhor or 'falta um dado, ou o dono precisa escolher'}",
    ]


def linhas(lado, revisao, modelo, frases=()):
    contagem = ", ".join(f"{sum(r.resposta == qual for r in revisao.respostas)} {qual}" for qual in RESPOSTAS)
    custo = "resposta guardada, sem pedido novo" if revisao.guardada else f"{revisao.segundos:.0f} s"
    saida = [
        f"lado {lado} ({modelo}, {custo}): perguntas: {contagem}; {len(revisao.achados)} achados; só avisa, não barra"
    ]
    for r in revisao.respostas:
        if r.resposta == "nao":
            saida += _bloco(_onde(r.frase, frases), f"{r.pergunta}: não", r)
    for a in revisao.achados:
        saida += _bloco(_onde(a.frase, frases), a.regra, a)
    saida += [f"  {_onde(a.frase, frases)}: [{a.regra}] {FICA}: {a.frase}" for a in revisao.dele]
    return saida + [f"  recusado: {motivo}" for motivo in (*revisao.recusados, *revisao.sem_prova)]


def volta_para_quem_escreveu(respostas):
    return [r.pergunta for r in respostas if r.resposta == "nao" and r.melhor != FICA]


def passou(revisao):
    return not revisao.achados and not revisao.sem_prova and not volta_para_quem_escreveu(revisao.respostas)


def _material(args):
    (da_persona, linha_da_persona), (das_falas, linha_das_falas) = ler_persona(args.persona), ler_falas(args.falas)
    if not da_persona.strip() or not das_falas.strip():
        raise ErroDoRevisor(
            f"sem a persona e as falas reais dele não há resultado de voz, e o revisor não rodou. {linha_da_persona}; {linha_das_falas}."
            f" Preencha {CHAVE_DA_PERSONA} e {CHAVE_DAS_FALAS} no config.json da pasta pessoal, ou passe --persona e --falas"
        )
    sys.stdout.write(
        f"{linha_da_persona}\n{linha_das_falas}\n" + ("" if args.spec else "lado spec: não rodou, falta --spec\n")
    )
    return Material(args.tipo, da_persona, das_falas, ler_privado("", args.spec, "spec", "")[0] if args.spec else "")


def _do_teto(caso):
    lados = ", ".join(caso.reprovados()) or "nenhum"
    return f"AVISO: o post já teve a revisão e {guardadas.VOLTAS} volta; este texto não foi revisado e vai ao dono com este aviso. Lados que ainda reprovam: {lados}\n"


def rodar(frases, args, lembrada, pedidos=()):
    contado = nullcontext()
    if args.tipo in VOLTA_NO_TIPO and args.post:
        contado = guardadas.caso(
            args.post, "\n".join(f.texto for f in frases), partial(caderno.devolvido_em, args.post)
        )
    antes = vaga.PRIORIDADE.set(vaga.prioridade_do(caderno.PASTA, args.post) if args.post else vaga.NORMAL)
    try:
        with contado as caso:
            return _rodar(frases, args, (lembrada, pedidos), caso)
    finally:
        vaga.PRIORIDADE.reset(antes)


def _rodar(frases, args, dele, caso):
    lembrada, pedidos = dele
    if caso and caso.no_teto:
        sys.stdout.write(_do_teto(caso))
        return True, None
    material = _material(args)

    def do_revisor(lado, suas):
        pedir = partial(revisar, lado, "\n".join(f.texto for f in suas), args.modelo, material)
        return _um_lado(lado, args.modelo, pedir, lambda r: (separar_as_dele(r, suas, lembrada), suas))

    lados = (
        [
            (lado, frases)
            for lado in (*(LADOS if args.spec else LADOS[1:]), *((VOLTA,) if args.tipo in VOLTA_NO_TIPO else ()))
        ]
        if frases
        else []
    )
    pulados = [lado for lado, _suas in lados if caso and caso.pula(lado)]
    sys.stdout.write("".join(f"lado {lado}: não refeito, passou na versão anterior\n" for lado in pulados))
    feitos = {
        lado: do_revisor(lado, suas)
        for lado, suas in [*lados, *([(PEDIDO, pedidos)] if pedidos else [])]
        if lado not in pulados
    }
    if caso:
        prontos = {lado: r for lado, r in feitos.items() if r is not None}
        caso.anotar({lado: passou(r) for lado, r in prontos.items()}, sum(not r.guardada for r in prontos.values()))
        if caso.na_volta and caso.reprovados():
            sys.stdout.write(
                f"AVISO: depois da volta ainda reprovam: {', '.join(caso.reprovados())}. Não há outra revisão; o texto vai ao dono com este aviso\n"
            )
    inteira = all([*(r is not None for r in feitos.values()), _conteudo(args, material)])
    julgado = feitos.get(VOLTA)
    return inteira, volta_para_quem_escreveu(julgado.respostas) if julgado else None


def _um_lado(lado, modelo, pedir, separar):
    sys.stdout.flush()
    try:
        revisao = pedir()
        limpa, frases = separar(revisao)
        sys.stdout.write("\n".join(linhas(lado, limpa, modelo, frases)) + "\n")
        if not terminou(lado, revisao):
            raise ErroDoRevisor(
                f"{modelo}: {'faltou resposta válida' if revisao.respostas else 'nenhuma pergunta teve resposta válida'}"
            )
    except ErroDoRevisor as erro:
        sys.stderr.write(f"escrita: lado {lado}: {erro}\n")
        return None
    return limpa


def _conteudo(args, material):
    if not conteudo.vale(args.arquivo, args.tipo):
        return True
    texto = Path(args.arquivo).read_text(encoding="utf-8")
    novas = conteudo.mudaram(texto, ler_privado("", args.antes, "antes", "")[0] if args.antes else "")
    if not novas:
        sys.stdout.write("lado conteudo: não rodou, nenhuma cena mudou\n")
        return True
    return None is not _um_lado(
        conteudo.LADO,
        args.modelo,
        partial(revisar, conteudo.LADO, conteudo.sem_traducao(texto), args.modelo, material),
        lambda r: (conteudo.so_das_que_mudaram(r, texto, novas), conteudo.frases(texto)),
    )
