import copy
import subprocess
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica import estado, historico_paradas
from scripts.fabrica.apoio_atualiza_pr import AUTOMATICO, AtualizaLocal


class ConflitoComClean(AtualizaLocal):
    def test_clean_so_despacha_conflito_real_e_pr_pronta_sem_trava(self):
        casos = (
            (1, "compartilhado.txt", {}),
            (2, "outro.txt", {}),
            (3, "compartilhado.txt", {"draft": True}),
            (4, "compartilhado.txt", {"etiquetas": ("do-not-merge",)}),
            (5, "compartilhado.txt", {"etiquetas": ("agent:chief",)}),
        )
        for numero, arquivo, opcoes in casos:
            head = self.abrir(numero, arquivo, estado="DIRTY", **opcoes)
            self.cliente.prs[numero]["clean"] = head
        self.principal("compartilhado.txt")
        self.assertEqual(self.rodada(), [])
        pedidos = [chamada.args[-1] for chamada in self.gh.call_args_list]
        self.assertEqual(pedidos, ["--force", "agent:update-branch", "pr=1"])
        self.assertEqual(pr.selecionar(self.cliente, 1, AUTOMATICO)["conflito"], "true")
        self.cliente.prs[1]["estado"] = "BEHIND"
        self.assertIsNone(pr.selecionar(self.cliente, 1, AUTOMATICO))
        for numero in (2, 3, 4, 5):
            with self.subTest(numero=numero):
                self.assertIsNone(pr.selecionar(self.cliente, numero, AUTOMATICO))

    def test_publica_conflito_clean_e_pede_revisao_so_no_novo_head(self):
        head, base, novo = self.preparar_resolucao()
        item = self.cliente.prs[1]
        item["clean"] = head
        item["draft"] = True
        self.publicar_resolucao(head, base, novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)
        item["draft"] = False
        self.assertEqual(
            [chamada.kwargs for chamada in self.publicar_resolucao(head, base, novo).call_args_list],
            [{"enviado": "true"}],
        )
        self.assertEqual(self.remoto(1), novo)
        item["head"]["sha"] = novo
        item["draft"] = True
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_not_called()
        item["draft"] = False
        item["clean"] = novo
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_not_called()
        item["clean"] = head
        item["labels"] = [{"name": "do-not-merge"}]
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_not_called()
        item["labels"] = []
        item["arquivos"] = ["docs/leia.md"]
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_called_once_with("pr", "edit", "1", "--add-label", "agent:review")
        self.gh.reset_mock()
        item["arquivos"] = ["scripts/logins.py"]
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_called_once_with("pr", "edit", "1", "--add-label", "agent:review")

    def test_bloqueio_que_esperava_pessoa_volta_no_lugar_da_revisao(self):
        head = self.abrir(1, etiquetas=(estado.ATIVA,))
        hora = "2026-12-31T19:30:00Z"
        historico = [("Parada", "a revisão pede o chief"), ("Liberação", historico_paradas.TIROU_O_BLOQUEIO)]
        comentarios = [
            {"body": f"{historico_paradas.MARCA}\n{acao} · {hora} · Fábrica · {motivo}", "author_association": "OWNER"}
            for acao, motivo in historico
        ]
        github = pr.GitHub(self.cliente.repo, "main")
        for lidos, etiqueta in (
            (comentarios, estado.BLOQUEIO),
            (comentarios[:1], "agent:review"),
            ([], "agent:review"),
        ):
            self.gh.reset_mock()
            with self.subTest(lidos=len(lidos)), patch.object(pr, "api", return_value=[lidos[:1], lidos[1:]]):
                with patch.object(self.cliente, "bloqueio_anterior", github.bloqueio_anterior):
                    pr.pedir_revisao(self.cliente, 1, "ramo-1", head)
                postas = [um.args[-1] for um in self.gh.call_args_list if "--add-label" in um.args]
                self.assertEqual([etiqueta], postas)

    def test_publicacao_unknown_usa_prova_de_conflito_do_git(self):
        head, base, novo = self.preparar_resolucao()
        self.cliente.prs[1].update(clean=head, estado="UNKNOWN")
        saida = self.publicar_resolucao(head, base, novo)
        self.assertEqual(self.remoto(1), novo)
        self.assertEqual([chamada.kwargs for chamada in saida.call_args_list], [{"enviado": "true"}])

    def test_publicacao_nao_ignora_estado_conhecido_que_nao_e_dirty(self):
        head, base, novo = self.preparar_resolucao()
        self.cliente.prs[1].update(clean=head, estado="BEHIND")
        self.publicar_resolucao(head, base, novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)

    def test_publicacao_unknown_nao_invalida_clean_sem_conflito(self):
        head = self.abrir(1, estado="UNKNOWN")
        base = self.principal()
        self.cliente.prs[1]["clean"] = head
        self.publicar_resolucao(head, base, arvore.merge_limpo(head, base)).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)

    def test_pedido_rele_head_acabamento_e_erro_transitorio(self):
        velho = self.abrir(1)
        item = self.cliente.prs[1]
        novo = "a" * 40

        def avancar(_):
            if item["head"]["sha"] == velho:
                item["head"]["sha"] = novo
                item["labels"] = [{"name": "agent:in-progress"}]
            elif item["labels"]:
                self.assertEqual(self.gh.call_count, 1)
                item["labels"] = []

        self.gh.side_effect = [subprocess.CalledProcessError(1, "gh"), ""]
        with patch.object(pr, "sleep", side_effect=avancar, create=True):
            pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.assertEqual(
            [c.args for c in self.gh.call_args_list], [("pr", "edit", "1", "--add-label", "agent:review")] * 2
        )

    def test_pedido_esgotado_falha_sem_etiquetar_head_antigo(self):
        self.abrir(1)
        with (
            patch.object(pr, "sleep", create=True),
            self.assertRaisesRegex(arvore.Recusa, "não foi possível pedir revisão"),
        ):
            pr.pedir_revisao(self.cliente, 1, "ramo-1", "a" * 40)
        self.gh.assert_not_called()

    def test_falha_persistente_de_etiqueta_nao_e_sucesso(self):
        head = self.abrir(1)
        self.gh.side_effect = subprocess.CalledProcessError(1, "gh")
        with (
            patch.object(pr, "sleep", create=True),
            self.assertRaisesRegex(arvore.Recusa, "não foi possível pedir revisão"),
        ):
            pr.pedir_revisao(self.cliente, 1, "ramo-1", head)
        self.assertEqual(4, self.gh.call_count)

    def test_resposta_perdida_do_pedido_so_repete_se_o_github_nao_aceitou(self):
        casos = (
            ("aceitou", 1, True, False, 1, False),
            ("falhou antes de aceitar", 2, False, False, 2, False),
            ("aceitou e o head trocou", 3, True, True, 1, False),
            ("falhou antes de aceitar e o head trocou", 4, False, True, 1, True),
        )
        ler = self.cliente.ler
        for nome, numero, aceita, troca, pedidos, recusa in casos:
            with self.subTest(nome):
                head = self.abrir(numero)
                self.gh.reset_mock()
                self.gh.side_effect = self.perder_primeira_resposta(numero, aceita, troca)
                with (
                    patch.object(self.cliente, "ler", side_effect=lambda n: copy.deepcopy(ler(n))),
                    patch.object(pr, "sleep"),
                ):
                    self.pedir_e_conferir(numero, head, pedidos, recusa)
                    self.pedir_e_conferir(numero, head, pedidos, recusa)

    def pedir_e_conferir(self, numero, head, pedidos, recusa):
        pedido = (self.cliente, numero, f"ramo-{numero}", head)
        if recusa:
            with self.assertRaisesRegex(arvore.Recusa, "não foi possível pedir revisão"):
                pr.pedir_revisao(*pedido)
        else:
            pr.pedir_revisao(*pedido)
        chamada = ("pr", "edit", str(numero), "--add-label", "agent:review")
        self.assertEqual([c.args for c in self.gh.call_args_list], [chamada] * pedidos)

    def perder_primeira_resposta(self, numero, aceita, troca):
        item = self.cliente.prs[numero]

        def gh(*_):
            primeira = self.gh.call_count == 1
            if aceita or not primeira:
                item["labels"] = [{"name": "agent:review"}]
            if primeira:
                if troca:
                    item["head"]["sha"] = "a" * 40
                raise subprocess.CalledProcessError(1, "gh")

        return gh

    def test_aviso_da_falha_nao_marca_outro_head_e_preserva_travas(self):
        head = self.abrir(1)
        item = self.cliente.prs[1]
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", "a" * 40)
        self.gh.assert_not_called()
        item["labels"] = [{"name": "needs-a-human"}]
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", head)
        self.gh.assert_not_called()
        item["labels"] = []
        item["head"]["sha"] = "a" * 40
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", head)
        self.assertEqual(self.gh.call_args.args[:4], ("pr", "comment", "1", "--body"))
        self.assertIn(head, self.gh.call_args.args[-1])
        self.assertEqual(1, self.gh.call_count)
        self.gh.reset_mock()
        item["head"]["sha"] = head
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", head)
        self.assertEqual(self.gh.call_args_list[0].args, ("pr", "edit", "1", "--add-label", "agent:blocked"))
        self.assertEqual(3, self.gh.call_count)
        self.assertIn("revisão não solicitada", self.gh.call_args_list[1].args[-1])
        self.assertIn("não conseguiu pedir revisão", self.gh.call_args.args[-1])

    def test_verificador_nao_libera_push_clean_com_dirty_desatualizado(self):
        head = self.abrir(1, estado="DIRTY")
        base = self.principal()
        self.cliente.prs[1]["clean"] = head
        novo = arvore.merge_limpo(head, base)
        self.publicar_resolucao(head, base, novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)
