import unittest
from unittest import mock

from scripts.fabrica import entrada, escolha_do_passo as e, paradas, passo, travas
from scripts.freios.github_api import registro_datado

HEAD, VELHO = "b" * 40, "a" * 40
AVISO = paradas.Aviso("motivo do aviso", "chief", "agir")


def registro(veredito="CLEAN", head=HEAD, pessoa="não", commit=None):
    texto = (
        f"Veredito: {veredito}\nHead: {head}\nAutor: agent-implement\nRevisor: agent-review (execução 1)\n"
        f"Risco: BAIXA\nExige pessoa: {pessoa}\nAchados: 0"
    )
    assinado = {"body": texto, "author_association": "OWNER", "submitted_at": "2027-01-01T00:00:00Z"}
    return registro_datado(dict(assinado, commit_id=commit or head))


def dados(*registros, arquivos=("docs/x.md",), corpo="- **Door:** two-way\n"):
    return {"head": HEAD, "registros": list(registros), "autor": "dono", "corpo": corpo, "arquivos": list(arquivos)}


class Decidir(unittest.TestCase):
    def pedido(self, lidos, acao="avaliar"):
        return e.decidir({}, lidos, acao)

    def test_cada_estado_do_parecer(self):
        self.assertEqual(self.pedido(dados(registro()), "falha"), "agent:blocked")
        self.assertEqual(self.pedido(dados()), "agent:review")
        self.assertEqual(self.pedido(dados(registro(head=VELHO))), "agent:review")
        self.assertEqual(self.pedido(dados(registro())), "mesclar")
        self.assertEqual(self.pedido(dados(registro("FINDINGS"))), "agent:implement")
        for desconhecido in ("ABERTO", "OUTRO"):
            self.assertEqual(self.pedido(dados(registro(desconhecido))), "agent:blocked")

    def test_achado_gravado_em_outro_commit_nao_vai_ao_conserto(self):
        for commit in (VELHO, "c" * 40):
            with self.subTest(commit=commit):
                self.assertEqual(self.pedido(dados(registro("FINDINGS", commit=commit))), "agent:blocked")

    def test_veto_vira_aviso_ao_chief(self):
        aviso = self.pedido(dados(registro(pessoa="sim")))
        self.assertEqual((aviso.quem, aviso.acao), ("chief", "Confira o veto e regularize o registro deste commit."))
        self.assertTrue(aviso.motivo.startswith("Exige pessoa: sim"))

    def test_caso_grave_sem_prova_pede_o_teste_salvo_em_fluxo(self):
        self.assertEqual(self.pedido(dados(registro(), arquivos=["scripts/logins.py"])), "agent:implement")
        com_fluxo = dados(registro(), arquivos=[".github/workflows/x.yml"])
        with mock.patch.dict("os.environ", {"FLUXOS_ABERTOS": ""}):
            self.assertEqual(self.pedido(com_fluxo).acao, travas.REGISTRAR_PROVA)
        with mock.patch.dict("os.environ", {"FLUXOS_ABERTOS": "sim"}):
            self.assertEqual(self.pedido(com_fluxo), "agent:implement")

    def test_motivo_do_desarme(self):
        self.assertEqual(e.motivo_do_desarme(AVISO), "motivo do aviso")
        self.assertEqual(e.motivo_do_desarme(travas.Bloqueio("travado")), "travado")
        self.assertEqual(e.motivo_do_desarme("agent:review"), "falta uma trava neste head")
        self.assertIsNone(e.motivo_do_desarme("mesclar"))


class Escolher(unittest.TestCase):
    def setUp(self):
        self.teto = self.enterContext(mock.patch.object(entrada, "teto_da_pr", return_value=None))
        self.reposta = mock.Mock(return_value=None)

    def escolher(self, pedido, acao="avaliar", segunda=False):
        return e.escolher("cliente", "pr", passo.Decisao(pedido, {}, acao, segunda), self.reposta)

    def test_bloqueio_avisa_na_retomada_e_para_no_resto(self):
        travado = travas.Bloqueio("travado")
        self.assertEqual(self.escolher(travado, "retomar"), e.Escolha(e.AVISAR, "travado", False))
        for acao in ("avaliar", "synchronize"):
            self.assertEqual(self.escolher(travado, acao), e.Escolha(e.PARAR, "travado", True))

    def test_decididos_sem_consultar_o_teto(self):
        self.assertEqual(self.escolher(AVISO, "falha"), e.Escolha(e.COMENTAR, AVISO))
        self.assertEqual(self.escolher("agent:review", "falha"), e.Escolha(e.PARAR, "a execução falhou"))
        motivo = "o veredito deste commit não vale como achado a consertar"
        self.assertEqual(self.escolher("agent:blocked"), e.Escolha(e.PARAR, motivo, True))
        self.assertEqual(self.escolher("mesclar"), e.Escolha(e.PUBLICAR, "mesclar"))
        self.teto.assert_not_called()

    def test_teto(self):
        self.teto.return_value = entrada.REPETIDA
        self.assertEqual(self.escolher("agent:review"), e.Escolha(e.AVISAR, entrada.REPETIDA))
        self.teto.assert_called_with("cliente", "pr", "agent:review", None)
        for motivo in ("acabou", "teto de rodadas"):
            self.teto.return_value = motivo
            self.assertEqual(self.escolher("agent:implement", segunda=True), e.Escolha(e.PARAR, motivo, True))
        self.teto.assert_called_with("cliente", "pr", "agent:implement", "")

    def test_reposicao_so_barra_a_revisao(self):
        self.assertEqual(self.escolher("agent:review"), e.Escolha(e.PUBLICAR, "agent:review"))
        self.reposta.return_value = {"body": "x"}
        motivo = "já houve tentativa de repor a revisão neste commit"
        self.assertEqual(self.escolher("agent:review"), e.Escolha(e.AVISAR, motivo))
        for outro in ("agent:implement", "mesclar"):
            self.assertEqual(self.escolher(outro), e.Escolha(e.PUBLICAR, outro))


if __name__ == "__main__":
    unittest.main()
