import hashlib
import re
from typing import NamedTuple

from scripts.fabrica.agente import MODOS_DE_LIGACAO
from scripts.freios.registro_texto import (
    linhas_que_valem,
    sem_caixa_nem_acento,
    valores_de,
)

IDA_E_VOLTA, SEM_VOLTA, SEM_LINHA, OUTRA_BASE = "ida e volta", "sem volta", "falta a linha Door", "espera a base"
DE_IDA_E_VOLTA = re.compile(r"(two[- ]way|ida e volta)\b")
DE_SEM_VOLTA = re.compile(r"(one[- ]way|sem volta)\b")
RESSALVA = re.compile(
    r"\b(mas|exceto|menos|salvo|porem|contudo|todavia|embora|apesar|excecao|entanto|entretanto|so que|a nao ser|parcial\w*|talvez|nunca|impossive\w*|irreversive\w*|definitiv\w*|permanente\w*|sem retorno"
    r"|but|except|unless|stays?|however|although|though|partial\w*|never|not|cannot|irreversible|permanent\w*)\b|n't\b"
    r"|dificil|dificeis|complicad\w*|custos\w*|arriscad\w*|hard|difficult|tirando|afora|fora (?:o|a|os|as)\b|depende\w*|so se\b|only if\b|quase|almost|mostly"
    r"|\b(?:sem|without|no way)\b[^.;:]*\b(?:volta\w*|revert\w*|desfaz\w*|deslig\w*|undo\w*)"
    r"|(?<!nao )(?<!nao sao )(?<!nao e )\bapaga\w*|\bnao\b[^.;:]*\b(volt|desfa|desfe|revert|sei\b)"
)
VOLTA = (
    r"(?:(?:um |o |a )?(?:git )?revert|reverter|desligar)(?: (?:o|a|este|esta|the|this) (?:commit|pr|merge|mudanca|change))?"
    r" (?:basta|resolve|desfaz(?: tudo)?|is enough|undoes (?:it|everything))"
)
SEM_EFEITO = r"(?:(?:so|apenas) arquivos novos, )?(?:sem|nenhum|nao ha) (?:dado|efeito)(?: migrado| gravado muda)?(?: (?:nem|ou) efeito)?(?: fora do repo)?"
FORMA_CONHECIDA = re.compile(rf"(?:two[- ]way|ida e volta)(?:\s*[.:]?|\s*[.:]\s*{VOLTA}(?:[.;,] {SEM_EFEITO})?\.?)")
TRACOS = re.compile("[\u2010-\u2015\u2212]")
RESPOSTAS = ("ida_e_volta", "sem_volta", "nao_sei")
PERIGOS = {
    "muda_dado_gravado": "muda dado gravado",
    "efeito_para_fora": "tem efeito para fora",
    "publica_ou_apaga_na_conta": "publica ou apaga na conta do dono",
    "mexe_em_segredo_ou_login": "mexe em segredo ou login",
    "afrouxa_trava_ou_freio": "afrouxa trava ou freio",
}
SIM_OU_NAO = (*PERIGOS, "revert_basta")
PUBLICAM = (
    "scripts/posts_x/api.py",
    "scripts/posts_x/site.py",
    "scripts/posts_x/vps_tela.py",
    "scripts/posts_x/rede_buffer.py",
    "scripts/posts_x/rede_facebook.py",
    "scripts/posts_x/rede_youtube.py",
    "scripts/video/publicar/api.py",
    "scripts/video/publicar/envio.py",
    "scripts/pagina_skills/publicar.py",
    "scripts/pagina_skills/porta_web.py",
    "scripts/pagina_skills/kit.py",
    "scripts/pagina_skills/kit_conta.py",
    ".agents/skills/buy-domain/scripts/go.py",
    ".agents/skills/buy-domain/scripts/cf_domain.py",
    ".agents/skills/buy-domain/scripts/hostinger.py",
    ".agents/skills/buy-domain/scripts/vps_site.py",
    ".agents/skills/aapanel/aa_client.py",
    "scripts/pods/api.py",
)
GUARDAM_SEGREDO = (
    "scripts/agy_preso.py",
    "scripts/coletor/x_conta.py",
    "scripts/coletor/x_entrada.py",
    "scripts/posts_x/conectar.py",
    "scripts/posts_x/entrada_site.py",
    "scripts/video/publicar/acesso.py",
    "scripts/pagina_skills/chave.py",
    "scripts/pagina_skills/ajustes.py",
    "scripts/pods/pods.py",
    "scripts/pods/instalar.sh",
    "scripts/pods/servidor.sh",
    ".agents/skills/buy-domain/scripts/hostinger_token.py",
    ".agents/skills/buy-domain/scripts/ligar_hostinger.py",
    ".agents/skills/aapanel/scripts/register-vps.sh",
)
VETOS = {
    "a Fábrica, os workflows, os freios e as travas": re.compile(
        r"(\.github|\.sandcastle|\.githooks|scripts/(fabrica|freios))/|\.pi/extensions/(lib/chief-trava|crew-trava|crew-aprovacao)\.ts$|scripts/crew_mesclar\.py$"
    ),
    "segredo e login": re.compile(
        "|".join([r"(.*/)?\.env(\..+)?$", *(f"{re.escape(nome)}$" for nome in GUARDAM_SEGREDO)])
    ),
    "código que publica ou apaga na conta do dono": re.compile("|".join(f"{re.escape(nome)}$" for nome in PUBLICAM)),
    "licença": re.compile(r"(.*/)?(licen[cs]e|licenca|copying|notice)([-.].*)?$"),
}
NAO_PUBLICAM_DA_MAIN = ("itsfromvinicius/home-repo", "itsfromvinicius/fabrica-teste")
CABECALHO = re.compile(r":\d{6} \d{6} [0-9a-f]+ [0-9a-f]+ [A-Z]\d*")
MOSTRA = 5
EVIDENCIA = re.compile(
    r"\n\n<!-- fabrica:testes -->\nTestes do CI em `[0-9a-f]{40}`: \d+, (?:passaram|reprovaram)\. "
    r"\[Execução\]\(https://github\.com/[\w.-]+/[\w.-]+/actions/runs/\d+\)\Z"
)


class Pedido(NamedTuple):
    repo: str
    bruto: str
    corpo: str
    revisor: dict
    base: str


def mudancas(bruto):
    campos = bruto.split("\0")
    return [(cabecalho.split(" ")[-1], caminho) for cabecalho, caminho in zip(campos[::2], campos[1::2], strict=False)]


def cortada(bruto):
    campos = bruto.split("\0")
    inteira = all(CABECALHO.fullmatch(cabecalho) for cabecalho in campos[:-1:2]) and all(campos[1:-1:2])
    return len(campos) < 3 or campos[-1] != "" or len(campos) % 2 == 0 or not inteira


def lista_curta(caminhos):
    resto = f" e mais {len(caminhos) - MOSTRA}" if len(caminhos) > MOSTRA else ""
    return ", ".join(caminhos[:MOSTRA]) + resto


def ligacoes(bruto):
    campos = bruto.split("\0")
    return [
        caminho
        for cabecalho, caminho in zip(campos[::2], campos[1::2], strict=False)
        if set(cabecalho.lstrip(":").split(" ")[:2]) & set(MODOS_DE_LIGACAO)
    ]


def vetos(repo, bruto):
    caminhos = [caminho for _, caminho in mudancas(bruto)]
    achados = {nome: [c for c in caminhos if regra.match(sem_caixa_nem_acento(c))] for nome, regra in VETOS.items()}
    achados["link simbólico ou submódulo"] = ligacoes(bruto)
    motivos = [f"mexe em {nome}: {lista_curta(ruins)}" for nome, ruins in achados.items() if ruins]
    if cortada(bruto):
        motivos.append("a lista de mudanças veio vazia ou cortada")
    if repo.lower() not in NAO_PUBLICAM_DA_MAIN:
        motivos.append("este repositório não está entre os que sabidamente não publicam a partir da main")
    return motivos


def visiveis(corpo):
    return [TRACOS.sub("-", linha.texto) for linha in linhas_que_valem(corpo) if not re.match(r" {4}|\t", linha.crua)]


def porta_do_autor(corpo):
    textos = visiveis(corpo)
    ditas = [sem_caixa_nem_acento(dita).replace("\u2019", "'") for dita in valores_de(textos, "Door")]
    if len(ditas) != 1:
        return SEM_LINHA, "o corpo precisa de uma única linha «Door: two-way» ou «Door: one-way»"
    if DE_SEM_VOLTA.search(ditas[0]) and DE_IDA_E_VOLTA.search(ditas[0]):
        return SEM_LINHA, "a linha Door diz two-way e one-way; deixe só uma"
    if DE_SEM_VOLTA.match(ditas[0]):
        return SEM_VOLTA, "o autor diz que é sem volta"
    if not DE_IDA_E_VOLTA.match(ditas[0]):
        return SEM_LINHA, f"a linha Door precisa começar com two-way ou one-way: {ditas[0][:80]}"
    if RESSALVA.search(ditas[0]):
        return SEM_VOLTA, f"o two-way do autor tem ressalva: {ditas[0][:80]}"
    if not FORMA_CONHECIDA.fullmatch(ditas[0]):
        return (
            SEM_LINHA,
            f"depois de two-way só vale o fim da linha ou «: git revert basta»; o resto vai na linha de baixo: {ditas[0][:80]}",
        )
    if any(DE_SEM_VOLTA.search(sem_caixa_nem_acento(texto)) for texto in textos):
        return SEM_LINHA, "o corpo diz two-way na linha Door e one-way em outra linha"
    return IDA_E_VOLTA, None


def resposta_inteira(dita):
    if not isinstance(dita, dict) or set(dita) != {"qual", "motivo", *SIM_OU_NAO}:
        return False
    motivo = dita["motivo"]
    return (
        dita["qual"] in RESPOSTAS
        and isinstance(motivo, str)
        and motivo.strip() != ""
        and all(isinstance(dita[campo], bool) for campo in SIM_OU_NAO)
    )


def falta_do_revisor(dita):
    if not resposta_inteira(dita):
        return "a resposta do revisor sobre a porta veio incompleta ou fora do formato"
    if dita["qual"] != "ida_e_volta":
        return f"o revisor não confirma a volta ({dita['qual']}): {dita['motivo']}"
    ruins = [nome for campo, nome in PERIGOS.items() if dita[campo]]
    if not dita["revert_basta"]:
        ruins.append("o revert não basta")
    return f"o revisor diz ida e volta, mas aponta: {', '.join(ruins)}" if ruins else None


def decidir(pedido):
    if pedido.base != "main":
        return OUTRA_BASE, [f"a base é {pedido.base or 'desconhecida'}, não a main"]
    motivos = vetos(pedido.repo, pedido.bruto)
    contra = falta_do_revisor(pedido.revisor)
    if contra:
        motivos.append(contra)
    dita, falta = porta_do_autor(pedido.corpo)
    if dita == SEM_VOLTA or motivos:
        return SEM_VOLTA, motivos + ([falta] if falta else [])
    return dita, [falta] if falta else []


def sem_a_evidencia(corpo):
    return EVIDENCIA.sub("", (corpo or "").replace("\r\n", "\n"))


def sem_a_porta(corpo):
    return "\n".join(
        linha
        for linha in sem_a_evidencia(corpo).splitlines()
        if not re.search(r"\b(door|porta|two[- ]way|one[- ]way|ida e volta|sem volta)\b", sem_caixa_nem_acento(linha))
    )


def marca_do_corpo(corpo):
    return hashlib.sha256(sem_a_evidencia(corpo).encode()).hexdigest()
