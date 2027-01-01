import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_aviso as aviso
from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica.apoio_atualiza_pr import AUTOMATICO, AtualizaLocal

FLUXO = ".github/workflows/agent-spec.yml"
OUTRO = "compartilhado.txt"


class FluxoNaPr(AtualizaLocal):
    def pr_que_muda_fluxo(self, *tambem_na_main):
        self.abrir(1, OUTRO, estado="DIRTY")
        head = self.commit(FLUXO, "fluxo da PR")
        self.enviar("ramo-1")
        self.cliente.prs[1]["head"]["sha"] = head
        for arquivo in (OUTRO, *tambem_na_main):
            base = self.principal(arquivo)
        return head, base

    def resolver(self, head, base, extras=()):
        arvore.git("checkout", "-q", "ramo-1")
        arvore.git("reset", "-q", "--hard", head)
        arvore.preparar_merge(head, base, "junta")
        for arquivo in (OUTRO, *extras):
            Path(arquivo).parent.mkdir(parents=True, exist_ok=True)
            Path(arquivo).write_text("os dois lados\n", encoding="utf-8")
            arvore.git("add", arquivo)
        arvore.git("commit", "-qm", "junta")
        return arvore.git("rev-parse", "HEAD")

    def entregar(self, head, base, novo):
        pasta = Path(self.url).parent / ".git" / f"entrega-{novo}"
        pasta.mkdir()
        arvore.git("bundle", "create", str(pasta / "merge.bundle"), "HEAD", f"^{head}", f"^{base}")
        arvore.git("checkout", "-q", "main")
        with patch.object(pr, "saida") as saida:
            pr.conferir_entrega(pasta, head, base)
        saida.assert_called_once_with(novo=novo)

    def test_pr_que_muda_fluxo_e_conflita_em_outro_arquivo_e_resolvida_e_publicada(self):
        head, base = self.pr_que_muda_fluxo()
        plano = pr.selecionar(self.cliente, 1, AUTOMATICO)
        self.assertEqual(plano["conflito"], "true")
        novo = self.resolver(head, base)
        self.entregar(head, base, novo)
        self.publicar_resolucao(head, base, novo).assert_called_once_with(enviado="true")
        self.assertEqual(self.remoto(1), novo)
        self.assertEqual(arvore.git("show", f"{novo}:{FLUXO}"), "fluxo da PR")

    def test_resolucao_que_altera_github_alem_da_juncao_e_recusada(self):
        head, base = self.pr_que_muda_fluxo()
        for arquivo in (FLUXO, ".github/workflows/novo.yml"):
            with self.subTest(arquivo=arquivo):
                novo = self.resolver(head, base, [arquivo])
                with self.assertRaisesRegex(arvore.Recusa, "idêntica à junção automática"):
                    self.entregar(head, base, novo)

    def test_pr_que_nao_muda_github_exige_a_pasta_da_main(self):
        head = self.abrir(1, OUTRO, estado="DIRTY")
        self.principal(OUTRO)
        base = self.principal(FLUXO)
        novo = self.resolver(head, base)
        arvore.conferir(head, base, novo)
        self.assertFalse(arvore.github_diferente(base, novo))
        with self.assertRaisesRegex(arvore.Recusa, "idêntica"):
            arvore.conferir(head, base, self.resolver(head, base, [FLUXO]))

    def test_arquivo_que_a_main_levou_para_github_nao_entra_com_a_mudanca_da_pr(self):
        texto = "".join(f"linha {numero}\n" for numero in range(20))
        ponto = self.principal("modelo.yml", texto)
        head = self.abrir(1, ponto=ponto, estado="DIRTY")
        head_que_edita = self.commit("modelo.yml", f"{texto}linha da PR")
        arvore.git("checkout", "-q", "main")
        arvore.git("rm", "-q", "modelo.yml")
        base = self.principal(FLUXO, texto)
        arvore.conferir(head, base, arvore.merge_limpo(head, base))
        novo = arvore.merge_limpo(head_que_edita, base)
        self.assertTrue(arvore.github_diferente(base, novo))
        with self.assertRaisesRegex(arvore.Recusa, "a PR não muda .github"):
            arvore.conferir(head_que_edita, base, novo)

    def test_conflito_dentro_de_github_para_com_o_nome_do_arquivo(self):
        head, base = self.pr_que_muda_fluxo(FLUXO)
        motivo = f"conflito dentro de `.github`: `{FLUXO}`"
        with patch("builtins.print") as log:
            self.assertIsNone(pr.selecionar(self.cliente, 1, AUTOMATICO))
        self.assertIn(motivo, log.call_args.args[0])
        self.assertEqual(arvore.prever(head, base), (False, f"`{FLUXO}`"))
        with self.assertRaisesRegex(arvore.Recusa, motivo):
            arvore.conferir(head, base, self.resolver(head, base, [FLUXO]))

    def test_nome_do_arquivo_em_conflito_sai_limpo_no_motivo(self):
        estranho = ".github/workflows/a\n`b`.yml"
        head = self.abrir(1, estranho, estado="DIRTY")
        _, manual = arvore.prever(head, self.principal(estranho))
        self.assertEqual(manual, "`.github/workflows/a__b_.yml`")

    def test_pasta_vizinha_de_github_segue_para_o_agente(self):
        vizinha = ".github-modelos/a.yml"
        head = self.abrir(1, vizinha, estado="DIRTY")
        self.assertEqual(arvore.prever(head, self.principal(vizinha)), (False, False))

    def test_parada_por_conflito_dentro_de_github_nao_volta_depois_de_resolvida(self):
        historico = aviso.historico_paradas
        corpos = (
            historico.da_fabrica("Parada", aviso.motivo_do_aviso(f"`{FLUXO}`")),
            historico.da_fabrica("Liberação", historico.TIROU_O_BLOQUEIO),
        )
        registros = [{"body": corpo, "user": {"login": pr.BOT}} for corpo in corpos]
        self.assertIsNone(aviso.bloqueio_a_devolver(registros))

    def test_pr_parada_pelo_motivo_antigo_volta_ao_caminho_normal(self):
        self.pr_que_muda_fluxo()
        self.cliente.prs[1]["labels"] = [{"name": "agent:blocked"}]
        despachos = []
        self.gh.side_effect = lambda *args: despachos.append(args[-1]) if args[0] == "workflow" else ""
        self.rodada()
        self.assertEqual(despachos, ["pr=1"])
        antigo = "O merge com conflito altera `.github`, que o publicador exige idêntica à principal."
        historico = aviso.historico_paradas
        corpos = (
            historico.da_fabrica("Parada", antigo),
            historico.da_fabrica("Liberação", historico.TIROU_O_BLOQUEIO),
        )
        registros = [{"body": corpo, "user": {"login": pr.BOT}} for corpo in corpos]
        self.assertIsNone(aviso.bloqueio_a_devolver(registros))


if __name__ == "__main__":
    unittest.main()
