import json
import sys
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import porteiro
from scripts.freios import saida_utf8
from scripts.freios.registro_da_pr import LINHA_DE_FECHAMENTO, falta_da_issue, instante
from scripts.freios.registro_texto import linhas_que_valem

SEM_VINCULO = "sem vínculo"
VINCULO_REMOVIDO = "vínculo removido"
PARCIAL = "entrega parcial"
POSSIVEL = "possível conclusão pendente"
ENCERRADA = "já encerrada"
DIVERGENCIA = "divergência de versão"
PENDENCIA = "pendência aberta"
PASSOS = {
    SEM_VINCULO: "procurar a PR da issue e declarar o vínculo nela",
    VINCULO_REMOVIDO: "conferir por que o vínculo saiu do corpo da PR",
    PARCIAL: "concluir as partes abertas",
    POSSIVEL: "conferir se está pronto",
    ENCERRADA: "nada a fazer",
    DIVERGENCIA: "conferir o que foi integrado contra o que foi declarado",
    PENDENCIA: "tratar o que está nos motivos antes de dar por pronta",
}
REABRIR = "conferir se a issue precisa ser reaberta"
SEM_HISTORICO = "sem os corpos anteriores, não dá para saber se um vínculo foi removido"
USO = "uso: python -m scripts.fabrica.reconciliacao <dados.json>"


class ArquivoJson:
    def __init__(self, caminho):
        self.caminho = Path(caminho)

    def ler(self):
        return json.loads(self.caminho.read_text(encoding="utf-8"))


class Base(NamedTuple):
    prs: dict
    merges: dict
    vinculos: dict
    removidos: dict
    revertidas: dict


def vinculos_do_corpo(corpo, repositorio):
    numeros = set()
    for linha in linhas_que_valem(corpo):
        achado = linha.puro and LINHA_DE_FECHAMENTO.match(linha.texto)
        if achado and falta_da_issue([linha], repositorio) is None:
            numeros.add(int(achado.group(1).rsplit("/", 1)[1]))
    return numeros


def reversoes(prs, merges):
    revertidas = {}
    for numero in sorted(merges, key=lambda n: (instante(merges[n]["em"]), n), reverse=True):
        alvo = prs.get(numero, {}).get("reverte")
        if alvo and numero not in revertidas:
            revertidas[alvo] = numero
    return revertidas


def montar_base(dados):
    repositorio = dados["repositorio"]
    prs = {pr["numero"]: pr for pr in dados["prs"]}
    merges = {merge["pr"]: merge for merge in dados["merges"]}
    vinculos = {numero: vinculos_do_corpo(pr["corpo"], repositorio) for numero, pr in prs.items()}
    removidos = {}
    for numero, pr in prs.items():
        antigos = [vinculos_do_corpo(corpo, repositorio) for corpo in pr.get("corpos_anteriores", [])]
        removidos[numero] = set().union(*antigos) - vinculos[numero]
    return Base(prs, merges, vinculos, removidos, reversoes(prs, merges))


def declaracoes(entregas, base):
    ditas = [(numero, base.prs[numero].get("entrega") or {}) for numero in entregas]
    divergentes = [
        f"PR #{numero}: entrega declarada no SHA {dita['sha']}, head integrado {base.merges[numero]['head']}"
        for numero, dita in ditas
        if dita.get("sha") and dita["sha"].lower() != base.merges[numero]["head"].lower()
    ]
    completudes = [(numero, dita["completa"]) for numero, dita in ditas if "completa" in dita]
    return divergentes, completudes[-1] if completudes else None


def partes_abertas(issue, ligadas, base):
    partes = [f"parte ainda aberta: #{numero}" for numero in sorted(issue.get("partes_abertas", []))]
    abertas = [n for n in ligadas if n not in base.merges and base.prs[n]["estado"] == "open"]
    return partes + [f"PR #{numero} ainda aberta" for numero in abertas]


def depois_do_merge(issue, entregas, base):
    ultimo = max((instante(base.merges[n]["em"]) for n in entregas), default=None)
    impedem, destaques = [], []
    reaberta = issue.get("reaberta_em")
    if reaberta:
        bloqueia = not ultimo or instante(reaberta) > ultimo
        (impedem if bloqueia else destaques).append(f"reaberta em {reaberta}")
    novas = [nota["em"] for nota in issue.get("notas", []) if ultimo and instante(nota["em"]) > ultimo]
    if novas:
        impedem.append(f"nota nova depois do último merge ({max(novas, key=instante)})")
    return impedem, destaques


def fora_da_entrega(ligadas, base):
    revertidas = [f"PR #{n} revertida pela #{base.revertidas[n]}" for n in ligadas if n in base.revertidas]
    sem_merge = [
        f"PR #{n} fechada sem merge: não conta como entrega"
        for n in ligadas
        if n not in base.merges and base.prs[n]["estado"] == "closed"
    ]
    return revertidas, sem_merge


def motivos_da_entrega(entregas, completude, base):
    if not entregas:
        return []
    integradas = ", ".join(f"#{numero}" for numero in entregas)
    if completude is None:
        return [f"integrada: {integradas}; sem declaração de completude"]
    numero, completa = completude
    como = "completa" if completa else "parcial"
    return [f"integrada: {integradas}; PR #{numero}: entrega declarada {como}"]


class Fatos(NamedTuple):
    ligadas: list
    removidas: list
    entregas: list
    divergentes: list
    parcial: bool
    impedem: list


def estado_da_aberta(fatos):
    if fatos.removidas:
        return VINCULO_REMOVIDO
    if fatos.divergentes:
        return DIVERGENCIA
    if fatos.parcial and fatos.entregas:
        return PARCIAL
    if not fatos.ligadas:
        return SEM_VINCULO
    if fatos.impedem or not fatos.entregas:
        return PENDENCIA
    return POSSIVEL


def classificar(issue, base):
    numero = issue["numero"]
    ligadas = sorted(n for n, vinculos in base.vinculos.items() if numero in vinculos)
    removidas = sorted(n for n, vinculos in base.removidos.items() if numero in vinculos)
    entregas = sorted(
        (n for n in ligadas if n in base.merges and n not in base.revertidas and not base.prs[n].get("reverte")),
        key=lambda n: (instante(base.merges[n]["em"]), n),
    )
    divergentes, completude = declaracoes(entregas, base)
    abertas = partes_abertas(issue, ligadas, base)
    impedem, destaques = depois_do_merge(issue, entregas, base)
    revertidas, sem_merge = fora_da_entrega(ligadas, base)
    parcial = bool(abertas) or (completude is not None and not completude[1])
    estado = ENCERRADA
    if issue["estado"] != "closed":
        estado = estado_da_aberta(Fatos(ligadas, removidas, entregas, divergentes, parcial, impedem + revertidas))
    motivos = [
        *(f"PR #{n}: o vínculo com a issue saiu do corpo" for n in removidas),
        *divergentes,
        *abertas,
        *revertidas,
        *impedem,
        *destaques,
        *sem_merge,
        *motivos_da_entrega(entregas, completude, base),
    ]
    if not ligadas and not removidas:
        motivos.append("nenhuma PR declara vínculo com a issue")
        if any("corpos_anteriores" not in pr for pr in base.prs.values()):
            motivos.append(SEM_HISTORICO)
    todas = sorted({*ligadas, *removidas})
    passo = REABRIR if estado == ENCERRADA and revertidas else PASSOS[estado]
    return {"numero": numero, "estado": estado, "prs": todas, "motivos": motivos, "proximo_passo": passo}


def sem_issue(pr, repositorio):
    falta = falta_da_issue(linhas_que_valem(pr["corpo"]), repositorio)
    motivos = [falta or "o corpo declara Sem issue"]
    if pr.get("reverte"):
        motivos.append(f"reverte a PR #{pr['reverte']}")
    if "corpos_anteriores" not in pr:
        motivos.append(SEM_HISTORICO)
    ramo = porteiro.RAMO.fullmatch(pr.get("ramo", ""))
    return {
        "numero": pr["numero"],
        "estado": SEM_VINCULO,
        "pista": int(ramo.group(1)) if ramo else None,
        "motivos": motivos,
        "proximo_passo": "conferir se há issue e declarar o vínculo",
    }


def reconciliar(adapter):
    dados = adapter.ler()
    base = montar_base(dados)
    soltas = [pr for numero, pr in sorted(base.prs.items()) if not base.vinculos[numero]]
    return {
        "issues": [classificar(issue, base) for issue in sorted(dados["issues"], key=lambda i: i["numero"])],
        "sem_vinculo": [sem_issue(pr, dados["repositorio"]) for pr in soltas],
    }


def linhas_do_item(item):
    return [*(f"  motivo: {motivo}" for motivo in item["motivos"]), f"  próximo passo: {item['proximo_passo']}"]


def em_texto(resultado):
    linhas = ["Issues"]
    for item in resultado["issues"]:
        prs = ", ".join(f"#{numero}" for numero in item["prs"]) or "nenhuma"
        linhas += [f"#{item['numero']}: {item['estado']}", f"  PRs: {prs}", *linhas_do_item(item)]
    linhas.append("PRs sem vínculo")
    for item in resultado["sem_vinculo"]:
        pista = f" (pista: issue #{item['pista']} pelo nome do ramo, não é vínculo)" if item["pista"] else ""
        linhas += [f"#{item['numero']}{pista}", *linhas_do_item(item)]
    return "\n".join(linhas)


def main(argumentos):
    if len(argumentos) != 1:
        print(USO)
        return 2
    print(em_texto(reconciliar(ArquivoJson(argumentos[0]))))
    return 0


if __name__ == "__main__":
    saida_utf8.configurar()
    sys.exit(main(sys.argv[1:]))
