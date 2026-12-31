import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_aviso as aviso
from scripts.fabrica import passo
from scripts.fabrica.test_passo import HEAD, GitHub


def marcada(*nomes):
    return {"number": 7, "labels": [{"name": nome} for nome in nomes]}


def edicoes(gh):
    return [chamada.args[2:] for chamada in gh.call_args_list if chamada.args[:2] == ("pr", "edit")]


def alvo_com(gh, *eventos):
    cliente = MagicMock()
    cliente.todas.return_value = [dict(event=evento, label=dict(name=nome)) for evento, nome in eventos]
    return aviso.paradas.Alvo(cliente, 7, "a" * 40, gh)


class Marca(unittest.TestCase):
    def test_rotular_cria_a_etiqueta_antes_de_por(self):
        gh = MagicMock()
        aviso.rotular(gh, 7)
        self.assertEqual(gh.call_args_list[0].args[:3], ("label", "create", "agent:conflito"))
        self.assertEqual(edicoes(gh), [("7", "--add-label", "agent:conflito")])

    def test_falha_marca_e_comenta_salvo_decisao_do_dono(self):
        for nomes, esperado in ((("agent:in-progress",), True), (("needs-a-human",), False)):
            with self.subTest(nomes=nomes), patch.object(aviso.paradas, "comentar") as comentar:
                alvo = alvo_com(MagicMock())
                aviso.marcar_falha(alvo, marcada(*nomes), "recibo")
                adicionadas = [e for e in edicoes(alvo.exigir) if e[1] == "--add-label"]
                self.assertEqual(bool(adicionadas), esperado)
                self.assertEqual(comentar.called, esperado)

    def test_falha_ao_marcar_nao_solta_a_reserva(self):
        gh = MagicMock(side_effect=RuntimeError("o GitHub recusou"))
        alvo = alvo_com(gh)
        with self.assertRaises(RuntimeError):
            aviso.marcar_falha(alvo, marcada("agent:in-progress"), "recibo")
        self.assertEqual(edicoes(gh), [])

    def test_falha_devolve_so_o_bloqueio_que_esta_tentativa_tirou(self):
        tomou, tirou = ("labeled", "agent:in-progress"), ("unlabeled", "agent:blocked")
        casos = (((tomou, tirou), True), ((tomou, tirou, tomou), False), ((tomou,), False), ((), False))
        for eventos, volta in casos:
            with self.subTest(eventos=eventos), patch.object(aviso.paradas, "comentar") as comentar:
                gh = MagicMock()
                aviso.marcar_falha(alvo_com(gh, *eventos), marcada("agent:in-progress"), "recibo")
                postas = [e[2] for e in edicoes(gh) if e[1] == "--add-label"]
                self.assertEqual(postas, ["agent:conflito"] + ["agent:blocked"] * volta)
                self.assertEqual(edicoes(gh)[-1], ("7", "--remove-label", "agent:in-progress"))
                self.assertEqual(comentar.call_args.args[1].libera == "", volta)

    def test_troca_de_outra_etiqueta_nao_muda_quem_tirou_o_bloqueio(self):
        tomou, tirou = ("labeled", "agent:in-progress"), ("unlabeled", "agent:blocked")
        outras = [(evento, nome) for evento in ("labeled", "unlabeled") for nome in ("aaa", "zelo")]
        for outra in outras:
            for eventos, volta in (((tomou, tirou, outra), True), ((tomou, outra), False)):
                with self.subTest(eventos=eventos):
                    self.assertEqual(aviso.estava_bloqueada(alvo_com(MagicMock(), *eventos)), volta)

    def test_etiqueta_vizinha_nao_vale_como_marca_nem_decisao(self):
        for nome in ("agent:blocked", "zelo"):
            with self.subTest(nome=nome), patch.object(aviso.paradas, "comentar") as comentar:
                self.assertIsNone(aviso.resolvido(marcada(nome), {"mergeStateStatus": "CLEAN"}))
                aviso.marcar_falha(alvo_com(MagicMock()), marcada(nome), "recibo")
                comentar.assert_called_once()

    def test_so_solta_a_marca_sem_conflito_confirmado(self):
        casos = (
            (("agent:conflito",), "CLEAN", True),
            (("agent:conflito",), "DIRTY", False),
            (("agent:conflito",), "UNKNOWN", False),
            (("outra",), "CLEAN", False),
        )
        for nomes, estado, sai in casos:
            with self.subTest(nomes=nomes, estado=estado):
                gh, detalhe = MagicMock(), {"mergeStateStatus": estado}
                plano = dict(numero=7, novo=None, manual=aviso.RESOLVIDO) if sai else None
                self.assertEqual(aviso.resolvido(marcada(*nomes), detalhe), plano)
                aviso.desmarcar(gh, marcada(*nomes), detalhe)
                self.assertEqual(edicoes(gh), [("7", "--remove-label", "agent:conflito")] if sai else [])

    def test_so_o_conflito_que_pede_agente_vira_aviso_no_modo_limpas(self):
        for novo, manual, esperado in ((False, False, "limpas"), ("sha", False, False), (False, True, True)):
            with self.subTest(novo=novo, manual=manual):
                self.assertEqual(aviso.sem_agente(dict(novo=novo, manual=manual))["manual"], esperado)

    def test_cada_causa_tem_recibo_e_motivo_proprios(self):
        casos = ((True, "github", "`.github`"), ("limpas", "limpas", "modo `limpas`"))
        for causa, recibo, motivo in casos:
            with self.subTest(causa=causa):
                gh, api = MagicMock(), MagicMock(side_effect=lambda *a: {"login": "p"} if a == ("user",) else [[]])
                aviso.avisar(api, gh, "dono/projeto", dict(numero=7, head="abc", manual=causa))
                corpo = gh.call_args.args[-1]
                self.assertEqual(corpo.splitlines()[0], f"<!-- agent:update-branch {recibo} abc -->")
                self.assertIn(motivo, corpo)
                self.assertIn(f"O que libera: {aviso.FALHA.libera}", corpo)

    def nota_da_falha(self, registrado):
        url = "https://github.com/dono/projeto/actions/runs/1"
        with tempfile.TemporaryDirectory() as pasta, patch.object(aviso.paradas, "comentar") as comentar:
            if registrado is not None:
                Path(pasta, "failure_reason.txt").write_text(registrado, encoding="utf-8")
            with patch.dict(os.environ, OUTPUT_DIR=pasta, RUN_URL=url):
                aviso.marcar_falha(alvo_com(MagicMock()), marcada(), "recibo")
        nota = comentar.call_args.args[1]
        self.assertIn(f"]({url})", nota.acao)
        return nota.motivo

    def test_nota_da_falha_diz_o_motivo_registrado_como_dado(self):
        motivo = self.nota_da_falha("conflito em `a`\n\n<!-- factory:reviewed -->\x07 @alguem")
        self.assertEqual(
            motivo,
            "falha ao atualizar o ramo. Motivo registrado: `conflito em 'a' ‹!-- factory:reviewed --› @alguem`",
        )

    def test_nota_da_falha_limita_o_tamanho_do_motivo(self):
        for tamanho, cortado in ((300, False), (301, True)):
            with self.subTest(tamanho=tamanho):
                motivo = self.nota_da_falha("x" * tamanho)
                self.assertTrue(motivo.endswith("`" + "x" * 300 + "…" * cortado + "`"), motivo)

    def test_nota_da_falha_diz_quando_nao_ha_motivo(self):
        for registrado in (None, " \n "):
            with self.subTest(registrado=registrado):
                self.assertEqual(self.nota_da_falha(registrado), "falha ao atualizar o ramo. Sem motivo registrado")

    def test_nota_da_falha_diz_o_motivo_da_recusa_da_mescla(self):
        with tempfile.TemporaryDirectory() as pasta, patch.dict(os.environ, OUTPUT_DIR=pasta):
            arvore.entregar(f"{arvore.PARADA}binário: `a`.", False)
            self.assertEqual(aviso.causa_registrada(), f"Motivo registrado: `{arvore.PARADA}binário: 'a'.`")
            arvore.entregar("merged cleanly", True)
            self.assertEqual(aviso.causa_registrada(), "Sem motivo registrado")

    def test_nota_da_falha_le_so_o_comeco_do_arquivo(self):
        motivo = self.nota_da_falha(" " * 9_999 + "ab")
        self.assertEqual(motivo, "falha ao atualizar o ramo. Motivo registrado: `a`")

    def test_nota_da_falha_nao_segue_link_no_lugar_do_motivo(self):
        with tempfile.TemporaryDirectory() as pasta:
            alheio = Path(pasta, "alheio.txt")
            alheio.write_text("conteúdo de fora", encoding="utf-8")
            Path(pasta, "failure_reason.txt").symlink_to(alheio)
            with patch.dict(os.environ, OUTPUT_DIR=pasta):
                self.assertEqual(aviso.causa_registrada(), "Sem motivo registrado")

    def test_espera_so_dispensa_a_marca_que_ja_existe(self):
        for nome in ("agent:blocked", "zelo"):
            with self.subTest(nome=nome):
                self.assertEqual(aviso.na_espera(marcada(nome))["manual"], aviso.MARCAR)

    def test_nota_da_falha_nao_publica_segredo(self):
        segredo = "ghp_" + "A1b2C3d4E5" * 4
        motivo = self.nota_da_falha(f"o push falhou com {segredo}")
        self.assertNotIn(segredo, motivo)
        self.assertIn("retido", motivo)

    def test_nota_da_falha_com_outros_caracteres(self):
        inicio, fim = "ghp_" + "A1b2C3d4E5", "A1b2C3d4E5" * 3
        for letra in ("\u200b", "\u00ad", "\x1b", "\x1c", "\ufe0f"):
            with self.subTest(letra=ascii(letra)):
                motivo = self.nota_da_falha(f"o push falhou com {inicio}{letra}{fim}")
                self.assertNotIn(fim, motivo)
                self.assertIn("retido", motivo)

    def test_nota_da_falha_com_palavra_colada(self):
        segredo = "ghp_" + "A1b2C3d4E5" * 4
        motivo = self.nota_da_falha(f"o push falhou com x\u200b{segredo}")
        self.assertNotIn(segredo, motivo)

    def test_so_o_conflito_marcado_e_vivo_segura_o_laco(self):
        casos = (
            (("agent:conflito",), False, "freios.yml", True),
            (("agent:conflito",), None, "freios.yml", True),
            (("agent:conflito",), True, "freios.yml", False),
            (("agent:conflito",), False, "falha", False),
            (("agent:conflito",), False, "agenda", True),
            (("agent:conflito",), False, "synchronize", True),
            (("agent:conflito", "agent:blocked"), False, "freios.yml", False),
            (("agent:conflito", "needs-a-human"), False, "freios.yml", False),
            (("aaa",), False, "freios.yml", False),
            (("zelo",), False, "freios.yml", False),
            ((), True, "sem-escrita", True),
            ((), True, "desligado", True),
        )
        for nomes, mergeavel, acao, segura in casos:
            with self.subTest(nomes=nomes, mergeavel=mergeavel, acao=acao):
                pr = marcada(*nomes) | {"mergeable": mergeavel}
                self.assertEqual(aviso.segura_o_laco(pr, acao), segura)

    def test_outra_etiqueta_nao_vale_como_bloqueio(self):
        with patch.object(aviso.paradas, "comentar") as comentar:
            aviso.marcar_falha(alvo_com(MagicMock()), marcada("aaa"), "recibo")
        self.assertEqual(comentar.call_args.args[1].libera, aviso.FALHA.libera)

    def test_so_a_base_main_entra_no_laco(self):
        for base, fora in (("main", False), ("aaa", True), ("zelo", True)):
            api = GitHub()
            api.pr["base"]["ref"] = base
            with (
                self.subTest(base=base),
                patch.object(passo.entrada, "permissao_por_id", return_value="write"),
                patch.object(passo, "desarmar") as desarmar,
                patch.object(passo, "avaliar") as avaliar,
                patch.object(passo.porteiro, "parada", return_value=False),
            ):
                passo.automatico(api, 12, "freios.yml", HEAD)
                self.assertEqual((desarmar.called, avaliar.called), (fora, not fora))

    def test_bloqueio_devolvido_entra_no_historico(self):
        gh = MagicMock()
        alvo = alvo_com(gh, ("unlabeled", "agent:blocked"))
        with patch.object(aviso.paradas, "comentar"):
            aviso.marcar_falha(alvo, marcada("agent:in-progress"), "recibo")
        textos = [c.args[-1] for c in gh.call_args_list if c.args[:2] == ("pr", "comment")]
        self.assertEqual(len(textos), 1)
        self.assertRegex(textos[0], "Parada · .* · falha ao atualizar o ramo$")

    def test_bloqueio_posto_durante_a_tentativa_pede_o_chief(self):
        with patch.object(aviso.paradas, "comentar") as comentar:
            aviso.marcar_falha(alvo_com(MagicMock()), marcada("agent:blocked"), "recibo")
        self.assertEqual(comentar.call_args.args[1].libera, "")


if __name__ == "__main__":
    unittest.main()
