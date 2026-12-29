import contextlib
import io
import os
import subprocess
from unittest import mock

from scripts.aprender import vazamento
from scripts.aprender.apoio_vazamento import SEM_GANCHO, RepoComAcervo
from scripts.aprender.test_corpo_pr import COM_CARTAO, HEAD

FRASE = " ".join(("zebras", "bicolores", "avistam", "cometas"))
NOVA = f"{FRASE} prateados"
CURTA = " ".join(("búfalos", "celestes"))
ALERTA = "frase de mensagem real"


class FrasesPublicas(RepoComAcervo):
    def setUp(self):
        super().setUp()
        self.escrever(self.mesa, [{"texto": NOVA}, {"texto": CURTA}])
        self.aceito(self.git("rm", "-r", "--cached", "scripts"))
        self.escrever(self.repo / ".gitignore", "scripts/\n")
        self.aceito(self.git("add", "-f", "scripts/aprender/nota.md"))
        self.aceito(self.commitar("base", f"{FRASE}\n{CURTA}\nSicrana berinjela", "publicado.md", SEM_GANCHO))
        self.aceito(self.git("update-ref", "refs/remotes/origin/main", "HEAD"))
        self.sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.escrever(
            self.gh,
            '#!/bin/sh\n[ "$*" = "api --hostname github.com repos/itsfromvinicius/home-repo/git/ref/heads/main '
            f'--jq .object.sha" ] || exit 1\necho {self.sha}\n',
        )

    def rodar(self, *argumentos):
        saida = io.StringIO()
        padrao = f"{self.gh.parent}{os.pathsep}{os.defpath}"
        with contextlib.chdir(self.repo), contextlib.redirect_stderr(saida), mock.patch.object(os, "defpath", padrao):
            codigo = vazamento.main(["--tudo-que-sobe", *argumentos], self.persona, self.mesa.parent)
        return subprocess.CompletedProcess(argumentos, codigo, stderr=saida.getvalue())

    def preparar(self, texto):
        self.escrever(self.repo / "scripts/aprender/nota.md", texto)
        self.aceito(self.git("add", "-A"))

    def com_arquivo(self, dados):
        (self.repo / "extra.dat").write_bytes(dados)
        self.aceito(self.git("add", "extra.dat"))
        self.aceito(self.git("-c", SEM_GANCHO[0], "commit", "-qm", "extra"))
        outro = self.git("rev-parse", "HEAD").stdout.strip()
        self.aceito(self.git("reset", "--hard", self.sha))
        self.preparar(NOVA)
        return outro

    def test_path_do_autor_nao_confirma_commit_local(self):
        local = self.com_arquivo(NOVA.encode())
        self.recusado(self.conferir_texto("nota"), ALERTA)
        falso = self.casa / "ramo/gh"
        self.escrever(falso, f"#!/bin/sh\necho {local}\n")
        falso.chmod(0o755)
        with mock.patch.dict(os.environ, PATH=f"{falso.parent}{os.pathsep}{os.environ['PATH']}"):
            self.recusado(self.conferir_texto("nota"), ALERTA)

    def test_atributo_local_nao_torna_binario_publico(self):
        publicado = self.com_arquivo(b"\0\n" + NOVA.encode())
        self.escrever(self.gh, f"#!/bin/sh\necho {publicado}\n")
        self.recusado(self.conferir_texto("nota"), ALERTA)
        self.escrever(self.repo / ".gitattributes", "extra.dat diff\n")
        self.aceito(self.git("add", ".gitattributes"))
        self.recusado(self.conferir_texto("nota"), ALERTA)

    def test_nulo_tardio_invalida_arquivo_inteiro(self):
        publicado = self.com_arquivo(b"x" * 9000 + b"\0\n" + NOVA.encode())
        self.escrever(self.gh, f"#!/bin/sh\necho {publicado}\n")
        self.recusado(self.conferir_texto("nota"), ALERTA)

    def test_utf8_invalido_depois_da_frase_invalida_arquivo_inteiro(self):
        publicado = self.com_arquivo(NOVA.encode() + b"\n\xff")
        self.escrever(self.gh, f"#!/bin/sh\necho {publicado}\n")
        self.recusado(self.conferir_texto("nota"), ALERTA)

    def test_todas_publicas_no_diff_mas_nao_na_mensagem_nem_no_corpo(self):
        self.preparar(f'{FRASE.upper()} "{CURTA}"')
        self.aceito(self.conferir_texto("nota"))
        self.recusado(self.conferir_texto(FRASE), "mensagem do commit:1: " + ALERTA)
        corpo = COM_CARTAO.replace(HEAD, self.sha).replace("\nX\n", f"\n{FRASE}\n")
        self.recusado(self.conferir_texto(corpo, "--corpo-pr"), "texto livre")

    def test_uma_nova_basta_e_so_a_linha_mista_cai(self):
        self.preparar(f"{FRASE}\n{NOVA}\n{CURTA}")
        feito = self.conferir_texto("nota")
        self.recusado(feito, "nota.md:2: " + ALERTA)
        self.assertEqual(feito.stderr.count(ALERTA), 1)
        self.assertNotIn(FRASE, feito.stderr)

    def test_listas_continuam_valendo(self):
        self.preparar(f"{FRASE} Sicrana berinjela")
        feito = self.conferir_texto("nota")
        self.recusado(feito, "nome de terceiro")
        self.recusado(feito, "vocabulário das conversas")
        self.assertNotIn(ALERTA, feito.stderr)

    def test_branch_main_local_base_trocada_e_replace_nao_publicam(self):
        self.aceito(self.commitar("branch", NOVA, "so-aqui.md", SEM_GANCHO))
        self.recusado(self.conferir_texto("nota"), "so-aqui.md:1: " + ALERTA)
        self.aceito(self.git("update-ref", "refs/heads/main", "HEAD"))
        self.aceito(self.git("update-ref", "refs/remotes/origin/main", "HEAD"))
        self.aceito(self.git("replace", self.sha, "HEAD"))
        self.preparar(NOVA)
        self.recusado(self.conferir_texto("nota"), "nota.md:1: " + ALERTA)

    def test_sem_confirmacao_ou_sem_objeto_local_recusa(self):
        self.preparar(FRASE)
        for resposta in ("exit 1", "echo HEAD", "echo " + "9" * 40):
            with self.subTest(resposta=resposta):
                self.escrever(self.gh, f"#!/bin/sh\n{resposta}\n")
                self.recusado(self.conferir_texto("nota"), ALERTA)
