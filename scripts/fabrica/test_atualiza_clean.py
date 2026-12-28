from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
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
        self.assertEqual([chamada.args[-1] for chamada in self.gh.call_args_list], ["pr=1"])
        self.assertEqual(pr.selecionar(self.cliente, 1, AUTOMATICO)["conflito"], "true")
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
            [{"enviado": "true"}, {"revisar": "true"}],
        )
        self.assertEqual(self.remoto(1), novo)
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_not_called()
        item["head"]["sha"] = novo
        item["labels"] = [{"name": "do-not-merge"}]
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_not_called()
        item["labels"] = []
        pr.pedir_revisao(self.cliente, 1, "ramo-1", novo)
        self.gh.assert_called_once_with("pr", "edit", "1", "--add-label", "agent:review")

    def test_verificador_nao_libera_push_clean_com_dirty_desatualizado(self):
        head = self.abrir(1, estado="DIRTY")
        base = self.principal()
        self.cliente.prs[1]["clean"] = head
        novo = arvore.merge_limpo(head, base)
        self.publicar_resolucao(head, base, novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)
