import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr

REPO = "dono/projeto"
AGORA = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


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

    def ja_falhou(self, numero, head, base):
        return self.prs[numero].get("falhou") == (head, base)

    def clean_registrado(self, item):
        return item.get("clean") == item["head"]["sha"]


class AtualizaTest(unittest.TestCase):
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

    def commit(self, arquivo, texto):
        caminho = Path(arquivo)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto + "\n", encoding="utf-8")
        arvore.git("add", arquivo)
        arvore.git("commit", "-qm", arquivo)
        return arvore.git("rev-parse", "HEAD")

    def enviar(self, ramo):
        arvore.git("push", self.url, f"HEAD:refs/heads/{ramo}")

    def abrir(self, numero, arquivo="pr.txt", *, ponto=None, **campos):
        origem = campos.pop("origem", REPO)
        estado = campos.pop("estado", "BEHIND")
        etiquetas = campos.pop("etiquetas", ())
        ramo = f"ramo-{numero}"
        arvore.git("checkout", "-qB", ramo, ponto or self.raiz)
        head = self.commit(arquivo, f"PR {numero}")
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

    def principal(self, arquivo="principal.txt"):
        arvore.git("checkout", "-q", "main")
        base = self.commit(arquivo, "main andou")
        self.enviar("main")
        return base

    def rodada(self):
        return pr.aplicar(self.cliente, pr.preparar(self.cliente, AGORA), "credencial-sintetica")

    def remoto(self, numero):
        return arvore.remoto(self.url, f"ramo-{numero}")

    def pais(self, numero):
        return arvore.git("show", "-s", "--format=%P", self.remoto(numero)).split()

    def test_main_andou_e_o_teto_adia_a_quarta_pr(self):
        heads = [self.abrir(n) for n in range(1, 5)]
        base = self.principal()
        self.assertEqual(len(self.rodada()), 3)
        for n in range(1, 4):
            self.assertEqual(self.pais(n), [heads[n - 1], base])
        self.assertEqual(self.remoto(4), heads[3])
        self.gh.assert_not_called()

    def test_conflito_somente_etiqueta_a_pr_que_ficou_intacta(self):
        limpa = self.abrir(1)
        conflito = self.abrir(2, "compartilhado.txt", estado="DIRTY", etiquetas=("agent:blocked",))
        base = self.principal("compartilhado.txt")
        self.rodada()
        self.assertEqual(self.pais(1), [limpa, base])
        self.assertEqual(self.remoto(2), conflito)
        self.gh.assert_called_once_with("pr", "edit", "2", "--add-label", pr.ROTULO)

    def test_etiqueta_autorizada_seleciona_so_uma(self):
        self.abrir(1, etiquetas=(pr.ROTULO,))
        self.abrir(2, etiquetas=(pr.ROTULO,))
        self.principal()
        with patch.object(pr, "saida"):
            self.assertEqual(pr.selecionar(self.cliente, 1, ("mantenedor", True))["numero"], 1)
            with self.assertRaises(arvore.Recusa):
                pr.selecionar(self.cliente, 2, ("estranho", True))
        self.gh.assert_not_called()

    def test_fork_pronta_e_ocupada_nao_andam(self):
        fork = self.abrir(1, origem="outro/projeto")
        pronta = self.abrir(2, estado="CLEAN")
        ocupada = self.abrir(3, etiquetas=("agent:review",))
        self.principal()
        self.assertEqual(self.rodada(), [])
        self.assertEqual([self.remoto(n) for n in range(1, 4)], [fork, pronta, ocupada])

    def test_clean_registrado_bloqueia_push_mesmo_com_estado_behind(self):
        head = self.abrir(1)
        self.principal()
        self.cliente.prs[1]["clean"] = head
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 1, ("mantenedor", False)))

    def test_needs_a_human_persiste_quando_a_main_avanca(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY", etiquetas=("needs-a-human", "agent:blocked"))
        anterior = self.principal("compartilhado.txt")
        self.cliente.prs[1]["falhou"] = (head, anterior)
        self.principal("mais-novo.txt")
        self.assertEqual(self.rodada(), [])
        self.gh.assert_not_called()
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 1, ("mantenedor", False)))

    def test_publicador_recusa_pr_fechada_depois_da_selecao(self):
        head = self.abrir(1)
        base = self.principal()
        with patch.object(pr, "saida") as saida, patch.dict(os.environ, FACTORY_PAT="sintetica", PR_NUMBER="1"):
            selecao = pr.selecionar(self.cliente, 1, ("mantenedor", False))
            self.assertIsNotNone(selecao)
            novo = arvore.merge_limpo(head, base)
            item = self.cliente.prs[1]
            item["state"] = "closed"
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(adiado="true")
            saida.reset_mock()
            item.update(state="open", labels=[{"name": "agent:in-progress"}, {"name": "do-not-merge"}])
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(adiado="true")
            self.assertEqual(self.remoto(1), head)
            saida.reset_mock()
            item["labels"].pop()
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(enviado="true")
            self.assertEqual(self.remoto(1), novo)

    def test_rodada_rele_clean_antes_de_enviar_um_merge_ja_preparado(self):
        head = self.abrir(1)
        self.principal()
        fila = pr.preparar(self.cliente, AGORA)
        self.assertEqual(len(fila), 1)
        self.cliente.prs[1]["clean"] = head
        self.assertEqual(pr.aplicar(self.cliente, fila, "sintetica"), [])
        self.assertEqual(self.remoto(1), head)

    def test_registro_clean_exige_head_exato_e_revisor_independente(self):
        head = self.abrir(1)
        item = self.cliente.prs[1] | {"user": {"login": "autor-sintetico"}}
        registro = "Veredito: CLEAN\nHead: {}\nAutor: autor-sintetico\nRevisor: revisora-sintetica\nRisco: BAIXA"
        cliente = pr.GitHub(REPO, "main")
        for associado, sha, esperado in (("OWNER", head, True), ("OWNER", self.raiz, False), ("NONE", head, False)):
            comentario = {"author_association": associado, "body": registro.format(sha)}
            with (
                self.subTest(associado=associado, sha=sha),
                patch.object(pr, "api", side_effect=[[[comentario]], [[]]]),
            ):
                self.assertEqual(cliente.clean_registrado(item), esperado)

    def test_listagem_falha_alto(self):
        falha = subprocess.CalledProcessError(1, ["gh", "api"])
        with patch.object(self.cliente, "listar", side_effect=falha), self.assertRaises(subprocess.CalledProcessError):
            self.rodada()

    def test_em_dia_nao_mexe(self):
        base = self.principal()
        head = self.abrir(1, ponto=base)
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        self.gh.assert_not_called()

    def test_push_recusado_nao_trava_o_seguinte(self):
        recusada = self.abrir(1)
        aceita = self.abrir(2)
        base = self.principal()
        hook = Path(self.url) / "hooks" / "update"
        hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/ramo-1 ]\n', encoding="utf-8")
        hook.chmod(0o700)
        self.assertEqual(len(self.rodada()), 1)
        self.assertEqual(self.remoto(1), recusada)
        self.assertEqual(self.pais(2), [aceita, base])

    def test_head_andou_entre_leitura_e_push_mesmo_com_fast_forward_possivel(self):
        head = self.abrir(1)
        base = self.principal()
        novo = arvore.merge_limpo(head, base)
        arvore.git("push", self.url, f"{novo}:refs/heads/ramo-1")
        with self.assertRaises(arvore.RamoAndou):
            arvore.empurrar((self.url, "ramo-1"), head, novo, "credencial-sintetica")

    def test_push_trava_o_sha_anunciado_depois_da_primeira_leitura(self):
        head = self.abrir(1)
        base = self.principal()
        novo = arvore.merge_limpo(head, base)
        arvore.git("--git-dir", self.url, "update-ref", "refs/heads/ramo-1", base, head)
        with patch.object(arvore, "remoto", return_value=head), self.assertRaises(arvore.Recusa):
            arvore.empurrar((self.url, "ramo-1"), head, novo, "credencial-sintetica")
        self.assertEqual(self.remoto(1), base)

    def test_entrega_transporta_merge_resolvido_e_recusa_trabalho_pendente(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        arvore.git("checkout", "-q", "ramo-1")
        self.assertEqual(arvore.rodar("merge", "--no-edit", base).returncode, 1)
        with self.assertRaisesRegex(arvore.Recusa, "andamento"):
            arvore.conferir_pasta(head, base)
        novo = self.commit("compartilhado.txt", "PR 1\nmain andou")
        arvore.conferir_pasta(head, base)
        pasta = Path("entrega").absolute()
        pasta.mkdir()
        arvore.git("bundle", "create", str(pasta / "merge.bundle"), "HEAD", f"^{head}", f"^{base}")
        with patch.object(pr, "saida") as saida:
            pr.conferir_entrega(pasta, head, base)
        saida.assert_called_once_with(novo=novo)
        with self.assertRaisesRegex(arvore.Recusa, "fora do commit"):
            arvore.conferir_pasta(head, base)

    def test_modo_limpas_nunca_chama_o_agente(self):
        limpa = self.abrir(1)
        conflito = self.abrir(2, "compartilhado.txt", estado="DIRTY", etiquetas=(pr.ROTULO,))
        base = self.principal("compartilhado.txt")
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 2, ("mantenedor", True), False))
        self.cliente.prs[2]["labels"] = []
        fila = pr.preparar(self.cliente, AGORA, conflitos=False)
        enviados = pr.aplicar(self.cliente, fila, "credencial-sintetica")
        self.assertEqual([plano["numero"] for plano in enviados], [1])
        self.assertEqual(self.pais(1), [limpa, base])
        self.assertEqual(self.remoto(2), conflito)
        self.gh.assert_not_called()

    def test_verificador_recusa_workflow_marcador_e_commit_extra(self):
        head = self.abrir(1, ".github/workflows/teste.yml")
        base = self.principal()
        with self.assertRaisesRegex(arvore.Recusa, "idêntica"):
            arvore.conferir(head, base, arvore.merge_limpo(head, base))
        head = self.abrir(2)
        with self.assertRaisesRegex(arvore.Recusa, "único merge"):
            arvore.conferir(head, base, head)
        head = self.abrir(3, ponto=base)
        head = self.commit("pr.txt", "<<<<<<< HEAD\n=======\n>>>>>>> main")
        base = self.principal("outra.txt")
        with self.assertRaisesRegex(arvore.Recusa, "marcadores"):
            arvore.conferir(head, base, arvore.merge_limpo(head, base))

    def test_em_trabalho_e_par_ja_tentado_ficam_para_depois(self):
        recente = self.abrir(1)
        conflito = self.abrir(2, "compartilhado.txt", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        self.cliente.prs[1]["quando"] = "2026-12-28T11:31:00+00:00"
        self.cliente.prs[2]["falhou"] = (conflito, base)
        self.assertEqual(self.rodada(), [])
        self.assertEqual([self.remoto(1), self.remoto(2)], [recente, conflito])
        self.gh.assert_not_called()
