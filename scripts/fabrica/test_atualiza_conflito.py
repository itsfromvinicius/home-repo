import json
import subprocess
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica.apoio_atualiza_pr import AUTOMATICO, REPO, AtualizaLocal

FLUXO = ".github/workflows/agent-spec.yml"


class Conflito(AtualizaLocal):
    def setUp(self):
        super().setUp()
        self.avisos = []
        self.despachos = []
        self.gh.side_effect = self.github

    def github(self, *args):
        if args[:2] == ("workflow", "run"):
            self.despachos.append(args[-1])
        elif args == ("api", "user"):
            return json.dumps({"login": "publicador"})
        elif args[:3] == ("api", "--paginate", "--slurp"):
            self.assertEqual(args[3], f"repos/{REPO}/issues/1/comments?per_page=100")
            return json.dumps([[], self.avisos])
        elif args[:2] in (("label", "create"), ("pr", "edit")):
            return ""
        else:
            self.assertEqual(args[:4], ("pr", "comment", "1", "--body"))
            if args[4].startswith("<!-- fabrica:historico"):
                return ""
            self.avisos.append({"user": {"login": "publicador"}, "body": args[4]})

    def alterar(self, arquivo, texto):
        arvore.git("checkout", "-q", "ramo-1")
        head = self.commit(arquivo, texto)
        self.enviar("ramo-1")
        self.cliente.prs[1]["head"]["sha"] = head
        return head

    def conflito(self):
        self.abrir(1, "compartilhado.txt", estado="DIRTY")
        head = self.alterar(FLUXO, "novo fluxo")
        self.principal("compartilhado.txt")
        self.principal(FLUXO)
        return head

    def test_um_aviso_por_head_sem_despachar_nem_chamar_agente(self):
        head = self.conflito()
        self.assertEqual(self.rodada(), [])
        self.principal("outro.txt")
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.despachos, [])
        self.assertIsNone(pr.selecionar(self.cliente, 1, AUTOMATICO))
        self.assertEqual(len(self.avisos), 1)
        for trecho in (head, ".github", "chief"):
            self.assertIn(trecho, self.avisos[0]["body"])
        novo = self.alterar(FLUXO, "outra versão")
        self.rodada()
        self.assertEqual(len(self.avisos), 2)
        self.assertIn(novo, self.avisos[1]["body"])
        self.assertEqual(self.despachos, [])
        self.assertEqual(self.remoto(1), novo)

    def test_head_sem_o_fluxo_volta_a_despachar_o_conflito_comum(self):
        self.conflito()
        self.rodada()
        arvore.git("checkout", "-q", "ramo-1")
        arvore.git("rm", FLUXO)
        self.alterar("outro.txt", "sem o fluxo")
        self.rodada()
        self.assertEqual(self.despachos, ["pr=1"])
        self.assertEqual(len(self.avisos), 1)

    def test_comentario_copiado_nao_silencia_o_publicador(self):
        self.conflito()
        self.rodada()
        marca = self.avisos[0]["body"]
        for conta in ("outra-pessoa", "terceira-pessoa"):
            with self.subTest(conta=conta):
                self.avisos = [{"user": {"login": conta}, "body": marca}]
                self.rodada()
                self.assertEqual(len(self.avisos), 2)
                self.assertEqual(self.avisos[1]["user"]["login"], "publicador")
                self.assertEqual(self.despachos, [])

    def test_head_que_ja_contem_a_principal_nao_pede_atualizacao(self):
        base = self.principal()
        head = self.abrir(1, ponto=base)
        self.assertEqual(arvore.prever(head, base), (None, False))
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        self.gh.assert_not_called()

    def test_falha_anterior_do_agente_nao_esconde_o_aviso(self):
        head = self.conflito()
        self.cliente.prs[1]["falhou"] = (head, self.cliente.principal())
        self.rodada()
        self.assertEqual(len(self.avisos), 1)
        self.assertEqual(self.despachos, [])

    def test_aviso_nao_segue_se_o_head_mudou_entre_as_etapas(self):
        self.conflito()
        fila = pr.preparar(self.cliente)
        self.alterar("novo.txt", "outra versão")
        self.assertEqual(pr.aplicar(self.cliente, fila, "token"), [])
        self.gh.assert_not_called()

    def test_erro_ao_comparar_arvore_nao_vira_conflito_despachavel(self):
        self.conflito()
        erro = subprocess.CalledProcessError(128, "git merge-tree")
        with patch.object(arvore, "juncao_automatica", side_effect=erro), patch("builtins.print") as log:
            self.assertEqual(self.rodada(), [])
        self.assertIn("::warning::#1", str(log.call_args))
        self.gh.assert_not_called()

    def test_git_inconclusivo_nao_autoriza_despacho(self):
        self.conflito()
        valida = arvore.git("rev-parse", "HEAD^{tree}") + "\n"
        for primeiro, segundo in ((128, valida), (-9, valida), (1, "sem árvore\n")):
            respostas = [subprocess.CompletedProcess([], primeiro), subprocess.CompletedProcess([], 1, segundo)]
            with patch.object(arvore, "rodar", side_effect=respostas), self.assertRaises(arvore.Recusa):
                arvore.prever(self.cliente.prs[1]["head"]["sha"], self.raiz)
        self.gh.assert_not_called()

    def test_conflito_no_proprio_fluxo_tambem_exige_o_chief(self):
        self.abrir(1, FLUXO, estado="DIRTY")
        self.principal(FLUXO)
        self.rodada()
        self.assertEqual(self.despachos, [])
        self.assertEqual(len(self.avisos), 1)

    def test_github_so_da_main_nao_impede_resolver_conflito_comum(self):
        self.abrir(1, "compartilhado.txt", estado="DIRTY")
        self.principal("compartilhado.txt")
        self.principal(FLUXO)
        self.rodada()
        self.assertEqual(self.despachos, ["pr=1"])
        self.assertEqual(self.avisos, [])

    def test_merge_limpo_traz_fluxo_da_main_e_continua_publicavel(self):
        head = self.abrir(1, estado="DIRTY")
        base = self.principal(FLUXO)
        self.assertEqual(len(self.rodada()), 1)
        self.assertEqual(self.pais(1), [head, base])
        self.gh.assert_not_called()

    def test_merge_limpo_de_pr_que_muda_fluxo_e_publicado(self):
        head = self.abrir(1, FLUXO, estado="DIRTY")
        base = self.principal()
        self.assertEqual(len(self.rodada()), 1)
        self.assertEqual(self.pais(1), [head, base])
        self.gh.assert_not_called()

    def test_conflito_que_o_git_nao_liga_a_arquivo_nenhum_nao_e_publicado(self):
        for nome in "abcd":
            ponto = self.principal(f"pasta/{nome}", f"{nome} na pasta\n" * 9)
        head = self.abrir(1, "pasta/novo.txt", ponto=ponto, estado="DIRTY")
        arvore.git("checkout", "-q", "main")
        for nome, destino in zip("abcd", "xxyy", strict=True):
            self.principal(f"{destino}/{nome}", f"{nome} na pasta\n" * 9)
            arvore.git("rm", "-q", f"pasta/{nome}")
        base = self.principal()
        self.assertEqual(arvore.juncao_automatica(head, base)[2], [])
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        self.assertEqual(self.despachos, ["pr=1"])

    def test_erro_ao_ler_comentarios_nao_despacha_nem_inventa_recibo(self):
        self.conflito()
        fila = pr.preparar(self.cliente)
        pr.despachar_conflitos(self.cliente, fila)
        self.gh.side_effect = subprocess.CalledProcessError(1, "gh")
        with patch("builtins.print") as log:
            self.assertEqual(pr.aplicar(self.cliente, fila, "token"), [])
        self.assertIn("::warning::#1", str(log.call_args))
        self.assertEqual(self.despachos, [])
        self.assertEqual(self.avisos, [])


class Marcacao(AtualizaLocal):
    def setUp(self):
        super().setUp()
        self.avisos = []
        self.gh.side_effect = self.github

    def github(self, *args):
        if args == ("api", "user"):
            return json.dumps({"login": "publicador"})
        if args[0] == "api":
            return json.dumps([self.avisos])
        if args[:2] == ("pr", "comment") and args[-1].startswith("<!-- agent:update-branch"):
            self.avisos.append({"user": {"login": "publicador"}, "body": args[-1]})
        elif args[:2] == ("pr", "edit"):
            item = self.cliente.prs[int(args[2])]
            nomes = pr.etiquetas(item)
            nomes = nomes | {args[4]} if args[3] == "--add-label" else nomes - {args[4]}
            item["labels"] = [{"name": nome} for nome in sorted(nomes)]
        return ""

    def modo_limpas(self):
        fila = pr.preparar(self.cliente, conflitos=False)
        pr.despachar_conflitos(self.cliente, fila)
        self.assertEqual(pr.aplicar(self.cliente, fila, "credencial-sintetica"), [])

    def test_conflito_sem_agente_fica_bloqueado_com_o_motivo(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY")
        self.principal("compartilhado.txt")
        self.modo_limpas()
        self.modo_limpas()
        self.assertEqual(pr.etiquetas(self.cliente.prs[1]), {"agent:blocked"})
        self.assertEqual(len(self.avisos), 1)
        for trecho in (head, "limpas", "chief"):
            self.assertIn(trecho, self.avisos[0]["body"])
        self.assertEqual(self.remoto(1), head)

    def test_conflito_em_github_tambem_marca_a_pr(self):
        self.abrir(1, FLUXO, estado="DIRTY")
        self.principal(FLUXO)
        self.rodada()
        self.assertEqual(pr.etiquetas(self.cliente.prs[1]), {"agent:blocked"})

    def test_marca_sai_so_quando_o_github_confirma_que_nao_ha_conflito(self):
        self.abrir(1, estado="UNKNOWN", etiquetas=("agent:update-branch",))
        self.principal()
        for estado, restam in (("UNKNOWN", {"agent:update-branch"}), ("BLOCKED", set())):
            with self.subTest(estado=estado):
                self.cliente.prs[1]["estado"] = estado
                self.rodada()
                self.assertEqual(pr.etiquetas(self.cliente.prs[1]), restam)

    def test_marca_fica_se_o_conflito_volta_antes_de_retirar(self):
        self.abrir(1, estado="CLEAN", etiquetas=("agent:update-branch",))
        self.principal()
        fila = pr.preparar(self.cliente)
        self.cliente.prs[1]["estado"] = "DIRTY"
        pr.despachar_conflitos(self.cliente, fila)
        pr.aplicar(self.cliente, fila, "credencial-sintetica")
        self.assertEqual(pr.etiquetas(self.cliente.prs[1]), {"agent:update-branch"})
