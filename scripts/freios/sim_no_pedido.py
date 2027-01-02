import posixpath
import re

from scripts.freios.github_api import ErroDoGitHub
from scripts.freios.registro_texto import igual, linhas_que_valem, valores_de, valores_distintos
from scripts.freios.so_acrescenta import so_acrescentou

DECIDEM_A_MESCLA = {
    "scripts/freios/sim_no_pedido.py": "é a própria regra do sim no pedido",
    "scripts/fabrica/conferencia.py": "é a parte da regra que confere depois da mescla",
    "scripts/fabrica/travas.py": "decide se a PR com CLEAN mescla ou espera o sim",
    "scripts/fabrica/rigor.py": "decide quem conta como revisor independente e o que é trava",
    "scripts/fabrica/passo.py": "dá a ordem de mescla",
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
    "scripts/fabrica/atualiza_git.py": "diz se a junção teve ajuste que impede herdar a aprovação",
    "scripts/freios/graves.py": "veta a mescla e reconhece o sim registrado",
    "scripts/freios/registro_da_pr.py": "é o check que aprova o registro da PR",
    "scripts/freios/registrar_na_pr.py": "grava o CLEAN e o sim do dono",
    "scripts/freios/github_api.py": "decide de quem é o registro e a revisão que valem",
    "scripts/freios/sim_herdado.py": "leva o sim do dono para um commit novo",
    "scripts/freios/juncao_de_imports.py": "diz que conflito resolvido mantém o sim do dono",
    "scripts/freios/listas_juntadas.py": "diz que lista somada por script mantém o sim do dono",
    "scripts/freios/so_acrescenta.py": "diz que mudança de lista dispensa o dono",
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
ACESSO_NOVO = re.compile(r"(?i)\bsecrets\b|:\s*[\"']?write\b|\bwrite-all\b")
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


SEM_VOLTA = "a PR não escreve a volta (Desfazer)"
SEM_PEDIDO = "a PR não saiu de um pedido seu"
SEM_LEITURA = "a Fábrica não conseguiu confirmar o pedido"


def motivo_no_corpo(corpo):
    linhas = [linha.texto for linha in linhas_que_valem(corpo)]
    if valores_distintos(linhas, "Door") != ["two-way"]:
        return "a PR não declara só Door: two-way"
    if not (valores_de(linhas, "Desfazer") or valores_de(linhas, "Como desfazer")):
        return SEM_VOLTA
    return None


PEDE_PESSOA = (("Exige pessoa", "sim"), ("Exige pessoa", "dúvida"), ("Muda o produto", "dúvida"))


def duvida_no_registro(registro, head):
    linhas = [linha.texto for linha in linhas_que_valem(registro)]
    if not any(igual(dito, head) for dito in valores_de(linhas, "Head")):
        return None
    ditas = (
        f"{campo}: {dito}" for campo, dito in PEDE_PESSOA if any(igual(v, dito) for v in valores_de(linhas, campo))
    )
    return next(ditas, None)


def motivo_nos_registros(registros, head):
    ditas = filter(None, (duvida_no_registro(registro, head) for registro in registros))
    return next((f"a revisão diz {dita}" for dita in ditas), None)


def motivo_nos_arquivos(cliente, arquivos):
    outros = [um for um in arquivos if not so_acrescentou(cliente, um)]
    if decisivos := [nome for nome in nomes_de(outros) if decide_a_mescla(nome)]:
        return f"muda quem pode aprovar ou mesclar, ou a própria regra: {', '.join(decisivos[:3])}"
    if any(map(acrescenta_acesso, arquivos)):
        return "acrescenta segredo ou permissão de escrita em .github/"
    return None


def motivo_do_dono(cliente, arquivos, dados):
    return (
        motivo_nos_arquivos(cliente, arquivos)
        or motivo_nos_registros(dados["registros"], dados["head"])
        or motivo_no_corpo(dados.get("corpo") or "")
    )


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


def motivo_da_chamada(cliente, numero, dados):
    head = dados["head"]
    try:
        pr = cliente.pedir("GET", f"pulls/{numero}")
        if pr["head"]["sha"] != head:
            return SEM_LEITURA
        if not pedido_autorizado(cliente, pr):
            return SEM_PEDIDO
        arquivos = cliente.todas(f"pulls/{numero}/files")
    except (ErroDoGitHub, KeyError, TypeError):
        return SEM_LEITURA
    return motivo_do_dono(cliente, arquivos, dados)


def cobre(cliente, numero, dados):
    return not motivo_da_chamada(cliente, numero, dados)


def diz(corpo, campo):
    return bool(valores_de([linha.texto for linha in linhas_que_valem(corpo or "")], campo))


def promete_conferir(corpo):
    return diz(corpo, "Primeiro caso real")


def adia_prova(cliente, numero, dados):
    corpo = dados.get("corpo")
    return promete_conferir(corpo) and cobre(cliente, numero, dados)
