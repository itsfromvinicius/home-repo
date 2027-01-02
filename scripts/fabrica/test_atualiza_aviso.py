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
        aviso.rotular(gh, marcada())
        self.assertEqual(gh.call_args_list[0].args[:3], ("label", "create", "agent:update-branch"))
        self.assertEqual(edicoes(gh), [("7", "--add-label", "agent:update-branch")])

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
        with self.assertRaises(RuntimeError):
            aviso.marcar_falha(alvo_com(gh), marcada("agent:in-progress"), "recibo")
        self.assertNotIn("--remove-label", [edicao[1] for edicao in edicoes(gh)])

    def test_falha_troca_resolvendo_por_bloqueio_com_motivo(self):
        gh = MagicMock()
        with patch.object(aviso.paradas, "comentar") as comentar:
            aviso.marcar_falha(alvo_com(gh), marcada("agent:update-branch", "agent:in-progress"), "recibo")
        esperado = [("--add-label", "agent:blocked"), ("--remove-label", "agent:in-progress")]
        esperado.append(("--remove-label", "agent:update-branch"))
        self.assertEqual([edicao[1:] for edicao in edicoes(gh)], esperado)
        comentar.assert_called_once()

    def test_so_solta_a_marca_sem_conflito_confirmado(self):
        casos = (
            (("agent:update-branch",), "CLEAN", True),
            (("agent:update-branch",), "DIRTY", False),
            (("agent:update-branch",), "UNKNOWN", False),
            (("outra",), "CLEAN", False),
            (("zelo",), "CLEAN", False),
        )
        for nomes, estado, sai in casos:
            with self.subTest(nomes=nomes, estado=estado):
                gh, detalhe = MagicMock(), {"mergeStateStatus": estado}
                plano = dict(numero=7, novo=None, manual=aviso.RESOLVIDO) if sai else None
                self.assertEqual(aviso.resolvido(marcada(*nomes), detalhe), plano)
                cliente = MagicMock(ler=MagicMock(return_value=(marcada(*nomes), detalhe)))
                cliente.bloqueio_anterior.return_value = None
                aviso.so_etiqueta(gh, cliente, dict(numero=7, manual=aviso.RESOLVIDO))
                self.assertEqual(edicoes(gh), [("7", "--remove-label", "agent:update-branch")] if sai else [])

    def test_conflito_que_sumiu_sozinho_devolve_o_bloqueio(self):
        gh = MagicMock()
        cliente = MagicMock(ler=MagicMock(return_value=(marcada(aviso.ROTULO), {"mergeStateStatus": "CLEAN"})))
        cliente.bloqueio_anterior.return_value = "a revisão pede o chief"
        aviso.so_etiqueta(gh, cliente, dict(numero=7, manual=aviso.RESOLVIDO))
        esperado = [("7", "--add-label", "agent:blocked"), ("7", "--remove-label", aviso.ROTULO)]
        self.assertEqual(edicoes(gh), esperado)

    def test_pede_a_atualizacao_uma_vez_so(self):
        for nomes, pede in (((), True), (("agent:update-branch",), False)):
            with self.subTest(nomes=nomes):
                gh = MagicMock()
                cliente = MagicMock(ler=MagicMock(return_value=(marcada(*nomes), {})))
                aviso.so_etiqueta(gh, cliente, dict(numero=7, manual=aviso.PEDIR))
                self.assertEqual(edicoes(gh), [("7", "--add-label", "agent:update-branch")] if pede else [])

    def test_so_o_conflito_que_pede_agente_vira_aviso_no_modo_limpas(self):
        for novo, manual, esperado in ((False, False, "limpas"), ("sha", False, False), (False, "`a`", "`a`")):
            with self.subTest(novo=novo, manual=manual):
                self.assertEqual(aviso.sem_agente(dict(novo=novo, manual=manual))["manual"], esperado)

    def test_cada_causa_tem_recibo_e_motivo_proprios(self):
        casos = (("`.github/a.yml`", "dentro-de-github", "`.github/a.yml`"), ("limpas", "limpas", "modo `limpas`"))
        for causa, recibo, motivo in casos:
            with self.subTest(causa=causa):
                gh, api = MagicMock(), MagicMock(side_effect=lambda *a: {"login": "p"} if a == ("user",) else [[]])
                cliente = MagicMock(repo="dono/projeto", ler=MagicMock(return_value=(marcada(), {})))
                aviso.avisar(api, cliente, gh, dict(numero=7, head="abc", manual=causa))
                self.assertIn(("7", "--add-label", "agent:blocked"), edicoes(gh))
                corpo = gh.call_args.args[-1]
                self.assertEqual(corpo.splitlines()[0], f"<!-- agent:update-branch {recibo} abc -->")
                self.assertIn(motivo, corpo)
                self.assertIn(f"O que libera: {aviso.FALHA.libera}", corpo)

    def test_recibo_do_motivo_antigo_nao_cala_o_aviso_com_o_arquivo(self):
        antigo = {"user": {"login": "p"}, "body": "<!-- agent:update-branch github abc -->\nmotivo antigo"}
        gh, api = MagicMock(), MagicMock(side_effect=lambda *a: {"login": "p"} if a == ("user",) else [[antigo]])
        cliente = MagicMock(repo="dono/projeto", ler=MagicMock(return_value=(marcada(), {})))
        aviso.avisar(api, cliente, gh, dict(numero=7, head="abc", manual="`.github/a.yml`"))
        self.assertIn("`.github/a.yml`", str(gh.call_args))

    def nota_da_falha(self, registrado, arquivo="failure_reason.txt"):
        url = "https://github.com/dono/projeto/actions/runs/1"
        with tempfile.TemporaryDirectory() as pasta, patch.object(aviso.paradas, "comentar") as comentar:
            if registrado is not None:
                Path(pasta, arquivo).write_text(registrado, encoding="utf-8")
            with patch.dict(os.environ, OUTPUT_DIR=pasta, RUN_URL=url):
                aviso.marcar_falha(alvo_com(MagicMock()), marcada(), "recibo")
        nota = comentar.call_args.args[1]
        self.assertIn(f"]({url})", nota.acao)
        return nota.motivo

    def nota_da_recusa(self, texto):
        return self.nota_da_falha(texto, "comment.md")

    def test_cada_recusa_conhecida_vira_a_sua_frase(self):
        exemplos = (
            "git commit-tree falhou",
            "git merge-base não confirmou a relação entre os commits",
            "git merge-tree não informou a árvore do conflito",
            "git merge-tree falhou sem produzir conflito",
            "git merge falhou sem informar conflito",
            "o resultado não é um único merge do head com a principal",
            "o merge deixou marcadores de conflito nas linhas da PR",
            "o merge ainda está em andamento",
            "o agente deixou mudanças fora do commit",
            "arquivo `zzz` barrado pela regra: dentro de `.git/`",
            "o conflito em `zzz`, `yyy` só é resolvido no modo tudo",
            "o ramo andou antes do merge",
        )
        self.assertEqual(len(exemplos), len(aviso.RECUSAS))
        for exemplo, (_, frase) in zip(exemplos, aviso.RECUSAS):
            with self.subTest(exemplo=exemplo):
                motivo = self.nota_da_recusa(f"{arvore.PARADA}{exemplo}. O chief deve juntar à mão.")
                esperado = f"Barrado: {exemplo}" if "barrado" in exemplo else frase
                self.assertEqual(motivo, f"falha ao atualizar o ramo. {esperado}")

    def test_parada_do_agente_ou_dos_testes_diz_o_arquivo_e_a_regra(self):
        dita = "arquivo `a.py` barrado pela regra: os testes passam antes de publicar"
        self.assertEqual(self.nota_da_falha(dita), f"falha ao atualizar o ramo. Barrado: {dita}")

    def test_recusa_longa_ou_com_simbolo_ainda_diz_o_arquivo_e_a_regra(self):
        inicio = "arquivo `a.py` barrado pela regra:"
        casos = (
            (f"{inicio} {'x' * 200}", "x" * 200),
            (f"{inicio} {'x' * 201}", "x" * 200),
            (f"Não juntei: {inicio} usa lista[str]\ne avisa @fulano <b>", "usa listastr e avisa fulano b"),
        )
        for dita, regra in casos:
            with self.subTest(dita=dita):
                self.assertEqual(self.nota_da_falha(dita), f"falha ao atualizar o ramo. Barrado: {inicio} {regra}")

    def test_segredo_na_recusa_nao_sai_nem_partido_por_letra_invisivel(self):
        for meio in ("", "\u200b", "\ufe0f", "@"):
            with self.subTest(meio=ascii(meio)):
                dita = f"arquivo `a.py` barrado pela regra: usa ghp_A1b2C3d4E5{meio}{'A1b2C3d4E5' * 3}"
                self.assertIn("Motivo não reconhecido", self.nota_da_falha(dita))

    def test_recusa_gravada_pela_mescla_e_reconhecida(self):
        recusa = arvore.Recusa("o conflito em `a` só é resolvido no modo tudo")
        with tempfile.TemporaryDirectory() as pasta, patch.dict(os.environ, OUTPUT_DIR=pasta):
            with patch.object(arvore, "juntar", side_effect=recusa):
                arvore.main("juntar")
            self.assertEqual(aviso.causa_registrada(), "O conflito só é resolvido no modo `tudo`")

    def test_falha_do_git_em_outra_pasta_e_reconhecida(self):
        with tempfile.TemporaryDirectory() as pasta, patch.dict(os.environ, OUTPUT_DIR=pasta):
            ausente = str(Path(pasta, "ausente"))
            with patch.object(arvore, "juntar", side_effect=lambda: arvore.git("-C", ausente, "init")):
                arvore.main("juntar")
            self.assertEqual(aviso.causa_registrada(), "Um comando do git falhou")

    def test_texto_fora_da_lista_nao_e_reconhecido(self):
        envelope = f"{arvore.PARADA}o merge ainda está em andamento. O chief deve juntar à mão."
        inteiro = "o ramo andou antes do merge"
        casos = (
            f"x{envelope}",
            f"{envelope}x",
            f"{envelope}\nx",
            envelope.replace("o merge ainda", "x o merge ainda"),
            envelope.replace("andamento", "andamento x"),
            f"{arvore.PARADA}a resolução é binária: `a` x `b`. O chief deve juntar à mão.",
            inteiro,
            "merged cleanly",
            "",
            None,
        )
        for texto in casos:
            for arquivo in ("comment.md", "failure_reason.txt"):
                with self.subTest(texto=texto, arquivo=arquivo):
                    motivo = self.nota_da_falha(texto, arquivo)
                    self.assertEqual(motivo, "falha ao atualizar o ramo. Motivo não reconhecido; veja a execução")

    def test_nada_do_arquivo_entra_na_nota(self):
        inicio, fim = "ghp_" + "A1b2C3d4E5", "A1b2C3d4E5" * 3
        valor = inicio + fim
        casos = (
            valor,
            f"\x1b[31m{valor}\x1b[0m",
            f"{inicio}\x1b[31m{fim}",
            f"x\u200b{inicio}\u200b{fim}",
            f"{inicio}\n{fim}",
            *(f"{inicio}{letra}{fim}" for letra in ("\u200b", "\u00ad", "\x1b", "\x1c", "\ufe0f")),
        )
        for texto in casos:
            recusa = f"{arvore.PARADA}a resolução é binária: `{texto}`. O chief deve juntar à mão."
            for arquivo, conteudo in (("failure_reason.txt", texto), ("comment.md", texto), ("comment.md", recusa)):
                with self.subTest(texto=ascii(texto), arquivo=arquivo):
                    motivo = self.nota_da_falha(conteudo, arquivo)
                    self.assertNotIn(inicio, motivo)
                    self.assertNotIn(fim, motivo)

    def test_nota_da_falha_nao_segue_link_no_lugar_do_motivo(self):
        with tempfile.TemporaryDirectory() as pasta:
            alheio = Path(pasta, "alheio.txt")
            alheio.write_text(
                f"{arvore.PARADA}o ramo andou antes do merge. O chief deve juntar à mão.", encoding="utf-8"
            )
            Path(pasta, "comment.md").symlink_to(alheio)
            with patch.dict(os.environ, OUTPUT_DIR=pasta):
                self.assertEqual(aviso.causa_registrada(), "Motivo não reconhecido; veja a execução")

    def test_so_o_conflito_marcado_e_vivo_segura_o_laco(self):
        casos = (
            (("agent:update-branch",), False, "freios.yml", True),
            (("agent:update-branch",), None, "freios.yml", True),
            (("agent:update-branch",), True, "freios.yml", False),
            (("agent:update-branch",), False, "falha", False),
            (("agent:update-branch",), False, "agenda", True),
            (("agent:update-branch",), False, "synchronize", True),
            (("agent:update-branch", "agent:blocked"), False, "freios.yml", False),
            (("agent:update-branch", "needs-a-human"), False, "freios.yml", False),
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


if __name__ == "__main__":
    unittest.main()
