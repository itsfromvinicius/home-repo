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
        self.em_dia, self.corridas_vivas, self.conflitos = False, set(), set()
        self.somente_a_ref = False
        self.log, self.repetidas, self.autores, self.no_dia = "FAIL: test_x", [], [], 0

    def pr(self, numero=5, head=HEAD, corpo=CORPO):
        self.prs[numero] = {
            "number": numero,
            "state": "open",
            "body": corpo,
            "head": {"sha": head, "ref": "ramo", "repo": {"full_name": "X/y"}},
            "base": {"ref": "main", "repo": {"owner": {"login": "x", "id": 7}}},
            "merged": False,
            "merge_commit_sha": None,
            "liga": [],
        }
        self.rotulos[numero] = ["fabrica:na-fila-esperando-checks"]
        for nome in mesclar.EXIGIDOS:
            self.check(head, nome)

    def check(self, commit, nome, conclusao="success", **mais):
        lista = self.checks.setdefault(commit, [])
        lista.append(
            {
                "id": 1 + sum(map(len, self.checks.values())),
                "name": nome,
                "status": "completed" if conclusao else "queued",
                "conclusion": conclusao,
                "external_id": "",
                "details_url": "https://g/actions/runs/500/job/1",
                "output": {"title": ""},
                "app": {"id": check_da_porta.APP_DO_ACTIONS},
                **mais,
            }
        )

    def __call__(self, caminho, *args, entrada=None, **_):
        dado = json.loads(entrada) if entrada else None
        if caminho == "graphql":
            return self.ligadas(dado["variables"]["p"])
        metodo = (
            args[args.index("--method") + 1]
            if "--method" in args
            else "PUT"
            if "PUT" in args
            else "POST"
            if dado
            else "GET"
        )
        parte = caminho.removeprefix(f"repos/{REPO}/")
        for padrao, acao in self.ROTAS:
            achado = re.fullmatch(padrao, f"{metodo} {parte}")
            if achado:
                return acao(self, dado, *achado.groups())
        raise AssertionError(f"pedido inesperado: {metodo} {parte}")

    def ligadas(self, numero):
        pr = self.prs[numero]
        pr["merged"] = pr["merged"] or pr.get("soma") == self.ramos["main"]
        nos = [
            {
                "number": n,
                "state": self.issues[n]["state"].upper(),
                "repository": {"nameWithOwner": "X/y"},
                "labels": {"nodes": [{"name": r} for r in self.rotulos.get(n, [])]},
            }
            for n in pr["liga"]
        ]
        return {
            "data": {
                "repository": {
                    "pullRequest": {
                        "merged": pr["merged"],
                        "baseRefName": pr["base"]["ref"],
                        "url": f"u/{numero}",
                        "mergeCommit": {"oid": "m"},
                        "closingIssuesReferences": {"nodes": nos},
                    }
                }
            }
        }

    def ler_pr(self, _, numero):
        pr = self.prs[int(numero)]
        if f"+{pr['head']['sha'][:1]}" in self.ramos["main"] and not self.somente_a_ref:
            pr.update(state="closed", merged=True, merge_commit_sha=self.ramos["main"])
        return {**self.prs[int(numero)], "labels": [{"name": nome} for nome in self.rotulos[int(numero)]]}

    def ler_ref(self, _, ramo):
        return {"object": {"sha": self.ramos[ramo]}}

    def criar_ref(self, dado):
        self.ramos[dado["ref"].removeprefix("refs/heads/")] = dado["sha"]

    def apagar_ref(self, _, ramo):
        del self.ramos[ramo]

    def mover_ref(self, dado, ramo):
        if ramo == "main":
            if self.antes_de_avancar:
                self.antes_de_avancar.pop(0)()
            if self.protegida or dado["force"] or not dado["sha"].startswith(self.ramos[ramo] + "+"):
                raise erro(422)
        self.ramos[ramo] = dado["sha"]

    def somar(self, dado):
        if self.conflito or dado["head"] in self.conflitos:
            raise erro(409)
        if f"+{dado['head'][:1]}" in self.ramos[dado["base"]]:
            return None
        soma = self.ramos[dado["base"]] = f"{self.ramos[dado['base']]}+{dado['head'][:1]}"
        for pr in self.prs.values():
            if pr["head"]["sha"] == dado["head"]:
                pr["soma"] = soma
        return {"sha": "do-robo", "commit": {"tree": {"sha": self.arvore(soma)}}}

    def arvore(self, commit):
        return "a mesma" if self.em_dia and commit in ("m0+a", HEAD) else f"de {commit}"

    def ler_commit(self, _, commit):
        return {"tree": {"sha": self.arvore(commit)}}

    def criar_commit(self, dado):
        self.autores.append(dado["author"]["email"])
        return {"sha": f"{dado['parents'][0]}+{dado['parents'][1][:1]}"}

    def ler_corrida(self, _, corrida):
        estado = "in_progress" if corrida in self.corridas_vivas else "completed"
        return {"status": estado, "run_attempt": 1 + self.repetidas.count(corrida), "html_url": "corrida"}

    def trabalhos(self, _, corrida):
        deu = self.resultado.get(corrida, "failure")
        return {
            "jobs": [
                {
                    "id": 1,
                    "name": "Testes (1 de 4)",
                    "conclusion": deu,
                    "steps": [{"name": "Testes", "conclusion": deu}],
                },
                {"id": 2, "name": "Freios", "conclusion": deu, "steps": []},
            ]
        }

    def repetir(self, _, corrida):
        self.repetidas.append(corrida)

    def texto(self, _):
        return self.log

    def disparar(self, dado, fluxo):
        self.disparos.append((fluxo, self.ramos.get(dado["ref"], ""), dado.get("inputs")))

    def execucoes(self, _, soma):
        return {
            "workflow_runs": [
                {
                    "id": soma,
                    "status": "completed",
                    "conclusion": self.resultado.get(soma, "success"),
                    "html_url": "corrida",
                }
            ]
        }

    def execucoes_do_dia(self, *_):
        return [{"workflow_runs": [{"id": n, "conclusion": "success"} for n in range(self.no_dia)]}]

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
        prs = [
            {"number": n, "pull_request": {}}
            for n in self.prs
            if self.ler_pr(None, n)["state"] == "open" and rotulo in self.rotulos[n]
        ]
        return [
            prs,
            [
                {"number": n}
                for n, uma in self.issues.items()
                if uma["state"] == "open" and rotulo in self.rotulos.get(n, [])
            ],
        ]

    def ler_issue(self, _, numero):
        return self.issues[int(numero)]

    def mudar_issue(self, dado, numero):
        self.issues[int(numero)].update(dado)

    ROTAS = (
        (r"GET pulls/(\d+)", ler_pr),
        (r"GET git/ref/heads/(.+)", ler_ref),
        (r"POST git/refs", criar_ref),
        (r"DELETE git/refs/heads/(.+)", apagar_ref),
        (r"PATCH git/refs/heads/(.+)", mover_ref),
        (r"POST merges", somar),
        (r"POST git/commits", criar_commit),
        (r"GET git/commits/(.+)", ler_commit),
        (r"GET actions/runs/([^/]+)", ler_corrida),
        (r"GET actions/runs/(.+)/jobs\?per_page=100", trabalhos),
        (r"POST actions/runs/(.+)/rerun-failed-jobs", repetir),
        (r"POST actions/workflows/([\w.-]+)/dispatches", disparar),
        (r"GET actions/workflows/freios\.yml/runs\?event=workflow_dispatch&head_sha=(.+)", execucoes),
        (r"GET actions/workflows/[\w.-]+/runs\?created=.+", execucoes_do_dia),
        (r"GET commits/(.+)/check-runs\?per_page=100", ler_checks),
        (r"POST check-runs", criar_check),
        (r"PATCH check-runs/(\d+)", mudar_check),
        (r"GET issues/(\d+)/comments\?per_page=100", ler_comentarios),
        (r"POST issues/(\d+)/comments", comentar),
        (r"GET issues/(\d+)/labels\?per_page=100", ler_rotulos),
        (r"PUT issues/(\d+)/labels", por_rotulos),
        (r"DELETE issues/(\d+)/labels/(.+)", tirar_rotulo),
        (r"GET issues\?labels=(.+)&state=open&per_page=100", filhas),
        (r"GET issues/(\d+)", ler_issue),
        (r"PATCH issues/(\d+)", mudar_issue),
    )
