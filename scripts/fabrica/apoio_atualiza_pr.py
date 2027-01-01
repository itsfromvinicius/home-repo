import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr

REPO = "dono/projeto"
AGORA = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
MANUAL = ("mantenedor", "workflow_dispatch", "refs/heads/main")
AUTOMATICO = (pr.BOT, *MANUAL[1:])


class GitLocal:
    repo, ramo = REPO, "main"

    def __init__(self, url):
        self.url = url
        self.prs = {}

    def listar(self):
        return list(self.prs.values())

    def ler(self, numero):
        item = self.prs[numero]
        return item, {
            "headRefOid": item["head"]["sha"],
            "mergeStateStatus": item["estado"],
            "reviewDecision": item.get("revisao", ""),
            "updatedAt": item["quando"],
        }

    def principal(self):
        return arvore.remoto(self.url, self.ramo)

    def tomar(self, numero, sha):
        if arvore.remoto(self.url, self.prs[numero]["head"]["ref"]) != sha:
            raise arvore.RamoAndou("mudou")

    def autorizar(self, pessoa):
        return pessoa == "mantenedor"

    def despachar(self, numero):
        return pr.GitHub(self.repo, self.ramo).despachar(numero)

    def ja_falhou(self, numero, head, base):
        return self.prs[numero].get("falhou") == (head, base)

    def caso_grave(self, numero):
        return pr.grave(self.prs[numero].get("arquivos", ["scripts/logins.py"]))

    def bloqueio_anterior(self, numero):
        return self.prs[numero].get("bloqueio")

    def clean_registrado(self, item):
        return item.get("clean") == item["head"]["sha"]


class AtualizaLocal(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        cwd = Path.cwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(pasta)
        arvore.git("init", "-q", "-b", "main")
        arvore.git("config", "user.name", "Teste")
        arvore.git("config", "user.email", "teste@example.org")
        self.raiz = self.commit("compartilhado.txt", "inicial")
        self.url = str(Path(pasta) / "remoto.git")
        arvore.git("init", "-q", "--bare", self.url)
        Path(".git/info/exclude").write_text("/remoto.git/\n", encoding="utf-8")
        self.enviar("main")
        self.cliente = GitLocal(self.url)
        self.gh = self.enterContext(patch.object(pr, "gh"))

    def commit(self, arquivo, texto, data="2026-12-28T11:00:00+00:00"):
        caminho = Path(arquivo)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto + "\n", encoding="utf-8")
        arvore.git("add", arquivo)
        arvore.git("commit", "-qm", arquivo, env={**os.environ, "GIT_COMMITTER_DATE": data})
        return arvore.git("rev-parse", "HEAD")

    def enviar(self, ramo):
        arvore.git("push", self.url, f"HEAD:refs/heads/{ramo}")

    def abrir(self, numero, arquivo="pr.txt", *, ponto=None, **campos):
        origem = campos.pop("origem", REPO)
        estado = campos.pop("estado", "BEHIND")
        etiquetas = campos.pop("etiquetas", ())
        ramo = f"ramo-{numero}"
        arvore.git("checkout", "-qB", ramo, ponto or self.raiz)
        head = self.commit(arquivo, f"PR {numero}", campos.pop("data", "2026-12-28T11:00:00+00:00"))
        self.enviar(ramo)
        self.cliente.prs[numero] = dict(
            number=numero,
            state="open",
            estado=estado,
            quando="2026-12-28T11:00:00+00:00",
            head={"ref": ramo, "sha": head, "repo": {"full_name": origem}},
            base={"ref": "main"},
            labels=[{"name": etiqueta} for etiqueta in etiquetas],
            **campos,
        )
        return head

    def principal(self, arquivo="principal.txt", texto="main andou"):
        arvore.git("checkout", "-q", "main")
        base = self.commit(arquivo, texto)
        self.enviar("main")
        return base

    def rodada(self):
        fila = pr.preparar(self.cliente, AGORA)
        enviados = pr.aplicar(self.cliente, fila, "credencial-sintetica")
        pr.despachar_conflitos(self.cliente, fila)
        return enviados

    def remoto(self, numero):
        return arvore.remoto(self.url, f"ramo-{numero}")

    def pais(self, numero):
        return arvore.git("show", "-s", "--format=%P", self.remoto(numero)).split()

    def preparar_resolucao(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        arvore.git("checkout", "-q", "ramo-1")
        self.assertEqual(arvore.rodar("merge", "--no-edit", base).returncode, 1)
        novo = self.commit("compartilhado.txt", "resolução com os dois lados")
        arvore.conferir(head, base, novo)
        return head, base, novo

    def publicar_resolucao(self, head, base, novo):
        with patch.object(pr, "saida") as saida, patch.dict(os.environ, FACTORY_PAT="sintetica", PR_NUMBER="1"):
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
        return saida
