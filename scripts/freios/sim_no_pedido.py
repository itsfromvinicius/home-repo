import posixpath
import re

from scripts.freios.github_api import ErroDoGitHub, ler_pr
from scripts.freios.graves import SEM_VOLTA
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de

DECIDEM_A_MESCLA = {
    "scripts/freios/sim_no_pedido.py": "é a própria regra do sim no pedido",
    "scripts/fabrica/conferencia.py": "é a parte da regra que confere depois da mescla",
    "scripts/fabrica/travas.py": "decide se a PR com CLEAN mescla ou espera o sim",
    "scripts/fabrica/rigor.py": "decide quem conta como revisor independente e o que é trava",
    "scripts/fabrica/passo.py": "dá a ordem de mescla",
    "scripts/fabrica/mescla_vps.py": "dá a ordem de mescla pela VPS",
    "scripts/fabrica/reserva_passo.py": "decide quem pode agir sobre a ponta",
    "scripts/fabrica/relogio/mescla.service": "inicia o passo da VPS",
    "scripts/fabrica/relogio/mescla.sh": "seleciona a main que roda na VPS",
    ".github/workflows/agent-promote-queued.yml": "retoma o passo pela agenda",
    "scripts/fabrica/escolha_do_passo.py": "escolhe se o passo pede a mescla",
    "scripts/fabrica/porteiro.py": "decide quem pode pedir e o que exige revisão independente",
    "scripts/fabrica/laco.py": "diz se os checks estão verdes e se há pergunta ao dono na hora de mesclar",
    "scripts/fabrica/vermelho.py": "recebe a decisão de mesclar e pode trocá-la",
    "scripts/freios/freios.py": "é o check obrigatório dos freios",
    "scripts/fabrica/prova_do_revisor.py": "mede o teste que dispensa a segunda revisão",
    "scripts/freios/achados.py": "decide se o achado segura a PR ou se o parecer é CLEAN",
    "scripts/freios/registro_texto.py": "lê o veredito, o head e o sim no texto do registro",
    "scripts/freios/execucao_da_pr.py": "diz de que PR é a execução que vale como prova",
    "scripts/fabrica/registro_do_revisor.py": "transforma o parecer do revisor em aprovação",
    "scripts/fabrica/ultima_revisao.py": "decide quando o conserto do revisor dispensa segunda revisão",
    "scripts/fabrica/conserto.py": "aprova o commit do conserto sem nova revisão",
    "scripts/fabrica/juncao.py": "aprova o commit novo depois da junção da main",
    "scripts/fabrica/depois_das_revisoes.py": "registra o commit de pessoa sem nova revisão",
    "scripts/fabrica/sem_terceira.py": "decide o que segue depois das duas revisões",
    "scripts/fabrica/atualiza_git.py": "diz se a junção teve ajuste que impede herdar a aprovação",
    "scripts/fabrica/atualiza_prova.py": "diz se o código novo da junção está provado e a aprovação se mantém",
    "scripts/fabrica/atualiza_escrita.py": "diz o que a junção pode escrever no ramo da PR",
    "scripts/freios/graves.py": "veta a mescla e reconhece o sim registrado",
    "scripts/freios/registro_da_pr.py": "é o check que aprova o registro da PR",
    "scripts/freios/registrar_na_pr.py": "grava o CLEAN e o sim do dono",
    "scripts/freios/github_api.py": "decide de quem é o registro e a revisão que valem",
    "scripts/freios/sim_herdado.py": "leva o sim do dono para um commit novo",
    "scripts/freios/juncao_de_imports.py": "diz que conflito resolvido mantém o sim do dono",
    "scripts/freios/listas_juntadas.py": "diz que lista somada por script mantém o sim do dono",
    "scripts/fabrica/prova_pedida.py": "mede o teste que dispensa nova revisão",
    ".github/workflows/agent-conferir.yml": "confere depois da mescla o que entrou sem a prova",
    "scripts/fabrica/entrada.py": "diz se há revisão CLEAN no head",
    "scripts/fabrica/puro.py": "dispensa nova revisão depois de juntar a main",
    "scripts/freios/prova_da_fabrica.py": "aceita a prova do robô no lugar da escrita",
    "scripts/fabrica/assinatura.py": "confere o sim assinado do dono",
    "scripts/fabrica/passkey_do_dono.json": "é a chave que diz que o sim é do dono",
    "scripts/crew_mesclar.py": "mescla pela máquina do chief",
    "scripts/crew_sim.py": "grava o sim do dono pela fala dele",
    ".sandcastle/agent-workflows/review/prompt.md": "diz ao revisor quando aprovar e quando chamar o dono",
    ".sandcastle/agent-workflows/review/review.ts": "conduz o revisor e grava o parecer",
    ".sandcastle/agent-workflows/review/review-schema.ts": "valida o parecer e o pedido ao dono",
    ".github/workflows/agent-review.yml": "roda e publica a revisão que aprova",
    ".github/workflows/agent-implement-pr.yml": "roda o conserto que libera commit sem nova revisão",
    ".github/workflows/agent-update-branch.yml": "roda a junção que aprova o commit novo",
    ".github/workflows/agent-loop.yml": "roda o passo que mescla",
    ".github/workflows/registro-da-pr.yml": "roda o check obrigatório do registro",
    ".github/workflows/freios.yml": "roda o check obrigatório dos freios",
}
PROVAM_AS_TRAVAS = (
    "scripts/freios/test_sim_no_pedido.py",
    "scripts/freios/test_registro_da_pr.py",
    "scripts/freios/test_graves.py",
    "scripts/freios/test_sim_herdado.py",
    "scripts/fabrica/test_juncao.py",
    "scripts/fabrica/test_conserto_decisao.py",
    "scripts/fabrica/test_sim_no_pedido.py",
    "scripts/fabrica/test_rigor.py",
    "scripts/fabrica/test_passo.py",
)
ACESSO_NOVO = re.compile(r"(?i)\bsecrets\b|:\s*[\"']?write\b|\bwrite-all\b")
APAGA_DADO = re.compile(
    r"(?i)\b(?:drop\s+(?:table|database|schema|column)|truncate\s+table|delete\s+from)\b"
    r"|\balter\s+table\b.*\bdrop\b|\brmtree\(|\brm\s+(?:-[a-z]*r[a-z]*|--recursive)\s|\bfind\b.*\s-delete\b"
    r"|\bpush\b.*--(?:delete|mirror)\b"
)
SEM_APAGAR = (".test.ts", ".test.cjs", ".test.js", ".md")
PEDIDOS = ("agent:implement", "fabrica:conserto")
ESCREVEM = ("admin", "write", "maintain")
MARCA_DE_TAREFA = "<!-- tarefa-da-spec:"
RAMO = re.compile(r"agent/issue-([0-9]+)-[0-9]+")


def decide_a_mescla(nome):
    return posixpath.normpath(nome).lower() in DECIDEM_A_MESCLA


def nomes_de(arquivos):
    return [nome for um in arquivos for nome in (um["filename"], um.get("previous_filename")) if nome]


def acrescenta_acesso(arquivo):
    if not any(nome.lower().startswith(".github/") for nome in nomes_de([arquivo])):
        return False
    if len({posixpath.dirname(nome.lower()) for nome in nomes_de([arquivo])}) > 1:
        return True
    if "patch" not in arquivo:
        return arquivo.get("changes") != 0
    return any(linha.startswith("+") and ACESSO_NOVO.search(linha) for linha in arquivo["patch"].splitlines())


SEM_PEDIDO = "a PR não saiu de um pedido seu, ou a Fábrica não conseguiu confirmar o pedido"


def apaga_dado(arquivo):
    nome = posixpath.basename(arquivo["filename"]).lower()
    if nome.startswith("test_") or nome.endswith(SEM_APAGAR):
        return False
    if "patch" not in arquivo:
        return arquivo.get("additions", arquivo.get("changes")) != 0
    return any(linha.startswith("+") and APAGA_DADO.search(linha) for linha in arquivo["patch"].splitlines())


def tira_prova_das_travas(arquivos):
    if not any(map(decide_a_mescla, nomes_de(arquivos))):
        return False
    saem = (um for um in arquivos if um.get("status") in ("removed", "renamed"))
    return any((um.get("previous_filename") or um["filename"]) in PROVAM_AS_TRAVAS for um in saem)


def marca_do_script(arquivos):
    if any(map(acrescenta_acesso, arquivos)):
        return "acrescenta segredo ou permissão de escrita em .github/"
    if apagam := [um["filename"] for um in arquivos if apaga_dado(um)]:
        return f"apaga dado, ou o GitHub não mostrou o diff: {', '.join(apagam[:3])}"
    if tira_prova_das_travas(arquivos):
        return "muda arquivo que decide a mescla e tira um teste que prova que as travas barram"
    return None


def pareceres_do_head(registros, head):
    lidos = ([linha.texto for linha in linhas_que_valem(um)] for um in registros)
    return [
        textos
        for textos in lidos
        if valores_de(textos, "Veredito") and any(igual(dito, head) for dito in valores_de(textos, "Head"))
    ]


def todos_dizem(textos, campo, leve):
    ditos = [valor for um in textos for valor in valores_de(um, campo)]
    return bool(ditos) and all(leve.match(valor) for valor in ditos)


COM_VOLTA = re.compile(r"(?i)two-way$")
PEQUENO = re.compile(r"(?i)pequeno(?![\w-])(?!.*\bgrande\b)")


def porta_herdada(pareceres):
    opcoes = []
    for opcao, campo, forma, leve, grave in (
        ("--porta", "Door", COM_VOLTA, "two-way", "one-way"),
        ("--alcance", "Blast Radius", PEQUENO, "pequeno", "grande"),
    ):
        if any(valores_de(textos, campo) for textos in pareceres):
            opcoes += [opcao, leve if todos_dizem(pareceres, campo, forma) else grave]
    return opcoes


def a_volta_escrita(linhas):
    return next((valor for campo in ("Desfazer", "Como desfazer") for valor in valores_de(linhas, campo)[-1:]), "")


def motivo_do_dono(corpo, arquivos, registros, head):
    if marca := marca_do_script(arquivos):
        return marca
    autor = [linha.texto for linha in linhas_que_valem(corpo)]
    ditos = ([autor], pareceres_do_head(registros, head))
    com_volta = all(todos_dizem(quem, "Door", COM_VOLTA) for quem in ditos)
    if com_volta and a_volta_escrita(autor):
        return None
    if all(todos_dizem(quem, "Blast Radius", PEQUENO) for quem in ditos):
        return None
    if com_volta:
        return SEM_VOLTA
    return "porta sem volta com blast radius grande, pelo autor, pelo revisor ou pela falta de declaração"


def escreve(cliente, pessoa):
    try:
        dado = cliente.pedir("GET", f"collaborators/{pessoa['login']}/permission")
        return dado["user"]["id"] == pessoa["id"] and dado["permission"] in ESCREVEM
    except (ErroDoGitHub, KeyError, TypeError):
        return False


def issues_da_pr(cliente, pr):
    repo = re.escape(cliente.repositorio)
    citada = re.compile(rf"(?i)(?:refs|closes|fixes|resolves)\s+https://github\.com/{repo}/issues/([1-9][0-9]*)")
    ramo = RAMO.fullmatch(pr["head"].get("ref") or "")
    linhas = (linha.texto for linha in linhas_que_valem(pr.get("body") or ""))
    citadas = [m[1] for linha in linhas if (m := citada.fullmatch(linha))]
    return dict.fromkeys(([ramo[1]] if ramo else []) + citadas)


def pedida(cliente, numero):
    issue = cliente.pedir("GET", f"issues/{numero}")
    if "pull_request" in issue:
        return False
    if MARCA_DE_TAREFA in (issue.get("body") or "") and escreve(cliente, issue.get("user")):
        return True
    return any(
        evento["event"] == "labeled" and evento["label"]["name"] in PEDIDOS and escreve(cliente, evento.get("actor"))
        for evento in cliente.todas(f"issues/{numero}/events")
    )


def pedido_autorizado(cliente, pr):
    origem = (pr["head"].get("repo") or {}).get("full_name") or ""
    if origem.lower() != cliente.repositorio.lower() or not escreve(cliente, pr.get("user")):
        return False
    return any(pedida(cliente, numero) for numero in issues_da_pr(cliente, pr))


def julgar(cliente, numero, dados, pr=None):
    try:
        head = dados["head"]
        pr = pr or cliente.pedir("GET", f"pulls/{numero}")
        if pr["head"]["sha"] != head or not pedido_autorizado(cliente, pr):
            return None
        arquivos = cliente.todas(f"pulls/{numero}/files")
    except (KeyError, TypeError):
        return None
    return motivo_do_dono(dados.get("corpo") or "", arquivos, dados["registros"], head) or ""


def julgado(cliente, numero, dados):
    try:
        return julgar(cliente, numero, dados)
    except ErroDoGitHub:
        return None


def ler_julgada(cliente, numero):
    dados = ler_pr(cliente, numero)
    return dict(dados, sim_do_pedido=julgar(cliente, numero, dados))


def cobre(cliente, numero, dados):
    return julgado(cliente, numero, dados) == ""


def motivo_da_chamada(cliente, numero, dados):
    motivo = julgado(cliente, numero, dados)
    return SEM_PEDIDO if motivo is None else motivo or None


def diz(corpo, campo):
    return bool(valores_de([linha.texto for linha in linhas_que_valem(corpo or "")], campo))


def promete_conferir(corpo):
    return diz(corpo, "Primeiro caso real")


def adia_prova(cliente, numero, dados):
    corpo = dados.get("corpo") or ""
    volta = a_volta_escrita([linha.texto for linha in linhas_que_valem(corpo)])
    return bool(volta) and promete_conferir(corpo) and cobre(cliente, numero, dados)
