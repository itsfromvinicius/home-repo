from scripts.fabrica import nivel, paradas, porteiro, rigor
from scripts.freios.registro_da_pr import sim_registrado

FLUXOS_DA_PROPOSTA = (".github/workflows/", ".github/actions/")
TRAVAS = (
    *nivel.SEMPRE,
    "scripts/fabrica/travas.py",
    "scripts/fabrica/rigor.py",
    "scripts/fabrica/passo.py",
    "scripts/fabrica/entrada.py",
)
NAO_AFROUXA = "scripts/mutar/equivalentes.json"


def muda_trava(nomes):
    return any(nome.lower().startswith(TRAVAS) and nome.lower() != NAO_AFROUXA for nome in nomes)


def dos_arquivos(cliente, pr, nomes, **como):
    def origem():
        return porteiro.da_implementacao(pr, cliente.repositorio, lambda rota: cliente.pedir("GET", rota))

    return porteiro.dos_arquivos([{"filename": nome} for nome in nomes], origem, ramo_do_repo=True, **como)


def sem_robo(cliente, pr, dados):
    if motivo := dos_arquivos(cliente, pr, dados["arquivos"], conserto=True):
        return paradas.Aviso(
            f"revisão com achados que o robô não conserta ({motivo})",
            "chief",
            "Corrija no mesmo ramo e peça agent:review.",
        )
    return None


def protegida(cliente, pr, dados):
    return rigor.da_fabrica(dados["arquivos"]) or bool(dos_arquivos(cliente, pr, dados["arquivos"]))


def conferir(cliente, pr, dados):
    head, nomes = dados["head"], dados["arquivos"]
    if any(nome.lower().startswith(FLUXOS_DA_PROPOSTA) for nome in nomes):
        return paradas.Aviso(
            "os checks deste commit rodam com o fluxo da própria proposta",
            "chief",
            "Confira o fluxo alterado e mescle pelas regras habituais.",
        )
    if rigor.falta_da_segunda(dados["registros"], nomes, head):
        return "agent:review"
    if muda_trava(nomes) and not any(sim_registrado(r, head) for r in dados["registros"]):
        return paradas.Aviso(
            "muda uma trava da Fábrica: falta o sim do dono",
            "chief",
            "Pergunte ao dono e registre Exige pessoa: sim e o Sim do dono na revisão deste head.",
        )
    return "mesclar"
