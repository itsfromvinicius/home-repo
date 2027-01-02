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

    def test_conflito_dentro_de_github_vai_ao_agente_e_a_resolucao_passa(self):
        head, base = self.pr_que_muda_fluxo(FLUXO)
        self.assertEqual(pr.selecionar(self.cliente, 1, AUTOMATICO)["conflito"], "true")
        novo = self.resolver(head, base, [FLUXO, "scripts/freios/limites.json"])
        self.entregar(head, base, novo)

    def test_parada_por_conflito_dentro_de_github_nao_volta_depois_de_resolvida(self):
        historico = aviso.historico_paradas
        corpos = (
            historico.da_fabrica("Parada", f"{aviso.NO_GITHUB}: `{FLUXO}`."),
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
