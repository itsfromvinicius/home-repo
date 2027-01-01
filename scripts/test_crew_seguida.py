import argparse
import json
import os
import types
import unittest
from unittest import mock

from scripts.test_crew_decisoes import PAGINA, DecisoesCase, ha

PR = "dono/projeto#12"
LINK = "https://github.com/dono/projeto/pull/12"
MERGE = "a" * 40


class SeguidaCase(DecisoesCase):
    def setUp(self):
        super().setUp()
        self.s = self.crew.module("crew_seguida")
        self.pr = dict(state="OPEN", mergeCommit=None)
        self.leituras = []
        self.crew.module("crew_mesclar").gh = self.gh

    def gh(self, ficha, acao, *opcoes, **_):
        self.leituras.append((ficha["slug"], ficha["numero"]))
        falhou = self.pr is None
        return types.SimpleNamespace(
            returncode=int(falhou), stdout="" if falhou else json.dumps(self.pr), stderr="sem rede"
        )

    def mesclada(self):
        self.pr = dict(state="MERGED", mergeCommit=dict(oid=MERGE))

    def seguir(self, ident, pr=PR, opcao=None):
        parser = argparse.ArgumentParser()
        parser.add_argument("id", nargs="?")
        parser.add_argument("--servir", action="store_true")
        self.d.argumentos_do_comando(parser)
        args = [ident, "--seguida"] + (["--pr", pr] if pr else []) + (["--opcao", opcao] if opcao else [])
        return self.d.comando(parser.parse_args(args))

    def registro(self, ident):
        return self.crew.decisions()[ident].get("seguida")

    def aviso(self, ident, **pedido):
        self.responder(ident, **pedido)
        self.passar(ident)
        return self.told_chief()[-1]


class Registro(SeguidaCase):
    def test_guarda_a_opcao_recomendada_a_pr_e_o_commit_de_merge(self):
        ident = self.perguntar()
        self.mesclada()
        self.seguir(ident)
        self.assertEqual(self.registro(ident), dict(opcao="Sim", pr=LINK, merge=MERGE))
        self.assertEqual(self.crew.decisions()[ident]["status"], "open")
        self.assertEqual(self.leituras, [("dono/projeto", 12)])

    def test_aceita_o_link_da_pr_outra_opcao_e_pergunta_sem_slide(self):
        ident = self.perguntar()
        self.seguir(ident, pr=LINK, opcao="Não")
        self.assertEqual(self.registro(ident), dict(opcao="Não", pr=LINK, merge=None))
        solta = self.ask("faço?", para="dono")["id"]
        self.seguir(solta)
        self.assertEqual(self.registro(solta)["opcao"], self.d.RECOMENDADO)

    def test_pagina_sem_opcoes_guarda_a_recomendacao_ou_a_versao_dita(self):
        self.sessao()
        sem_opcoes = dict.fromkeys(("opcoes", "recomendada", "motivo", "se_errar", "visual"))
        ident = self.perguntar(pagina=PAGINA, **sem_opcoes)
        for pedida, guardada in ((None, self.crew.decisions()[ident]["recommend"]), ("Versão B", "Versão B")):
            with self.subTest(pedida=pedida):
                try:
                    self.seguir(ident, opcao=pedida)
                except self.crew.Fail as e:
                    self.fail(e.error)
                self.assertEqual(self.registro(ident)["opcao"], guardada)

    def test_pagina_com_opcoes_continua_recusando_nome_que_nao_existe(self):
        self.sessao()
        ident = self.perguntar(pagina=PAGINA)
        with self.assertRaisesRegex(self.crew.Fail, "não existe"):
            self.seguir(ident, opcao="Talvez")

    def test_o_commit_entra_quando_a_pr_e_mesclada_depois(self):
        ident = self.perguntar()
        self.seguir(ident)
        self.d.rodada()
        self.assertIsNone(self.registro(ident)["merge"])
        self.mesclada()
        self.d.rodada()
        self.assertIsNone(self.registro(ident)["merge"])
        self.s.LIDAS.clear()
        self.d.rodada()
        self.assertEqual(self.registro(ident)["merge"], MERGE)

    def test_o_github_lento_nao_atrasa_a_resposta_do_dono(self):
        seguidas = [self.perguntar(), self.perguntar("outra?")]
        for ident in seguidas:
            self.seguir(ident)
        comum = self.perguntar("e esta?")
        self.responder(comum, opcao="Sim")
        self.leituras.clear()
        ordem = []
        self.s.ler_pr = lambda link: ordem.append("gh")
        self.d.ao_chief = lambda *_: ordem.append("chief")
        self.passar(comum)
        self.assertEqual(ordem, ["chief", "gh"])
        self.d.rodada()
        self.d.rodada()
        self.assertEqual(ordem, ["chief", "gh", "gh"])

    def test_trocar_a_pr_registrada_le_a_nova_sem_esperar(self):
        ident = self.perguntar()
        self.seguir(ident)
        self.d.rodada()
        self.seguir(ident, pr="dono/projeto#13")
        self.leituras.clear()
        self.d.rodada()
        self.assertEqual(self.leituras, [("dono/projeto", 13)])

    def test_pr_fechada_so_para_de_ser_lida_depois_da_resposta(self):
        ident = self.perguntar()
        self.seguir(ident)
        self.pr = dict(state="CLOSED", mergeCommit=None)
        relogio = [0]
        self.s.time = types.SimpleNamespace(monotonic=lambda: relogio[0])

        def lidas_em(*instantes):
            self.leituras.clear()
            for relogio[0] in instantes:
                self.d.rodada()
            return len(self.leituras)

        self.assertEqual(lidas_em(0, 299, 300), 2)
        self.responder(ident, opcao="Não")
        self.assertEqual(lidas_em(600, 900, 1200), 1)

    def test_recusa_o_que_nao_se_segue_sem_resposta(self):
        aprovacao = self.perguntar(
            "publico?",
            tipo="publicar",
            efeito="o post",
            opcoes=[dict(nome="Sim", aprova=True), dict(nome="Não", nada=True)],
        )
        respondida = self.perguntar()
        self.responder(respondida, opcao="Sim")
        aberta = self.perguntar("outra?")
        casos = [
            (aprovacao, {}, "aprovação"),
            (respondida, {}, "já foi respondida"),
            (aberta, dict(opcao="Talvez"), "não existe"),
            (aberta, dict(pr=None), "--pr"),
            (aberta, dict(pr="12"), "--pr"),
            (None, {}, "diga qual"),
        ]
        for ident, extra, erro in casos:
            with self.subTest(erro=erro), self.assertRaisesRegex(self.crew.Fail, erro):
                self.seguir(ident or "", **extra)
        self.assertEqual([self.registro(i) for i in (aprovacao, respondida, aberta)], [None] * 3)


class Resposta(SeguidaCase):
    def seguida(self, mesclada=True):
        ident = self.perguntar()
        if mesclada:
            self.mesclada()
        self.seguir(ident)
        return ident

    def test_resposta_diferente_localiza_a_entrega_e_deixa_escolher(self):
        aviso = self.aviso(self.seguida(), opcao="Não")
        for trecho in ("DIFERENTE", "«Sim»", LINK, MERGE, "git revert -m 1 " + MERGE, "trocar"):
            self.assertIn(trecho, aviso)

    def test_sem_merge_registrado_o_aviso_le_a_pr_na_hora(self):
        ident = self.seguida(mesclada=False)
        self.mesclada()
        self.assertIn(MERGE, self.aviso(ident, opcao="Não"))
        self.assertEqual(self.registro(ident)["merge"], MERGE)

    def test_pr_ainda_aberta_se_refaz_no_ramo(self):
        aviso = self.aviso(self.seguida(mesclada=False), opcao="Não")
        self.assertIn("ainda sem merge", aviso)
        self.assertNotIn("git revert", aviso)

    def test_commit_de_ensaio_de_pr_aberta_nao_vira_merge(self):
        ident = self.seguida(mesclada=False)
        self.pr = dict(state="OPEN", mergeCommit=dict(oid=MERGE))
        self.assertNotIn(MERGE, self.aviso(ident, opcao="Não"))
        self.assertIsNone(self.registro(ident)["merge"])

    def test_pr_fechada_sem_merge_nao_pede_reversao(self):
        ident = self.seguida(mesclada=False)
        self.pr = dict(state="CLOSED", mergeCommit=None)
        aviso = self.aviso(ident, opcao="Não")
        self.assertIn("fechada sem merge", aviso)
        self.assertNotIn("git revert", aviso)

    def test_marcar_varias_e_resposta_diferente(self):
        ident = self.seguida()
        self.leituras.clear()
        aviso = self.aviso(ident, marcadas=["Sim", "Não"])
        self.assertIn("DIFERENTE", aviso)
        self.assertIn(MERGE, aviso)
        self.assertEqual(self.leituras, [])

    def test_github_mudo_nao_afirma_que_falta_o_merge(self):
        ident = self.seguida(mesclada=False)
        self.pr = None
        aviso = self.aviso(ident, opcao="Não")
        self.assertIn("não consegui ler a PR", aviso)
        self.assertIn(LINK, aviso)
        self.assertNotIn("ainda sem merge", aviso)

    def test_a_mesma_opcao_nao_pede_troca_e_texto_solto_pede_conferencia(self):
        igual = self.aviso(self.seguida(), opcao="Sim")
        self.assertIn("nada a trocar", igual)
        self.assertNotIn("git revert", igual)
        com_texto = self.aviso(self.seguida(), opcao="Sim", texto="mas em azul")
        self.assertIn("acrescentou", com_texto)
        self.assertNotIn("nada a trocar", com_texto)
        com_imagem = self.aviso(self.seguida(), opcao="Sim", imagens=["/tmp/foto.png"])
        self.assertIn("acrescentou", com_imagem)
        self.assertNotIn("nada a trocar", com_imagem)
        solto = self.aviso(self.seguida(), texto="prefiro outra coisa")
        self.assertIn("confira se diverge", solto)
        self.assertIn(MERGE, solto)

    def test_decisao_comum_nao_ganha_recado_de_entrega(self):
        aviso = self.aviso(self.perguntar(), opcao="Não")
        self.assertNotIn("seguida", aviso)
        self.assertEqual(self.leituras, [])

    def test_resposta_anotada_pelo_chief_devolve_a_entrega(self):
        ident = self.seguida()
        volta = self.crew.cmd_answer(types.SimpleNamespace(id=ident, answer="não"))
        self.assertIn(MERGE, volta["seguida"])
        comum = self.perguntar()
        self.assertNotIn("seguida", self.crew.cmd_answer(types.SimpleNamespace(id=comum, answer="não")))


class OutraMaquina(SeguidaCase):
    def test_answer_repassado_tambem_devolve_a_entrega(self):
        frota = self.crew.module("crew_frota")
        frota.maquina_do_pedido = lambda _: ("pc", "D7")
        frota.repassar = lambda *_: dict(ok=True, note=None)
        ident, comum = self.perguntar(), self.perguntar("outra?")
        self.mesclada()
        self.seguir(ident)
        volta = frota.responder(types.SimpleNamespace(id=ident, answer="não"))
        self.assertIn(MERGE, volta.get("seguida", ""))
        self.assertEqual(volta["na_maquina"], "D7")
        self.assertNotIn("seguida", frota.responder(types.SimpleNamespace(id=comum, answer="não")))

    def test_recusa_registro_que_ficaria_so_na_outra_maquina(self):
        ident = self.perguntar()
        with mock.patch.dict(os.environ, CREW_CHIEF_EM="vps"):
            try:
                self.seguir(ident)
            except self.crew.Fail as e:
                self.assertIn("máquina do chief", e.error)
        self.assertIsNone(self.registro(ident))


class Espera(SeguidaCase):
    def test_nao_sei_avisa_o_chief_da_pr_ja_seguida(self):
        ident, comum = self.perguntar(), self.perguntar("outra?")
        self.seguir(ident)
        for d in (ident, comum):
            self.pular(d, "nao-sei")
            self.mudar(d, nao_sei_at=ha(31))
        self.d.rodada()
        avisos = {d: next(a for a in self.told_chief() if d + " saiu da lista" in a) for d in (ident, comum)}
        self.assertIn(LINK, avisos[ident])
        self.assertNotIn("seguida", avisos[comum])

    def test_continua_na_lista_depois_que_o_worker_fecha_e_envelhece(self):
        ident, comum = self.perguntar(), self.perguntar("outra?")
        self.seguir(ident)
        self.crew.module("crew_prazos")
        for d in (ident, comum):
            self.mudar(d, at=ha(8 * 86400))
        self.assertEqual(self.faltam(), [ident])

    def test_nao_prende_o_fechamento_do_worker(self):
        prazos, meta = self.crew.module("crew_prazos"), self.crew.read_meta("t-job")
        ident = self.perguntar()
        with self.assertRaisesRegex(self.crew.Fail, ident):
            prazos.recusar_fechar(meta)
        self.seguir(ident)
        prazos.recusar_fechar(meta)


if __name__ == "__main__":
    unittest.main()
