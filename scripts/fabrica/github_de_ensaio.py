import json
import re
import subprocess

from scripts.fabrica import check_da_porta, mesclar

REPO, HEAD, CORPO = "x/y", "a" * 40, "Door: two-way"


def erro(codigo):
    return subprocess.CalledProcessError(1, "gh", stderr=f"HTTP {codigo}")


class GitHub:
    def __init__(self):
        self.ramos, self.somas = {"main": "m0"}, 0
        self.prs, self.checks, self.issues, self.comentarios, self.rotulos, self.disparos = {}, {}, {}, {}, {}, []
        self.resultado, self.antes_de_avancar, self.protegida, self.conflito = {}, [], False, False

    def pr(self, numero=5, head=HEAD, corpo=CORPO):
        self.prs[numero] = {"number": numero, "state": "open", "body": corpo, "head": {"sha": head, "repo": {"full_name": "X/y"}}, "base": {"ref": "main"}, "merged": False, "liga": []}
        self.rotulos[numero] = ["fabrica:pronta"]
        for nome in mesclar.EXIGIDOS:
            self.check(head, nome)

    def check(self, commit, nome, conclusao="success", **mais):
        lista = self.checks.setdefault(commit, [])
        lista.append({"id": 1 + sum(map(len, self.checks.values())), "name": nome, "status": "completed" if conclusao else "queued", "conclusion": conclusao,
                      "external_id": "", "output": {"title": ""}, "app": {"id": check_da_porta.APP_DO_ACTIONS}, **mais})

    def __call__(self, caminho, *args, entrada=None, **_):
        dado = json.loads(entrada) if entrada else None
        if caminho == "graphql":
            return self.ligadas(dado["variables"]["p"])
        metodo = args[args.index("--method") + 1] if "--method" in args else "PUT" if "PUT" in args else "POST" if dado else "GET"
        parte = caminho.removeprefix(f"repos/{REPO}/")
        for padrao, acao in self.ROTAS:
            achado = re.fullmatch(padrao, f"{metodo} {parte}")
            if achado:
                return acao(self, dado, *achado.groups())
        raise AssertionError(f"pedido inesperado: {metodo} {parte}")

    def ligadas(self, numero):
        pr = self.prs[numero]
        pr["merged"] = pr["merged"] or pr.get("soma") == self.ramos["main"]
        nos = [{"number": n, "state": self.issues[n]["state"].upper(), "repository": {"nameWithOwner": "X/y"}, "labels": {"nodes": [{"name": r} for r in self.rotulos.get(n, [])]}} for n in pr["liga"]]
        return {"data": {"repository": {"pullRequest": {"merged": pr["merged"], "baseRefName": pr["base"]["ref"], "url": f"u/{numero}", "mergeCommit": {"oid": "m"}, "closingIssuesReferences": {"nodes": nos}}}}}

    def ler_pr(self, _, numero):
        return {**self.prs[int(numero)], "labels": [{"name": nome} for nome in self.rotulos[int(numero)]]}

    def ler_ref(self, _, ramo):
        return {"object": {"sha": self.ramos[ramo]}}

    def criar_ref(self, dado):
        self.ramos[dado["ref"].removeprefix("refs/heads/")] = dado["sha"]

    def apagar_ref(self, _, ramo):
        del self.ramos[ramo]

    def mover_ref(self, dado, ramo):
        if self.antes_de_avancar:
            self.antes_de_avancar.pop(0)()
        if self.protegida or not dado["sha"].startswith(self.ramos[ramo] + "+") or dado["force"]:
            raise erro(422)
        self.ramos[ramo] = dado["sha"]

    def somar(self, dado):
        if self.conflito:
            raise erro(409)
        soma = self.ramos[dado["base"]] = f"{self.ramos[dado['base']]}+{dado['head'][:1]}"
        for pr in self.prs.values():
            if pr["head"]["sha"] == dado["head"]:
                pr["soma"] = soma
        return {"sha": soma}

    def disparar(self, dado, fluxo):
        self.disparos.append((fluxo, self.ramos.get(dado["ref"], ""), dado.get("inputs")))

    def execucoes(self, _, soma):
        return {"workflow_runs": [{"status": "completed", "conclusion": self.resultado.get(soma, "success"), "html_url": "corrida"}]}

    def ler_checks(self, _, commit):
        return [{"check_runs": self.checks.get(commit, [])}]

    def criar_check(self, dado):
        self.check(dado.pop("head_sha"), dado.pop("name"), dado.pop("conclusion"), **dado)

    def mudar_check(self, dado, numero):
        next(um for lista in self.checks.values() for um in lista if um["id"] == int(numero)).update(dado)

    def ler_comentarios(self, _, numero):
        return [[{"body": texto} for texto in self.comentarios.get(int(numero), [])]]

    def comentar(self, dado, numero):
        self.comentarios.setdefault(int(numero), []).append(dado["body"])

    def ler_rotulos(self, _, numero):
        return [[{"name": nome} for nome in self.rotulos.get(int(numero), [])]]

    def por_rotulos(self, dado, numero):
        self.rotulos[int(numero)] = dado["labels"]

    def tirar_rotulo(self, _, numero, nome):
        self.rotulos[int(numero)].remove(nome)

    def filhas(self, _, rotulo):
        return [[{"number": n} for n, uma in self.issues.items() if uma["state"] == "open" and rotulo in self.rotulos.get(n, [])]]

    def ler_issue(self, _, numero):
        return self.issues[int(numero)]

    def mudar_issue(self, dado, numero):
        self.issues[int(numero)].update(dado)

    ROTAS = (
        (r"GET pulls/(\d+)", ler_pr), (r"GET git/ref/heads/(.+)", ler_ref), (r"POST git/refs", criar_ref), (r"DELETE git/refs/heads/(.+)", apagar_ref),
        (r"PATCH git/refs/heads/(.+)", mover_ref), (r"POST merges", somar), (r"POST actions/workflows/([\w.-]+)/dispatches", disparar),
        (r"GET actions/workflows/freios\.yml/runs\?event=workflow_dispatch&head_sha=(.+)", execucoes), (r"GET commits/(.+)/check-runs\?per_page=100", ler_checks),
        (r"POST check-runs", criar_check), (r"PATCH check-runs/(\d+)", mudar_check), (r"GET issues/(\d+)/comments\?per_page=100", ler_comentarios),
        (r"POST issues/(\d+)/comments", comentar), (r"GET issues/(\d+)/labels\?per_page=100", ler_rotulos), (r"PUT issues/(\d+)/labels", por_rotulos),
        (r"DELETE issues/(\d+)/labels/(.+)", tirar_rotulo), (r"GET issues\?labels=(.+)&state=open&per_page=100", filhas), (r"GET issues/(\d+)", ler_issue), (r"PATCH issues/(\d+)", mudar_issue),
    )
