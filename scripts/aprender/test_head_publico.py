import json
import os
import subprocess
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

    def test_cinco_palavras_em_duas_linhas_no_head_e_na_main(self):
        inicio, fim = "girassois azuis", "navegam devagar hoje"
        frase = f"{inicio}\n{fim}"
        self.escrever(self.mesa, [{"texto": f"{inicio} {fim}"}])
        self.escrever(self.repo / "a.py", inicio)
        self.escrever(self.repo / "b.py", fim)
        self.escrever(self.repo / "c.md", frase)
        self.aceito(self.commitar("outra ordem", f"{fim}\n{inicio}", "d.yml", SEM_GANCHO))
        self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = self.sha()
        self.simular()
        self.aceito(self.commitar("local", frase, "pasta com espaco/e.yml", SEM_GANCHO))
        self.recusado(self.conferir_diff(), ALERTA)
        self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = self.sha()
        self.simular()
        self.aceito(self.conferir_diff())
        self.main = self.sha()
        self.simular(erro=True)
        self.aceito(self.conferir_diff())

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

    def test_destino_de_link_simbolico_nao_confirma_frase(self):
        (self.repo / "atalho").symlink_to(LOCAL)
        self.aceito(self.git("add", "atalho"))
        self.aceito(self.git("-c", SEM_GANCHO[0], "commit", "-qm", "atalho"))
        self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = self.sha()
        self.simular()
        self.aceito(self.git("reset", "--hard", self.head))
        self.recusado(self.conferir_texto(LOCAL), "mensagem do commit:1: " + ALERTA)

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

    def ausente(self, na_main):
        self.aceito(self.commitar("nova", LOCAL, "novo.md", SEM_GANCHO))
        sha = self.sha()
        self.remoto = self.casa / "publico.git"
        self.aceito(self.git("clone", "--bare", "--local", ".", str(self.remoto)))
        self.aceito(self.git("reset", "--hard", self.head))
        (self.repo / ".git/objects" / sha[:2] / sha[2:]).unlink()
        if na_main:
            self.main = sha
        else:
            self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = sha
        self.simular()
        return sha

    def transporte(self, sha, falha=False):
        executar = subprocess.run
        pedidos = []

        def chamar(comando, **kwargs):
            if "fetch" not in comando:
                return executar(comando, **kwargs)
            pedidos.append(comando)
            self.assertEqual(list(comando[-2:]), [f"https://github.com/{head_publico.REPO}.git", sha])
            self.assertIn("--depth=1", comando)
            self.assertIn("--no-tags", comando)
            self.assertIn("http.followRedirects=false", comando)
            self.assertNotIn("GH_TOKEN", kwargs["env"])
            self.assertEqual(kwargs["env"]["GIT_CONFIG_GLOBAL"], os.devnull)
            if falha:
                raise subprocess.CalledProcessError(1, comando)
            return executar([*comando[:-2], self.remoto.as_uri(), sha], **kwargs)

        self.enterContext(mock.patch.object(subprocess, "run", side_effect=chamar))
        return pedidos

    def test_busca_main_exata_sem_publicar_texto_local(self):
        sha = self.ausente(True)
        pedidos = self.transporte(sha)
        self.aceito(self.conferir_texto(LOCAL))
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(self.sha(), self.head)
        self.assertEqual(self.git("rev-parse", "--is-shallow-repository").stdout.strip(), "false")

    def test_texto_fora_do_commit_buscado_ainda_cai(self):
        sha = self.ausente(True)
        pedidos = self.transporte(sha)
        outra = " ".join(("canarios", "violeta", "trazem", "tulipas"))
        self.escrever(self.mesa, [{"texto": LOCAL}, {"texto": outra}])
        self.recusado(self.conferir_texto(f"{LOCAL}\n{outra}"), "mensagem do commit:2: " + ALERTA)
        self.assertEqual(len(pedidos), 1)

    def test_busca_head_confirmado_sem_confundir_com_o_checkout(self):
        sha = self.ausente(False)
        pedidos = self.transporte(sha)
        self.aceito(self.conferir_texto(LOCAL))
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(self.sha(), self.head)

    def test_falha_na_busca_da_main_ou_pr_tem_motivo_proprio(self):
        sha = self.ausente(True)
        pedidos = self.transporte(sha, falha=True)
        for fonte in ("main", "PR"):
            feito = self.conferir_texto(LOCAL)
            self.recusado(feito, f"não consegui ler a {fonte} pública: rode git fetch")
            self.assertNotIn(ALERTA, feito.stderr)
            self.assertNotIn(LOCAL, feito.stderr)
            self.assertNotIn("travaVazamento", feito.stderr)
            self.assertEqual(len(pedidos), 1)
            pedidos.clear()
            self.main = self.git("rev-parse", "HEAD^").stdout.strip()
            self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = sha
            self.simular()

    def test_fetch_sem_o_objeto_exato_recusa_sem_segunda_busca(self):
        sha = self.ausente(True)
        self.remoto = self.casa / "outro.git"
        self.aceito(self.git("init", "--bare", str(self.remoto)))
        pedidos = self.transporte(sha)
        self.recusado(self.conferir_texto(LOCAL), "não consegui ler a main pública: rode git fetch")
        self.assertEqual(len(pedidos), 1)

    def test_arvore_buscada_nao_vale_como_commit(self):
        sha = self.ausente(True)
        self.main = self.git(f"--git-dir={self.remoto}", "rev-parse", f"{sha}^{{tree}}").stdout.strip()
        (self.repo / ".git/objects" / self.main[:2] / self.main[2:]).unlink()
        self.simular()
        pedidos = self.transporte(self.main)
        self.recusado(self.conferir_texto(LOCAL), "não consegui ler a main pública: rode git fetch")
        self.assertEqual(len(pedidos), 1)

    def test_pr_no_mesmo_commit_da_main_nao_busca_de_novo(self):
        sha = self.ausente(True)
        self.pr["headRefOid"] = self.repo_api["ref"]["target"]["oid"] = sha
        self.simular()
        inedita = " ".join(("canarios", "violeta", "trazem", "tulipas"))
        self.escrever(self.mesa, [{"texto": inedita}])
        pedidos = self.transporte(sha)
        self.recusado(self.conferir_texto(inedita), "mensagem do commit:1: " + ALERTA)
        self.assertEqual(len(pedidos), 1)

    def test_revisao_local_ou_arvore_nao_sao_commit(self):
        arvore = self.git("rev-parse", "HEAD^{tree}").stdout.strip()
        for sha in ("HEAD", arvore):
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
