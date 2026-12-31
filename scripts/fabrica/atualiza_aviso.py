def ja_comentou(api, alvo, autor, marca):
    repo, numero = alvo
    rota = f"repos/{repo}/issues/{numero}/comments?per_page=100"
    paginas = api("--paginate", "--slurp", rota)
    return any(
        item["user"]["login"] == autor and marca in item["body"].splitlines() for pagina in paginas for item in pagina
    )


def avisar(api, gh, repo, plano):
    numero, head = plano["numero"], plano["head"]
    marca = f"<!-- agent:update-branch github {head} -->"
    if ja_comentou(api, (repo, numero), api("user")["login"], marca):
        return
    corpo = (
        f"{marca}\nA atualização automática parou no head `{head}`. "
        "O merge com conflito altera `.github`, que o publicador exige idêntica à principal.\n\n"
        "Responsável: chief. Resolva o conflito manualmente e confira os arquivos de `.github`."
    )
    gh("pr", "comment", str(numero), "--body", corpo)
