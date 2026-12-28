import contextlib
import io
import json
import os
import sys
from unittest import mock

from scripts.test_crew import CrewCase
from scripts.test_crew_frota import Repasse

SHA = "b" * 40


class Ditado(CrewCase):
    def setUp(self):
        super().setUp()
        self.m = self.crew.module("crew_mesclar")
        self.m.ler = mock.Mock(return_value=dict(state="OPEN", isDraft=True, headRefOid=SHA, mergeStateStatus="DRAFT"))
        self.m.gh = mock.Mock(return_value=mock.Mock(returncode=0))
        self.abertas = mock.Mock(return_value=[[dict(number=688)], [dict(number=668)]])
        self.crew.module("crew_prs").gh_json = self.abertas
        self.crew.module("crew_avise").vigiar = lambda: {}

    def cli(self, *args, trava=None):
        out = io.StringIO()
        out.reconfigure = lambda **_: None
        with mock.patch.object(sys, "argv", ["crew.py", *args]), contextlib.redirect_stdout(out):
            if trava:
                with self.assertRaises(SystemExit) as fim:
                    self.crew.main()
                self.assertEqual(fim.exception.code, 1)
            else:
                self.crew.main()
        resultado = json.loads(out.getvalue())
        if trava:
            self.assertEqual(resultado["step"], "ditado")
            self.assertIn(trava, resultado["error"])
            self.assertNotIn("%s", resultado["error"])
            self.assertIn("efeito em uma linha", resultado["error"])
            self.assertIn("novo sim", resultado["error"])
        else:
            self.assertTrue(resultado["ok"])
        return resultado

    def mesclar(self, dito, trava=None, sha=SHA):
        return self.cli("mesclar", "org/repo#688", sha, "--ditado", dito, trava=trava)

    def test_668_nao_vira_688_nem_se_as_duas_estiverem_abertas(self):
        self.mesclar("668", "668")
        self.mesclar("120", "688")
        self.mesclar("688", "668")
        self.mesclar("sim", "668")
        self.abertas.assert_called_with(
            None, "api", "--paginate", "--slurp", "repos/org/repo/pulls?state=open&per_page=100"
        )
        self.m.gh.assert_not_called()
        self.assertEqual(self.m.pedidos(), [])
        self.assertEqual(self.mesclar("novo-sim")["pr"], "org/repo#688")
        self.assertEqual(self.m.gh.call_count, 1)
        self.assertEqual(len(self.m.pedidos()), 1)

    def test_troca_de_duas_posicoes_mas_nao_qualquer_par_de_diferencas(self):
        for vizinha in [868, 886, 689, 588]:
            self.abertas.return_value = [[dict(number=vizinha)]]
            self.mesclar("688", str(vizinha))
        self.abertas.return_value = [[dict(number=n) for n in (688, 6890, 98, 986, 637, 978, 867)]]
        for dito in ("sim", "688"):
            self.assertEqual(self.mesclar(dito)["head"], SHA)

    def test_inverte_trava_mesmo_sem_numero_e_novo_sim_nao_dispensa_sha(self):
        self.mesclar("inverte", "anterior")
        self.mesclar("talvez", "talvez")
        self.abertas.assert_not_called()
        self.assertEqual(self.m.pedidos(), [])
        with self.assertRaisesRegex(self.crew.Fail, "SHA inteiro"):
            self.m.comando(mock.Mock(alvo="org/repo#688", sha="ab", cancelar=False, ditado="novo-sim"))

    def decisao(self, numero, tipo="publicar", status="open", efeito="Publicar o catálogo"):
        self.crew.log_decision(
            dict(id="D%d" % numero, tipo=tipo, status=status, efeito=efeito, question="Libera?", worker="chief")
        )

    def test_publicacao_bloqueia_antes_de_gravar_ou_entregar(self):
        self.decisao(688)
        self.decisao(668, "merge")
        self.cli("answer", "d688", "sim", "--ditado", "D668", trava="668")
        self.cli("answer", "D688", "sim", "--ditado", "sim", trava="668")
        self.assertEqual(self.crew.decisions()["D688"]["status"], "open")
        self.cli("answer", "D688", "sim", "--ditado", "novo-sim")
        self.assertEqual(self.crew.decisions()["D688"]["answer"], "sim")

    def test_resposta_direta_tambem_confronta_o_numero_com_a_decisao(self):
        self.decisao(688, "merge")
        self.cli("answer", "D688", "sim, d668.", trava="668")
        self.cli("answer", "D688", "Sim, D688!")
        self.decisao(500, efeito="Publicar #500 e #432")
        self.cli("answer", "D500", "sim", trava="Mais de um alvo")
        self.cli("answer", "D500", "Manter catálogo de meteoritos em rascunho")

    def test_reentregar_o_mesmo_sim_nao_pede_confirmacao_outra_vez(self):
        self.decisao(688)
        self.decisao(668)
        resposta = mock.Mock(id="D688", answer="sim", ditado="sim")
        conversa = self.crew.module("crew_conversa")
        with self.assertRaisesRegex(self.crew.Fail, "668"):
            conversa.answer(resposta)
        self.crew.log_decision(dict(id="D688", status="answered", entrega="voltou", answer="sim"))
        self.assertTrue(conversa.answer(resposta)["ok"])
        self.assertEqual(self.crew.decisions()["D688"]["entrega"], "feita")

    def test_numero_de_publicacao_nao_se_confunde_com_o_da_decisao(self):
        self.decisao(40, efeito="Publicar o catálogo #688")
        self.decisao(19, efeito="Publicar o anúncio #668")
        self.cli("answer", "D40", "Sim, #668!", trava="688")
        self.cli("answer", "D40", "sim", "--ditado", "668", trava="688")
        self.cli("answer", "D40", "sim", "--ditado", "688", trava="668")
        self.decisao(19, status="answered", efeito="Publicar o anúncio #668")
        self.cli("answer", "D40", "sim", "--ditado", "688")

    def test_sem_vizinha_aberta_passa_de_primeira_e_inversao_para_qualquer_ordem(self):
        self.decisao(688)
        self.decisao(668, status="answered")
        self.decisao(638, status="suspensa")
        self.decisao(689, "gasto")
        self.cli("answer", "D688", "sim", "--ditado", "sim")
        self.cli("answer", "D689", "sim", "--ditado", "inverte", trava="anterior")
        self.assertEqual(self.crew.decisions()["D689"]["status"], "open")


class DitadoNaVps(Repasse):
    def espelhar(self, *pedidos):
        with self.na_vps():
            os.makedirs(self.frota.pasta("pc"), exist_ok=True)
            self.frota.receber_pedidos(
                "pc",
                [
                    dict(
                        id=ident,
                        worker="pc-job",
                        repo="Test",
                        question="Enviar amostra?",
                        tipo="publicar",
                        efeito=efeito,
                        opcoes=[dict(nome="Expor", aprova=True), dict(nome="Arquivar", nada=True)],
                        para="dono",
                        status="open",
                    )
                    for ident, efeito in pedidos
                ],
            )
            return self.crew.decisions()

    def test_numero_divergente_para_na_vps_e_novo_sim_chega_ao_pc(self):
        espelho = self.espelhar(("D7", "Enviar amostra #688"), ("D8", "Expor amostra #668"))
        self.assertEqual((espelho["D1"]["tipo"], espelho["D1"]["efeito"]), ("publicar", "Enviar amostra #688"))
        self.assertTrue(espelho["D1"]["opcoes"][1]["nada"])
        for dito in ("668", "688"):
            with self.assertRaisesRegex(self.crew.Fail, "668"):
                self.na_vps_rodar("answer", id="D1", answer="sim", ditado=dito)
        self.assertEqual(self.enviados, [])
        with self.na_vps():
            self.assertEqual(self.crew.decisions()["D1"]["status"], "open")
        self.na_vps_rodar("answer", id="D1", answer="sim", ditado="novo-sim")
        local = self.analisar(self.enviados[-1][1])
        self.assertEqual((local.id, local.answer, local.ditado), ("D7", "sim", "novo-sim"))
        self.crew.log_decision(dict(espelho["D1"], id="D7", worker="chief"))
        self.crew.log_decision(dict(espelho["D2"], id="D8", worker="chief"))
        self.assertTrue(self.crew.cmd_answer(local)["ok"])

    def conferir_sim_implicito(self, texto, esperado):
        espelho = self.espelhar(("D7", "Expor amostra #1"))
        self.na_vps_rodar("answer", id="D1", answer=texto)
        local = self.analisar(self.enviados[-1][1])
        self.crew.log_decision(dict(espelho["D1"], id="D7", worker="chief"))
        self.assertTrue(self.crew.cmd_answer(local)["ok"])
        self.assertEqual(self.crew.decisions()["D7"]["answer"], texto)
        self.assertEqual((local.id, local.ditado), ("D7", esperado))

    def test_sim_implicito_traduz_a_decisao_sem_mudar_o_texto(self):
        self.conferir_sim_implicito("Sim, D1!", "D7")

    def test_sim_implicito_nao_traduz_objeto_com_o_mesmo_numero_da_decisao(self):
        self.conferir_sim_implicito("Sim, #1!", None)

    def test_numero_da_decisao_vai_traduzido_mas_o_do_objeto_nao(self):
        self.espelhar(("D7", "Amostra de basalto"), ("D8", "Enviar amostra #411"))
        self.na_vps_rodar("answer", id="D2", answer="sim", ditado="411")
        self.na_vps_rodar("answer", id="D1", answer="sim", ditado="D1")
        self.assertEqual([self.analisar(argv).ditado for _, argv in self.enviados], ["411", "D7"])
