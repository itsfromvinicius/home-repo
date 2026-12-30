import json
import os
from copy import deepcopy
from unittest import mock

from scripts.aprender import head_publico
from scripts.aprender.apoio_vazamento import SEM_GANCHO
from scripts.aprender.test_corpo_pr import COM_CARTAO, HEAD
from scripts.aprender.test_frases_publicas import RepoComSistema

RAMO = "agent/fixture-7"
FRASE = " ".join(("girassois", "azuis", "navegam", "devagar"))
LOCAL = " ".join(("folhas", "roxas", "rodeiam", "planetas"))
ALERTA = "frase de mensagem real"


class HeadPublicado(RepoComSistema):
    def setUp(self):
        super().setUp()
        self.escrever(self.mesa, [{"texto": FRASE}, {"texto": LOCAL}])
        self.aceito(self.git("rm", "-r", "--cached", "scripts"))
        self.escrever(self.repo / ".gitignore", "scripts/\n")
        self.aceito(self.git("add", "-f", "scripts/aprender/nota.md"))
        self.aceito(self.commitar("base", "base", "modelo.md", SEM_GANCHO))
        self.main = self.sha()
        self.aceito(self.git("remote", "add", "origin", f"https://github.com/{head_publico.REPO}.git"))
        self.aceito(self.git("update-ref", "refs/remotes/origin/main", self.main))
        self.aceito(self.git("checkout", "-qb", RAMO))
        self.aceito(self.commitar("fixture", FRASE, "publicado.md", SEM_GANCHO))
        self.head = self.sha()
        self.pr = dict(
            number=7,
            state="OPEN",
            headRefName=RAMO,
            headRefOid=self.head,
            headRepository={"id": "R7"},
            baseRepository={"id": "R7"},
        )
        self.repo_api = dict(
            id="R7",
            nameWithOwner=head_publico.REPO,
            isFork=False,
            isPrivate=False,
            ref=dict(prefix="refs/heads/", name=RAMO, target={"__typename": "Commit", "oid": self.head}),
            pullRequests=dict(totalCount=1, nodes=[self.pr]),
        )
        self.resposta = {"data": {"repository": self.repo_api}}
        self.simular()

    def sha(self):
        return self.git("rev-parse", "HEAD").stdout.strip()

    def simular(self, bruto=None, erro=False):
        self.escrever(self.casa / "api.json", json.dumps(self.resposta) if bruto is None else bruto)
        self.escrever(
            self.gh,
            f"""#!/bin/sh
[ "$1 $2 $3" = "api --hostname github.com" ] || exit 1
if [ "$4" = "repos/itsfromvinicius/home-repo/git/ref/heads/main" ]; then
    echo {self.main}
    exit 0
fi
[ "$4" = graphql ] && [ "$8" = "ramo={RAMO}" ] && [ "${{10}}" = "ref=refs/heads/{RAMO}" ] || exit 1
cat "{self.casa}/api.json"
exit {int(erro)}
""",
        )

    def conferir_diff(self):
        return self.conferir_texto("fixture")

    def test_gh_no_path_nao_confirma_sha_local(self):
        falso = self.casa / "ramo/gh"
        self.escrever(falso, f'#!/bin/sh\ncat "{self.casa}/falsa.json"\n')
        falso.chmod(0o755)
        self.escrever(self.casa / "falsa.json", self.resposta)
        self.pr["state"] = "CLOSED"
        self.simular()
        with mock.patch.dict(os.environ, PATH=f"{falso.parent}{os.pathsep}{os.environ['PATH']}"):
            self.recusado(self.conferir_diff(), ALERTA)

    def test_so_blob_inteiro_de_texto_confirma_frase(self):
        for extra in (b"\0", b"x" * 9000 + b"\0", b"\xff", b"ok"):
            with self.subTest(tamanho=len(extra)):
                (self.repo / "extra.dat").write_bytes(LOCAL.encode() + b"\n" + extra)
                self.aceito(self.git("add", "extra.dat"))
                self.aceito(self.git("-c", SEM_GANCHO[0], "commit", "-qm", "extra"))
                self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = self.sha()
                self.simular()
                self.aceito(self.git("reset", "--hard", self.head))
                self.escrever(self.repo / ".gitattributes", "extra.dat diff\n")
                feito = self.conferir_texto(LOCAL)
                if extra == b"ok":
                    self.aceito(feito)
                else:
                    self.recusado(feito, "mensagem do commit:1: " + ALERTA)

    def test_head_publicado_no_diff_na_mensagem_e_no_corpo(self):
        self.aceito(self.conferir_diff())
        self.aceito(self.conferir_texto(FRASE))
        corpo = COM_CARTAO.replace(HEAD, self.head).replace("\nX\n", f"\n{FRASE}\n")
        self.aceito(self.conferir_texto(corpo, "--corpo-pr"))
        self.recusado(self.conferir_texto(LOCAL), "mensagem do commit:1: " + ALERTA)
        self.recusado(self.conferir_texto(corpo.replace(FRASE, LOCAL), "--corpo-pr"), "texto livre")
        self.pr["state"] = "CLOSED"
        self.simular()
        self.recusado(self.conferir_texto(FRASE), "mensagem do commit:1: " + ALERTA)
        self.recusado(self.conferir_texto(corpo, "--corpo-pr"), "texto livre")

    def test_commit_local_ref_de_rastreio_e_replace_nao_publicam(self):
        self.aceito(self.commitar("local", LOCAL, "local.md", SEM_GANCHO))
        self.aceito(self.git("update-ref", f"refs/remotes/origin/{RAMO}", "HEAD"))
        self.aceito(self.git("replace", self.head, "HEAD"))
        feito = self.conferir_diff()
        self.recusado(feito, "local.md:1: " + ALERTA)
        self.assertEqual(feito.stderr.count(ALERTA), 1)

    def test_lista_e_nome_nao_sao_dispensados(self):
        self.escrever(self.repo / "publicado.md", f"{FRASE} Sicrana berinjela\n")
        self.aceito(self.git("add", "publicado.md"))
        feito = self.conferir_diff()
        self.recusado(feito, "nome de terceiro")
        self.recusado(feito, "vocabulário das conversas")
        self.assertNotIn(ALERTA, feito.stderr)

    def test_outra_pr_fork_fechada_ou_sha_falso(self):
        for troca in (
            dict(headRefName="outro"),
            dict(headRepository={"id": "fork"}),
            dict(baseRepository={"id": "outro"}),
            dict(state="CLOSED"),
            dict(state="MERGED"),
            dict(headRefOid=self.main),
            dict(number=True),
        ):
            with self.subTest(troca=troca):
                self.repo_api["pullRequests"]["nodes"] = [self.pr | troca]
                self.simular()
                self.recusado(self.conferir_diff(), ALERTA)

    def test_resposta_parcial_ambigua_ou_forjada(self):
        for troca in (
            dict(isPrivate=True),
            dict(isFork=True),
            dict(nameWithOwner="outro/repo"),
            dict(ref=None),
            dict(pullRequests=dict(totalCount=0, nodes=[])),
            dict(pullRequests=dict(totalCount=2, nodes=[self.pr])),
            dict(pullRequests=dict(totalCount=1, nodes=[self.pr, self.pr])),
        ):
            with self.subTest(troca=troca):
                self.simular(json.dumps({"data": {"repository": self.repo_api | troca}}))
                self.recusado(self.conferir_diff(), ALERTA)
        dupla = json.dumps(self.resposta).replace('"state":', '"state": "CLOSED", "state":')
        for bruto in (dupla, "{", self.head, json.dumps(self.resposta | {"errors": [{}]})):
            self.simular(bruto)
            self.recusado(self.conferir_diff(), ALERTA)
        self.simular(erro=True)
        self.recusado(self.conferir_diff(), ALERTA)

    def test_head_ausente_revisao_local_ou_arvore_nao_sao_commit(self):
        arvore = self.git("rev-parse", "HEAD^{tree}").stdout.strip()
        for sha in ("9" * 40, "HEAD", arvore):
            resposta = deepcopy(self.resposta)
            repo = resposta["data"]["repository"]
            repo["ref"]["target"]["oid"] = sha
            repo["pullRequests"]["nodes"][0]["headRefOid"] = sha
            self.simular(json.dumps(resposta))
            self.recusado(self.conferir_diff(), ALERTA)

    def test_origem_local_errada_ou_sem_ramo(self):
        self.aceito(self.git("remote", "set-url", "origin", "https://github.com/outro/repo"))
        self.recusado(self.conferir_diff(), ALERTA)
        self.aceito(self.git("remote", "set-url", "origin", f"git@github.com:{head_publico.REPO}.git"))
        self.aceito(self.conferir_diff())
        self.aceito(self.git("checkout", "--detach", "-q"))
        self.recusado(self.conferir_diff(), ALERTA)
