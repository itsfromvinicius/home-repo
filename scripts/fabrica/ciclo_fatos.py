def nova_issue():
    return {
        "abertura": None,
        "prs": set(),
        "criterios": [],
        "provas": [],
        "declarada": None,
        "fechada": None,
        "reaberta": None,
        "mencao": None,
        "avanco": None,
    }


def nova_pr():
    return {
        "abertura": None,
        "issues": set(),
        "estado": "aberta",
        "mescla": None,
        "commits": [],
        "sinais": [],
        "revertida": None,
        "reaberta": None,
        "mencao": None,
        "avanco": None,
    }


def marcar(item, quando, avancou):
    item["mencao"] = item["mencao"] or quando
    if avancou:
        item["avanco"] = quando


def issue_aberta(issue, um):
    issue["abertura"] = issue["abertura"] or um["quando"]


def issue_fechada(issue, um):
    issue["fechada"] = um["quando"]


def issue_reaberta(issue, um):
    issue["reaberta"], issue["fechada"] = um["quando"], None


def criterio(issue, um):
    if not issue["criterios"] or issue["criterios"][-1]["versao"] != um["versao"]:
        issue["criterios"].append(um)


def prova(issue, um):
    issue["provas"].append(um)


def entrega_integral(issue, um):
    issue["declarada"] = um["pr"]


def pr_aberta(pr, um):
    pr["abertura"] = pr["abertura"] or um["quando"]
    pr["commits"].append(um)


def commit(pr, um):
    pr["commits"].append(um)


def pr_fechada(pr, um):
    if pr["estado"] != "mesclada":
        pr["estado"] = "fechada"


def pr_reaberta(pr, um):
    pr["estado"], pr["reaberta"] = "aberta", um["quando"]


def pr_mesclada(pr, um):
    pr["estado"], pr["mescla"] = "mesclada", um


def reversao(pr, um):
    pr["revertida"] = um["quando"]


def mudancas_pedidas(pr, um):
    pr["sinais"].append(um)


def etapa(pr, um):
    if um["resultado"] in ("falha", "mudancas"):
        pr["sinais"].append(um)


def por_nome(*funcoes):
    return {funcao.__name__: funcao for funcao in funcoes}


DA_ISSUE = por_nome(issue_aberta, issue_fechada, issue_reaberta, criterio, prova, entrega_integral)
DA_PR = por_nome(pr_aberta, commit, pr_fechada, pr_reaberta, pr_mesclada, reversao, mudancas_pedidas, etapa)


def sem_repeticao(eventos):
    vistos = {}
    for um in eventos:
        if um["tipo"] == "etapa":
            chave = ("etapa", um["nome"], um["execucao"], um["tentativa"])
        else:
            chave = tuple(sorted((campo, str(valor)) for campo, valor in um.items()))
        vistos.setdefault(chave, um)
    return list(vistos.values())


def citadas(um):
    return set(um.get("issues", [])) | ({um["issue"]} if "issue" in um else set())


def ligar(eventos):
    issues, prs = {}, {}
    for um in eventos:
        for numero in citadas(um):
            issues.setdefault(numero, nova_issue())
        if "pr" in um:
            prs.setdefault(um["pr"], nova_pr())["issues"] |= citadas(um)
            for numero in citadas(um):
                issues[numero]["prs"].add(um["pr"])
    return issues, prs


def aplicar(um, issues, prs):
    tipo = um["tipo"]
    avancou = tipo != "etapa" or um["resultado"] in ("sucesso", "mudancas")
    donas = citadas(um)
    if "pr" in um:
        pr = prs[um["pr"]]
        marcar(pr, um["quando"], avancou)
        donas |= pr["issues"]
        if tipo in DA_PR:
            DA_PR[tipo](pr, um)
    for numero in donas:
        marcar(issues[numero], um["quando"], avancou)
    if tipo in DA_ISSUE:
        DA_ISSUE[tipo](issues[um["issue"]], um)


def montar(eventos):
    unicos = sem_repeticao(eventos)
    issues, prs = ligar(unicos)
    for um in unicos:
        aplicar(um, issues, prs)
    return {
        "issues": issues,
        "prs": prs,
        "etapas": [um for um in unicos if um["tipo"] == "etapa"],
        "eventos": len(unicos),
        "repetidos": len(eventos) - len(unicos),
    }
