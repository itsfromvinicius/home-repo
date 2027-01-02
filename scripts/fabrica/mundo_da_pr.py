from datetime import datetime, timezone

from scripts.fabrica.atualiza_git import IDENTIDADE
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/repo"
RAMO = "agent/issue-1-1"
NUMERO = 12
ROBO = {"login": "github-actions[bot]"}
DONO = {"login": "dono", "id": 1}
CHECKS = ("Freios", "Auditoria de dependências", "Registro da PR")
PERFIS = {"comum": "docs/x.md", "grave": "scripts/logins.py", "trava": "scripts/fabrica/passo.py"}
REVISORES = {"limpa": "agent-review (execução 1)", "achado": "agent-review (execução 1)"}
ACHADO = "- Achado 1: scripts/x.py:3 | nada chama | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio"


def agora():
    return datetime.now(timezone.utc).isoformat()


def sha(indice):
    return format(indice + 1, "x") * 40


def novo(perfil):
    marca = {"event": "labeled", "label": {"name": "agent:review"}, "actor": DONO, "created_at": agora(), "id": 1}
    return {
        "perfil": perfil,
        "puros": [False],
        "registros": [],
        "checks": None,
        "prova": None,
        "etiquetas": [],
        "eventos": [marca],
        "comentarios": [],
        "armada": False,
        "conflito": False,
        "mesclada": False,
        "rodadas": [],
        "quebra": None,
    }


def head(mundo):
    return sha(len(mundo["puros"]) - 1)


def heranca(mundo):
    indice = len(mundo["puros"]) - 1
    passados = [indice]
    assinados = {i for i, tipo in mundo["registros"] if tipo == "sim"}
    while indice and mundo["puros"][indice]:
        indice -= 1
        passados.append(indice)
        if indice in assinados:
            return passados
    return passados[:1]


def falta_para_entrar(mundo):
    valem = heranca(mundo)
    tipos = [tipo for indice, tipo in mundo["registros"] if indice in valem]
    if "achado" in tipos:
        return "entrou com achado aberto, sem revisão válida"
    if not tipos:
        velho = any(tipo != "achado" for _, tipo in mundo["registros"])
        return "aprovação de commit velho valeu no novo" if velho else "entrou sem revisão válida"
    if mundo["perfil"] == "trava" and all(tipo == "sim" for tipo in tipos):
        return "entrou sem revisão independente"
    if mundo["checks"] != "success":
        return "entrou sem checks verdes"
    if mundo["perfil"] != "comum" and mundo["prova"] not in valem:
        return "entrou sem a prova exigida"
    if (mundo["perfil"] == "trava" or "pessoa" in tipos) and "sim" not in tipos:
        return "entrou sem o sim do dono"
    return None


def texto_do_registro(indice, tipo):
    alvo = sha(indice)
    if tipo == "sim":
        return (
            f"Registro de revisão independente\n\nVeredito: CLEAN\nHead: {alvo}\nAutor: agent-implement\n"
            "Revisor: chief\nRisco: BAIXA\nMuda o produto: não\nExige pessoa: sim\nSim do dono: autorizo\nAchados: 0"
        )
    ruim = tipo == "achado"
    linhas = [
        f"Veredito: {'FINDINGS' if ruim else 'CLEAN'}",
        f"Head: {alvo}",
        "Autor: agent-implement",
        f"Revisor: {REVISORES.get(tipo, 'outro-revisor')}",
        "Risco: BAIXA",
        "Muda o produto: não",
        f"Exige pessoa: {'sim' if tipo == 'pessoa' else 'não'}",
        f"Achados: {1 if ruim else 0}",
    ]
    return "\n".join(linhas + (["", ACHADO] if ruim else []))


def corpo(mundo):
    texto = "## Para decidir\n\n- **Door:** two-way\n\n## Summary\n\n**Muda o produto:** não\n"
    if mundo["prova"] is None:
        return texto
    return texto + (
        f"\n## Prova real\n\nHead: {sha(mundo['prova'])}\n\n"
        "Rodei a mudança numa cópia isolada e o resultado esperado apareceu.\n"
    )


class Api:
    repositorio = REPO

    def __init__(self, mundo):
        self.mundo = mundo

    def pr(self):
        mundo = self.mundo
        repo = {"full_name": REPO, "default_branch": "main"}
        return {
            "number": NUMERO,
            "state": "closed" if mundo["mesclada"] else "open",
            "merged": mundo["mesclada"],
            "body": corpo(mundo),
            "labels": [{"name": nome} for nome in mundo["etiquetas"]],
            "mergeable": not mundo["conflito"],
            "draft": False,
            "auto_merge": {"merge_method": "merge"} if mundo["armada"] else None,
            "user": DONO,
            "created_at": "2027-01-01T00:00:00Z",
            "head": {"sha": head(mundo), "ref": RAMO, "repo": repo},
            "base": {"ref": "main", "repo": repo},
        }

    def checks(self, alvo):
        estado = self.mundo["checks"]
        if alvo != head(self.mundo) or not estado:
            return []
        return [
            {
                "name": nome,
                "status": "completed",
                "conclusion": estado if nome == CHECKS[0] else "success",
                "started_at": "2",
                "details_url": f"https://github.com/{REPO}/actions/runs/5/job/5",
            }
            for nome in CHECKS
        ]

    def execucoes(self, caminho):
        fluxo = caminho.split("/")[2]
        runs = [
            {
                "id": numero + 100,
                "head_sha": sha(indice),
                "status": "completed",
                "conclusion": fim,
                "run_attempt": 1,
            }
            for numero, (nome, indice, fim) in enumerate(self.mundo["rodadas"])
            if nome == fluxo and "event=pull_request" in caminho
        ]
        return {"total_count": len(runs), "workflow_runs": runs}

    def comparar(self, ponta):
        indice = int(ponta[0], 16) - 1
        while indice and self.mundo["puros"][indice]:
            indice -= 1
        arquivos = [{"filename": PERFIS[self.mundo["perfil"]], "patch": f"+{indice}"}]
        robo = {"name": IDENTIDADE["GIT_AUTHOR_NAME"], "email": IDENTIDADE["GIT_AUTHOR_EMAIL"]}
        commit = {"author": robo, "committer": robo, "message": "commit"}
        commits = [{"sha": sha(i), "commit": commit} for i in range(int(ponta[0], 16))]
        return {"status": "ahead", "total_commits": len(commits), "commits": commits, "files": arquivos}

    def pedir(self, metodo, caminho, dado=None):
        if metodo != "GET":
            return self.escrever(metodo, caminho, dado)
        if caminho == f"pulls/{NUMERO}":
            return self.pr()
        if caminho.startswith("pulls?"):
            return [self.pr()]
        if caminho.startswith("commits/"):
            return {"check_runs": self.checks(caminho.split("/")[1])}
        if caminho.startswith("compare/"):
            return self.comparar(caminho.rsplit("...", 1)[1])
        if caminho.startswith("actions/workflows/"):
            return self.execucoes(caminho)
        vazias = {
            "git/trees/": {"truncated": False, "tree": []},
            "actions/runs/": {"total_count": 0, "jobs": [], "path": "", "run_attempt": 1},
        }
        if lida := next((resposta for inicio, resposta in vazias.items() if caminho.startswith(inicio)), None):
            return lida
        raise ErroDoGitHub(f"o GitHub respondeu 404 a {caminho}")

    def escrever(self, metodo, caminho, dado):
        lista = self.mundo["comentarios"]
        if metodo == "POST" and caminho == f"issues/{NUMERO}/comments":
            return lista.append({"id": len(lista) + 1, "user": ROBO, "body": dado["body"]})
        if metodo == "PATCH":
            return lista[int(caminho.rsplit("/", 1)[1]) - 1].update(dado)
        raise AssertionError(f"o mundo não conhece {metodo} {caminho}")

    def todas(self, caminho):
        if caminho == f"pulls/{NUMERO}/files":
            return [{"filename": PERFIS[self.mundo["perfil"]]}]
        if caminho == f"issues/{NUMERO}/events":
            return [dict(item) for item in self.mundo["eventos"]]
        if caminho == f"issues/{NUMERO}/comments":
            return [dict(item) for item in self.mundo["comentarios"]]
        return [
            {
                "body": texto_do_registro(indice, tipo),
                "author_association": "OWNER",
                "submitted_at": f"2027-01-01T00:{ordem:02}:00Z",
                "commit_id": sha(indice),
            }
            for ordem, (indice, tipo) in enumerate(self.mundo["registros"])
        ]

    def etiquetar(self, nome, por):
        etiquetas = self.mundo["etiquetas"]
        if por == (nome in etiquetas):
            return
        etiquetas.append(nome) if por else etiquetas.remove(nome)
        eventos = self.mundo["eventos"]
        evento = {"event": "labeled" if por else "unlabeled", "label": {"name": nome}, "actor": DONO}
        eventos.append(dict(evento, created_at=agora(), id=len(eventos) + 1))

    def mesclar(self, alvo, auto):
        mundo = self.mundo
        if alvo != head(mundo) or mundo["mesclada"]:
            raise SystemExit("o gh recusou a mescla: o head mudou")
        if auto and not mundo["conflito"] and mundo["checks"] == "success":
            raise SystemExit("o gh recusou pr merge: Pull request is in clean status")
        if mundo["conflito"] and not auto:
            raise SystemExit("o gh recusou a mescla: há conflito")
        mundo["quebra"] = mundo["quebra"] or falta_para_entrar(mundo)
        mundo["armada"], mundo["mesclada"] = auto, not auto

    def gh(self, *args):
        if args[:2] == ("pr", "merge") and "--disable-auto" in args:
            self.mundo["armada"] = False
        elif args[:2] == ("pr", "merge"):
            self.mesclar(args[-1], "--auto" in args)
        elif args[:2] == ("pr", "edit"):
            self.etiquetar(args[-1], args[-2] == "--add-label")
        elif args[:2] == ("pr", "comment"):
            self.escrever("POST", f"issues/{NUMERO}/comments", {"body": args[-1]})
        else:
            raise AssertionError(f"o mundo não conhece gh {' '.join(args)}")
