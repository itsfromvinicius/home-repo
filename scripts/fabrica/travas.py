from scripts.fabrica import paradas, porteiro, rigor

FLUXOS_DA_PROPOSTA = (".github/workflows/", ".github/actions/")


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
    medida = rigor.medicao(lambda rota: cliente.pedir("GET", rota), head)
    if not medida or not medida["aprovada"]:
        onde = f" Relatório: {medida['url']}" if medida else ""
        return paradas.Aviso(
            "mutação não aprovada neste commit" if medida else "mutação não medida neste commit",
            "chief",
            f"Mate os sobreviventes ou registre o motivo, e peça agent:review.{onde}",
        )
    if rigor.falta_da_segunda(dados["registros"], nomes, head):
        return "agent:review"
    if medida["sem_medida"]:
        registrar_sem_medida(cliente, pr["number"], head, medida["url"])
    return "mesclar"


def registrar_sem_medida(cliente, numero, head, url):
    marca = f"<!-- fabrica:mutacao-sem-medida {head} -->"
    if paradas.do_robo(cliente.todas(f"issues/{numero}/comments"), marca):
        return
    texto = f"{marca}\nMutação: há linguagem sem ferramenta neste commit, que não foi medida. Arquivos: {url}"
    cliente.pedir("POST", f"issues/{numero}/comments", {"body": texto})
