import collections
import contextlib
import datetime
import json
import os
import re
import subprocess
import sys

Fail = None
crew = None

Alvo = collections.namedtuple("Alvo", "slug numero chave")
Quem = collections.namedtuple("Quem", "nome palavras da_fila")

REGRA = (
    "regra 87 do dono (uma revisão independente e uma prova por PR; segunda só após FINDINGS e conserto em DA_FABRICA)"
)
DEPOIS = "Depois do conserto, quem confere é o chief: worktree, os achados do revisor reconferidos, os mutantes dele, a suíte e a prova; ele registra CLEAN e mescla. Só PR que toca DA_FABRICA aceita um segundo revisor independente, depois de FINDINGS e conserto, e nunca um terceiro."
FLAG = "--outra-revisao-do-dono"
CAMPO = "--revisa"
REGISTRO = re.compile(r"^\s*Registro de revisão independente\s*$", re.I | re.M)
REVISOR = re.compile(r"^\s*Revisor:\s*(.+?)\s*$", re.I | re.M)
LINK = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
CURTA = re.compile(r"(?<![\w/#])PR\s*#(\d+)", re.I)
DO_REPO = re.compile(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", re.I)
TIPO_REVISAO = re.compile(r"(?:^|[-_])review(?:$|[-_])")
PARCIAL = re.compile(r"^\W*(?:Resultado|Veredito)\W+parcial\b", re.I | re.M)
REVISE = re.compile(r"\brevise\b[^\n]*#\d", re.I)
SOLTAS = (
    r"re-?review",
    r"re-?revis(?:ão|ao|ar)",
    r"(?:nova|outra|segunda|terceira)\s+(?:rodada\s+de\s+)?revis(?:ão|ao)",
    r"(?:another|new|second)\s+(?:independent\s+)?review",
    r"revis(?:ão|ao|ar|e)\s+(?:de\s+novo|novamente)",
)
AMBIGUAS = (r"revis(?:ão|ao)\s+independente\s+do\s+head", r"\brev[-_ ]?\d*[bc]\b", r"revis(?:ão|ao)\s+[bc]\b")
VERBOS = (
    r"fa[çc]a|fazer|fa[çc]am|rode|rodar|execute|executar|abra|abrir|pe[çc]a|pedir|dispare|disparar|solicite|solicitar|mande|mandar"
    r"|agende|agendar|quero|queremos|preciso|precisamos|chame|convoque|repita|repetir|refa[çc]a|refazer|run|do|request|ask|start"
    r"|launch|schedule|need|want|please|perform"
)
ARTIGOS = r"a|o|as|os|um|uma|the|an|one|mais|full|completa|mesma|another"
NEGACAO = re.compile(r"\b(?:n[ãa]o|nunca|jamais|sem|nem|don'?t|do not|never|not|without|evite|proibid\w+)\b", re.I)
SOLTA = re.compile(r"^\W*(?:%s)" % "|".join(SOLTAS), re.I)
COM_VERBO = re.compile(r"\b(?:%s)\W+(?:(?:%s)\W+){0,2}(?:%s)" % (VERBOS, ARTIGOS, "|".join(SOLTAS + AMBIGUAS)), re.I)


def e_revisao(tipo):
    return bool(TIPO_REVISAO.search((tipo or "").lower()))


def pede_nova_revisao(texto):
    for frase in re.split(r"[.!?;\n]+", texto or ""):
        if NEGACAO.search(frase):
            continue
        if SOLTA.search(frase) or COM_VERBO.search(frase):
            return True
    return False


def repositorio(remote):
    achou = DO_REPO.search(remote or "")
    return achou.group(1) if achou else None


def prs_do_pedido(texto, remote):
    slug_atual = crew.module("crew_nomes_antigos").slug_atual
    achadas = [(slug_atual(slug), int(n)) for slug, n in LINK.findall(texto)]
    slug = repositorio(remote)
    if slug:
        achadas += [(slug.lower(), int(n)) for n in CURTA.findall(texto)]
    return list(dict.fromkeys(achadas))


def do_campo(a):
    alvo_de = crew.module("crew_etapas").alvo_de
    return list(dict.fromkeys(alvo_de(texto) for texto in getattr(a, "revisa", None) or []))


def do_texto(repo, texto):
    remote = crew.load("repos.json").get(repo, {}).get("remote")
    return [Alvo(slug, numero, "%s#%d" % (slug, numero)) for slug, numero in prs_do_pedido(texto, remote)]


def linha_pronta(repo, texto):
    achadas = [alvo.chave for alvo in do_texto(repo, texto)] or ["%s#N" % repo]
    return "%s (tire as que o texto só cita)" % " ".join("%s %s" % (CAMPO, chave) for chave in achadas)


def palavras_do_dono(a):
    palavras = getattr(a, "outra_revisao_do_dono", None)
    if palavras is not None and not palavras.strip():
        raise Fail("revisao", "%s veio vazio: ponha entre aspas as palavras do dono que liberam outra revisão" % FLAG)
    return palavras


def caminho_do_livro():
    return os.path.join(crew.STATE, "_revisoes.json")


@contextlib.contextmanager
def mudar_livro():
    with crew.module("crew_fila").trancar(caminho_do_livro(), "revisao", "o livro de revisões está trancado"):
        livro = ler_livro()
        yield livro
        gravar_livro(livro)


def ler_livro():
    try:
        with open(caminho_do_livro(), encoding="utf-8") as f:
            livro = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Fail(
            "revisao",
            "não consegui ler %s (%s): por precaução o spawn de revisão fica recusado até alguém arrumar o arquivo"
            % (caminho_do_livro(), e),
        ) from e
    if not isinstance(livro, dict):
        raise Fail("revisao", "%s não é um objeto JSON: arrume antes de abrir revisão" % caminho_do_livro())
    return crew.module("crew_nomes_antigos").livro_atual(livro)


def gravar_livro(livro):
    os.makedirs(crew.STATE, exist_ok=True)
    crew.write_text(caminho_do_livro(), json.dumps(livro, ensure_ascii=False, indent=2, sort_keys=True))


def chamar_gh(argumentos):
    try:
        saida = subprocess.run(
            ["gh", "api", *argumentos],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail("revisao", "o gh não respondeu (%s)" % e) from e
    if saida.returncode != 0:
        raise Fail("revisao", (saida.stderr or saida.stdout).strip() or "o gh saiu com código %d" % saida.returncode)
    return saida.stdout


def textos_da_pr(slug, numero):
    textos = []
    for parte in ("pulls/%d/reviews", "issues/%d/comments"):
        bruto = chamar_gh(["--paginate", "repos/%s/%s" % (slug, parte % numero), "--jq", ".[].body | @json"])
        try:
            textos += [json.loads(linha) for linha in bruto.splitlines() if linha.strip()]
        except ValueError as e:
            raise Fail("revisao", "resposta do gh ilegível (%s)" % e) from e
    return [texto for texto in textos if isinstance(texto, str)]


def regras_da_fabrica():
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if raiz not in sys.path:
        sys.path.append(raiz)
    from scripts.fabrica import rigor

    return rigor


def revisoes_no_github(slug, numero):
    try:
        textos = textos_da_pr(slug, numero)
    except Fail as e:
        raise Fail(
            "revisao",
            "não consegui ler as revisões da PR %s#%d no GitHub (%s); sem poder conferir, o pedido é recusado (%s)"
            % (slug, numero, e.error, REGRA),
        ) from e
    independente = regras_da_fabrica().independente
    achados = [REVISOR.search(texto) for texto in textos if REGISTRO.search(texto) and independente(texto)]
    revisores = [achou.group(1) if achou else "?" for achou in achados]
    return list(dict.fromkeys(revisores))


def toca_a_fabrica(alvo):
    if alvo.slug.rpartition("/")[2].lower() != "home-repo":
        return False
    rigor = regras_da_fabrica()
    caminho = "repos/%s/pulls/%d/files" % (alvo.slug, alvo.numero)
    nomes = chamar_gh(["--paginate", caminho, "--jq", ".[] | .filename, .previous_filename // empty"])
    return rigor.da_fabrica(nomes.splitlines())


def head_da_pr(slug, numero):
    try:
        return chamar_gh(["repos/%s/pulls/%d" % (slug, numero), "--jq", ".head.sha"]).strip()
    except Fail as e:
        raise Fail("revisao", "não consegui ler o head da PR %s#%d (%s)" % (slug, numero, e.error)) from e


def recusa(alvo, quem, onde):
    return Fail(
        "revisao",
        'a PR %s já teve revisão independente (%s): %s. É a %s. %s Só o dono libera outra: repita com %s "<palavras do dono>"; o chief nunca usa isso por conta própria.'
        % (alvo.chave, quem, onde, REGRA, DEPOIS, FLAG),
    )


def conferir_no_livro(alvo, entrada, quem, segunda=()):
    if entrada.get("worker") and not (quem.da_fila and entrada["worker"] == quem.nome):
        if alvo.chave in segunda and not (entrada.get("antes") or entrada.get("segunda")):
            return
        raise recusa(
            alvo,
            "worker %s, head %s, em %s" % (entrada["worker"], entrada.get("head") or "?", entrada.get("at") or "?"),
            "consta no livro state/crew/_revisoes.json",
        )


def conferir_uma(alvo, entrada, quem):
    if any(item.get("worker") == quem.nome for item in entrada.get("autorizadas", [])):
        conferir_no_livro(alvo, entrada, quem)
        return False
    if entrada.get("worker") == quem.nome and entrada.get("segunda") == quem.nome and quem.da_fila:
        return True
    reservada = entrada.get("worker") and not (quem.da_fila and entrada["worker"] == quem.nome)
    fabrica = bool(reservada) and toca_a_fabrica(alvo)
    conferir_no_livro(alvo, entrada, quem, {alvo.chave} if fabrica else ())
    revisores = revisoes_no_github(alvo.slug, alvo.numero)
    if not revisores:
        return fabrica
    if not (revisores[1:] or entrada.get("antes") or entrada.get("segunda")) and toca_a_fabrica(alvo):
        return True
    onde = 'o registro "Registro de revisão independente" está na PR no GitHub'
    raise recusa(alvo, "revisor %s" % ", ".join(revisores), onde)


def agora():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def reservar(livro, alvo, quem, head):
    entrada = livro.setdefault(alvo.chave, {})
    if entrada.get("worker") != quem.nome:
        if entrada.get("worker"):
            entrada.setdefault("antes", []).append({k: entrada.get(k) for k in ("worker", "head", "at")})
        entrada.update(worker=quem.nome, head=head, at=agora())
        crew.module("crew_etapas").avancar(entrada, "review", quem.nome)
    if quem.palavras:
        entrada["at"] = agora()
        autorizadas, palavras = entrada.setdefault("autorizadas", []), quem.palavras.strip()
        if not any((item["worker"], item["palavras"]) == (quem.nome, palavras) for item in autorizadas):
            autorizadas.append({"worker": quem.nome, "palavras": palavras, "at": agora()})


def conferir_e_reservar(a, alvos, quem):
    livro = ler_livro()
    segunda = set()
    for alvo in alvos:
        if not quem.palavras and conferir_uma(alvo, livro.get(alvo.chave, {}), quem):
            segunda.add(alvo.chave)
    if getattr(a, "dry_run", False):
        return
    heads = {
        alvo.chave: head_da_pr(alvo.slug, alvo.numero)
        for alvo in alvos
        if livro.get(alvo.chave, {}).get("worker") != quem.nome
    }
    with mudar_livro() as livro:
        novas = {alvo.chave for alvo in alvos if livro.get(alvo.chave, {}).get("worker") != quem.nome}
        for alvo in alvos:
            if not quem.palavras:
                conferir_no_livro(alvo, livro.get(alvo.chave, {}), quem, segunda)
            reservar(livro, alvo, quem, heads.get(alvo.chave))
            if alvo.chave in segunda:
                livro[alvo.chave]["segunda"] = quem.nome
    a.reserva_de_revisao = sorted({*getattr(a, "reserva_de_revisao", []), *novas})


def conferir(a, nome, pedido):
    revisao = e_revisao(a.type or crew.load("model_routing.json").get("default"))
    palavras, alvos = palavras_do_dono(a), do_campo(a)
    quem = Quem(nome, palavras, bool(getattr(a, "da_fila", False)))
    if alvos:
        conferir_e_reservar(a, alvos, quem)
        return
    texto = "\n".join([pedido or "", getattr(a, "done", None) or "", *(a.context or [])])
    if palavras or (revisao and not quem.da_fila):
        raise Fail(
            "revisao",
            "diga num campo qual PR este worker revisa; do texto eu não adivinho. Acrescente: %s. Leitura que não é de PR vai com --type research."
            % linha_pronta(a.repo, texto),
        )
    if not revisao and pede_nova_revisao(pedido):
        livro = ler_livro()
        for alvo in do_texto(a.repo, texto):
            conferir_uma(alvo, livro.get(alvo.chave, {}), quem)


def minhas(nome):
    return {chave: entrada for chave, entrada in ler_livro().items() if entrada.get("worker") == nome}


def turno_provado(nome, prs, relatorio):
    meta = crew.file_state(crew.meta_path(nome))
    if not crew.module("crew_agy").eh_agy(meta.get("model", "")):
        return True
    leitor = crew.module("crew_revisor_auto")
    return leitor.resposta_do_turno(meta, list(prs), prs, os.path.dirname(relatorio)) is not None


def entregou_tudo(nome):
    relatorio = os.path.join(crew.STATE, nome, "report.md")
    texto = crew.file_text(relatorio)
    if not texto.strip() or PARCIAL.search(texto):
        return False
    prs = minhas(nome)
    if not turno_provado(nome, prs, relatorio):
        return False
    if any(
        datetime.datetime.fromisoformat(entrada["at"]).timestamp() > os.path.getmtime(relatorio)
        for entrada in prs.values()
    ):
        return False
    return len(prs) < 2 or all(re.search(r"#%s\b" % chave.rpartition("#")[2], texto) for chave in prs)


def conferir_recado(a, meta):
    nome, palavras, alvos = meta["name"], palavras_do_dono(a), do_campo(a)
    if palavras and not alvos:
        raise Fail(
            "revisao",
            "diga de qual PR o dono liberou outra revisão. Acrescente: %s" % linha_pronta(meta["repo"], a.message),
        )
    entregue = not palavras and e_revisao(meta.get("type")) and entregou_tudo(nome)
    if entregue and (not alvos or minhas(nome).keys() & {alvo.chave for alvo in alvos}):
        raise Fail(
            "revisao",
            '%s já entregou o relatório da revisão; outro recado abriria uma nova rodada. É a %s. %s PR que ele ainda não revisou vai com %s <repo>#N. Só o dono libera outra rodada: %s <repo>#N %s "<palavras do dono>"; o chief nunca usa isso por conta própria.'
            % (nome, REGRA, DEPOIS, CAMPO, CAMPO, FLAG),
        )
    if alvos:
        conferir_e_reservar(a, alvos, Quem(nome, palavras, True))
    elif pede_nova_revisao(a.message) or REVISE.search(a.message):
        return {
            "aviso": "parece pedido de revisão sem o campo: nada foi conferido nem anotado. Se for, repita com %s"
            % linha_pronta(meta["repo"], a.message)
        }
    return {}


def soltar(livro, chave, nome):
    entrada = livro.get(chave, {})
    crew.module("crew_etapas").desfazer(entrada, nome)
    if entrada.get("segunda") == nome:
        del entrada["segunda"]
    if entrada.get("worker") == nome:
        antes = entrada.get("antes") or [{}]
        entrada.update(antes.pop() or {"worker": None, "head": None, "at": None})
        if not entrada.get("antes"):
            entrada.pop("antes", None)
    if not (entrada.get("worker") or entrada.get("autorizadas") or entrada.get("etapa")):
        livro.pop(chave, None)


def liberar(a, nome):
    chaves = getattr(a, "reserva_de_revisao", None)
    if not chaves:
        return
    with mudar_livro() as livro:
        for chave in crew.module("crew_nomes_antigos").chaves_atuais(chaves):
            soltar(livro, chave, nome)
